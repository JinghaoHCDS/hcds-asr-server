from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import AsyncIterator, Literal
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, ReadError, Request, Response

from asr_server.config import Settings
from asr_server.errors import AsrError
from asr_server.main import create_app
from asr_server.workbench import service as service_module
from asr_server.workbench.service import WorkbenchService
from asr_server.workbench.store import WorkbenchStore
from tests.helpers import make_wav
from tests.test_workbench import login


OPTIONS = {"quality_profile": "legacy", "idempotency_key": "upload-commit"}
AUDIO = make_wav(0.1)


@pytest.fixture
async def upload_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[FastAPI, WorkbenchService, AsyncClient]]:
    app = create_app(Settings(adapter="mock", workbench_data_dir=tmp_path / "workbench", min_free_disk_mb=0))
    service: WorkbenchService = app.state.workbench
    service.store.create_user("alice", "alice-password", is_admin=True)
    service.store.create_user("bob", "bob-password")
    # Hold jobs at admission so the media and ledger still reflect submission.
    monkeypatch.setattr(service_module, "probe_video", AsyncMock(return_value=None))
    monkeypatch.setattr(app.state.job_manager, "enqueue_external", AsyncMock())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            await login(client)
            yield app, service, client
    finally:
        service.close()


async def stage_upload(client: AsyncClient, data: bytes = AUDIO) -> str:
    created = await client.post("/api/uploads", json={"filename": "sample.wav", "size_bytes": len(data)})
    assert created.status_code == 201, created.text
    upload_id = str(created.json()["id"])
    written = await client.patch(f"/api/uploads/{upload_id}", content=data, headers={"Upload-Offset": "0"})
    assert written.status_code == 200, written.text
    return upload_id


def assert_job_sources(service: WorkbenchService, expected: dict[str, bytes]) -> None:
    with service.store.connection() as db:
        assert {row["id"] for row in db.execute("SELECT id FROM jobs")} == expected.keys()
    assert {path.name for path in (service.store.root / "jobs").glob("*")} == expected.keys()
    for job_id, data in expected.items():
        assert (service.job_dir(job_id) / "source").read_bytes() == data


async def assert_bound(client: AsyncClient, service: WorkbenchService, upload_id: str, job_id: str) -> None:
    upload = await client.get(f"/api/uploads/{upload_id}")
    assert upload.status_code == 200, upload.text
    assert upload.json()["job_id"] == job_id
    assert not service.upload_path(upload_id).exists()


def assert_saved_bytes(service: WorkbenchService, expected_bytes: int) -> None:
    usage = service.store.storage_usage()
    assert usage["saved_bytes"] == expected_bytes
    assert usage["reserved_bytes"] == 0


def pause_probe(monkeypatch: pytest.MonkeyPatch) -> tuple[asyncio.Event, asyncio.Event]:
    probing, release = asyncio.Event(), asyncio.Event()

    async def held_probe(_path: Path) -> None:
        probing.set()
        await release.wait()

    monkeypatch.setattr(service_module, "probe_video", held_probe)
    return probing, release


@pytest.mark.parametrize("contender", ["complete", "delete"])
async def test_complete_serializes_with_another_request_for_the_same_upload(
    upload_app: tuple[FastAPI, WorkbenchService, AsyncClient], monkeypatch: pytest.MonkeyPatch, contender: str,
) -> None:
    _app, service, client = upload_app
    upload_id = await stage_upload(client)
    url = f"/api/uploads/{upload_id}"
    probing, release = pause_probe(monkeypatch)
    waiting = asyncio.Event()

    class ObservedLock(asyncio.Lock):
        async def acquire(self) -> Literal[True]:
            if self.locked():
                waiting.set()
            return await super().acquire()

    monkeypatch.setitem(service.upload_locks, upload_id, ObservedLock())
    async with asyncio.TaskGroup() as group:
        first = group.create_task(client.post(f"{url}/complete", json=OPTIONS))
        try:
            await asyncio.wait_for(probing.wait(), timeout=5)
            request = client.post(f"{url}/complete", json=OPTIONS) if contender == "complete" else client.delete(url)
            second = group.create_task(request)
            await asyncio.wait_for(waiting.wait(), timeout=5)
        finally:
            release.set()

    created, raced = first.result(), second.result()
    assert created.status_code == 202, created.text
    job_id = str(created.json()["id"])
    if contender == "complete":
        assert raced.status_code == 202, raced.text
        assert raced.json()["id"] == job_id
    else:
        assert raced.status_code == 409, raced.text
        assert raced.json()["error"]["code"] == "upload_completed"
    await assert_bound(client, service, upload_id, job_id)
    assert_job_sources(service, {job_id: AUDIO})
    assert_saved_bytes(service, len(AUDIO))


@pytest.mark.parametrize("operation", ["create", "reuse"])
@pytest.mark.parametrize(("upload_owner", "offset", "bound_job"), [
    pytest.param("alice", 8, "original", id="already-bound"),
    pytest.param("bob", 8, None, id="different-owner"),
    pytest.param("alice", 7, None, id="incomplete"),
])
def test_store_rejects_invalid_upload_binding(
    tmp_path: Path, operation: str, upload_owner: str, offset: int, bound_job: str | None,
) -> None:
    store = WorkbenchStore(tmp_path)
    existing_jobs = {"original", "existing"}
    try:
        with store.connection() as db:
            db.executemany("INSERT INTO jobs (id,owner_id,status,reserved_bytes,payload) VALUES (?,'alice','queued',0,'{}')",
                           [(job_id,) for job_id in sorted(existing_jobs)])
            db.execute("INSERT INTO uploads (id,owner_id,filename,size_bytes,offset,created_at,expires_at,job_id) "
                       "VALUES ('upload',?,'sample.wav',8,?,'2026-01-01','2026-01-02',?)",
                       (upload_owner, offset, bound_job))

        with pytest.raises(AsrError, match="upload changed during submission") as error:
            if operation == "create":
                new_job = {"id": "new", "owner_id": "alice", "status": "queued"}
                store.create_job_from_upload("upload", new_job, 8, key="new", fingerprint="sample")
            else:
                store.bind_upload_to_job("upload", "existing", owner_id="alice")

        assert (error.value.status_code, error.value.code) == (409, "idempotency_conflict")
        with store.connection() as db:
            assert db.execute("SELECT job_id FROM uploads WHERE id='upload'").fetchone()[0] == bound_job
            assert {row["id"] for row in db.execute("SELECT id FROM jobs")} == existing_jobs
    finally:
        store.close()


async def test_glossary_change_during_probe_leaves_upload_available_for_retry(
    upload_app: tuple[FastAPI, WorkbenchService, AsyncClient], monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app, service, client = upload_app
    upload_id = await stage_upload(client)
    url = f"/api/uploads/{upload_id}"
    before = service.store.storage_usage()
    probing, release = pause_probe(monkeypatch)
    async with asyncio.TaskGroup() as group:
        first = group.create_task(client.post(f"{url}/complete", json=OPTIONS))
        try:
            await asyncio.wait_for(probing.wait(), timeout=5)
            edited = await asyncio.wait_for(client.put("/api/admin/glossary", json={"entries": []}), timeout=5)
            assert edited.status_code == 200, edited.text
        finally:
            release.set()

    conflict = first.result()
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "version_conflict"
    assert_job_sources(service, {})
    assert (await client.get(url)).json()["job_id"] is None
    assert service.upload_path(upload_id).read_bytes() == AUDIO
    assert service.store.storage_usage() == before

    retry = await client.post(f"{url}/complete", json=OPTIONS)
    assert retry.status_code == 202, retry.text
    await assert_bound(client, service, upload_id, str(retry.json()["id"]))


async def test_lost_complete_response_can_be_retried(
    upload_app: tuple[FastAPI, WorkbenchService, AsyncClient],
) -> None:
    app, service, client = upload_app
    upload_id = await stage_upload(client)
    url = f"/api/uploads/{upload_id}"

    class LostResponseTransport(ASGITransport):
        async def handle_async_request(self, request: Request) -> Response:
            response = await super().handle_async_request(request)
            await response.aclose()
            raise ReadError("response lost", request=request)

    async with AsyncClient(transport=LostResponseTransport(app=app), base_url="http://testserver", cookies=client.cookies) as disconnected:
        with pytest.raises(ReadError, match="response lost"):
            await disconnected.post(f"{url}/complete", json=OPTIONS)

    job_id = str((await client.get(url)).json()["job_id"])
    before = service.store.storage_usage()
    retried = await client.post(f"{url}/complete", json=OPTIONS)
    assert retried.status_code == 202, retried.text
    assert retried.json()["id"] == job_id
    await assert_bound(client, service, upload_id, job_id)
    assert_job_sources(service, {job_id: AUDIO})
    assert service.store.storage_usage() == before


async def test_key_reuse_checks_content_and_is_scoped_to_upload_owner(
    upload_app: tuple[FastAPI, WorkbenchService, AsyncClient],
) -> None:
    _app, service, client = upload_app
    original = await stage_upload(client)
    result = await client.post(f"/api/uploads/{original}/complete", json=OPTIONS)
    assert result.status_code == 202, result.text
    job_id = str(result.json()["id"])

    duplicate = await stage_upload(client)
    changed_audio = make_wav(0.1, amplitude=500)
    changed = await stage_upload(client, changed_audio)
    await login(client, "bob", "bob-password")
    for upload_id in (duplicate, original):
        forbidden = await client.post(f"/api/uploads/{upload_id}/complete", json=OPTIONS)
        assert forbidden.status_code == 404, forbidden.text
        assert forbidden.json()["error"]["code"] == "upload_not_found"
    assert_job_sources(service, {job_id: AUDIO})
    assert service.upload_path(duplicate).read_bytes() == AUDIO
    assert_saved_bytes(service, 2 * len(AUDIO) + len(changed_audio))

    bob_upload = await stage_upload(client)
    bob_result = await client.post(f"/api/uploads/{bob_upload}/complete", json=OPTIONS)
    assert bob_result.status_code == 202, bob_result.text
    bob_job = str(bob_result.json()["id"])
    assert bob_job != job_id

    await login(client)
    reused = await client.post(f"/api/uploads/{duplicate}/complete", json=OPTIONS)
    assert reused.status_code == 202, reused.text
    assert reused.json()["id"] == job_id
    conflict = await client.post(f"/api/uploads/{changed}/complete", json=OPTIONS)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    await assert_bound(client, service, original, job_id)
    await assert_bound(client, service, duplicate, job_id)
    assert (await client.get(f"/api/uploads/{changed}")).json()["job_id"] is None
    assert service.upload_path(changed).read_bytes() == changed_audio
    assert_job_sources(service, {job_id: AUDIO, bob_job: AUDIO})
    assert_saved_bytes(service, 2 * len(AUDIO) + len(changed_audio))


async def test_failed_upload_binding_rolls_back_job_and_retains_upload(
    upload_app: tuple[FastAPI, WorkbenchService, AsyncClient],
) -> None:
    _app, service, client = upload_app
    upload_id = await stage_upload(client)
    url = f"/api/uploads/{upload_id}"
    original = (await client.get(url)).json()
    before = service.store.storage_usage()
    with service.store.connection() as db:
        db.execute("""CREATE TRIGGER fail_upload_binding BEFORE UPDATE OF job_id ON uploads
                      BEGIN SELECT RAISE(ABORT, 'test upload binding failure'); END""")

    with pytest.raises(sqlite3.IntegrityError, match="test upload binding failure"):
        await client.post(f"{url}/complete", json=OPTIONS)

    assert_job_sources(service, {})
    assert (await client.get(url)).json() == original
    assert service.upload_path(upload_id).read_bytes() == AUDIO
    assert service.store.storage_usage() == before

    with service.store.connection() as db:
        db.execute("DROP TRIGGER fail_upload_binding")
    retry = await client.post(f"{url}/complete", json=OPTIONS)
    assert retry.status_code == 202, retry.text
    job_id = str(retry.json()["id"])
    await assert_bound(client, service, upload_id, job_id)
    assert_job_sources(service, {job_id: AUDIO})
    assert_saved_bytes(service, len(AUDIO))
