import assert from 'node:assert/strict';
import test from 'node:test';
import { bytes, clock, date } from '../src/format.ts';
import {
  canRetry, completeness, jobProgress, jobProgressText, jobStatusLabel,
  needsJobDetailRefresh, needsJobSummaryRefresh, phaseName, progressText,
  retryFromStart, retryLabel, showingVideoProgress, terminal, videoPending, videoProgressText,
} from '../src/jobState.ts';

const job = (fields = {}) => ({
  id: 'job-1',
  filename: 'sample.mp4',
  status: 'completed',
  created_at: '2026-01-01T00:00:00Z',
  ...fields,
});
const result = (fields = {}) => ({
  text: '',
  segments: [],
  version: 1,
  alignment_status: 'aligned',
  ...fields,
});

test('transcription terminal states and video states are independent', () => {
  for (const status of ['completed', 'failed', 'cancelled', 'expired']) {
    assert.equal(terminal(status), true, status);
  }
  for (const status of ['queued', 'preprocessing', 'retry_wait', 'cancel_requested', 'transcribing', 'unknown']) {
    assert.equal(terminal(status), false, status);
  }

  for (const state of ['queued', 'preparing']) {
    const task = job({ video_asset: { state } });
    assert.equal(videoPending(task), true, state);
    assert.equal(showingVideoProgress(task), true, state);
    assert.equal(showingVideoProgress({ ...task, status: 'transcribing' }), false, state);
  }
  for (const state of ['pending', 'ready', 'failed', 'unavailable', 'not_applicable']) {
    assert.equal(videoPending(job({ video_asset: { state } })), false, state);
  }
  assert.equal(videoPending(job()), false);
});

test('video progress replaces transcription progress only after transcription ends', () => {
  const progress = { phase: 'transcribing', percent: 85, total_chunks: 6, resolved_chunks: 5 };
  const video = { phase: 'encoding_video', percent: 27.9, processed_seconds: 19.8, duration_seconds: 70 };
  const task = job({ status: 'transcribing', progress, video_asset: { state: 'preparing', encoder: 'h264_nvenc', progress: video } });

  assert.deepEqual(jobProgress(task), progress);
  assert.equal(jobProgressText(task), '已解决 5 / 6 段');
  assert.equal(videoProgressText(task), '27% · 00:00:19 / 00:01:10 · GPU');

  const finished = { ...task, status: 'completed' };
  assert.deepEqual(jobProgress(finished), video);
  assert.equal(jobProgressText(finished), '27% · 00:00:19 / 00:01:10 · GPU');
  assert.deepEqual(jobProgress(job({ video_asset: { state: 'queued' } })), { phase: 'queued_video' });
  assert.deepEqual(jobProgress(job({ video_asset: { state: 'preparing' } })), { phase: 'preparing_video' });
  assert.deepEqual(jobProgress(job()), {});
  assert.equal(jobProgressText(job({ video_asset: { state: 'queued' } })), '');
});

test('video text shows only reported values and the encoder only during encoding', () => {
  const video = (encoder, progress) => job({ video_asset: { state: 'preparing', encoder, progress } });

  assert.equal(videoProgressText(video('libx264', { phase: 'encoding_video', percent: 0, processed_seconds: 0 })), '0% · CPU');
  assert.equal(videoProgressText(video('h264_nvenc', { phase: 'verifying_video', processed_seconds: 60, duration_seconds: 60 })), '00:01:00 / 00:01:00');
  assert.equal(videoProgressText(video(undefined, { phase: 'encoding_video', percent: 100 })), '100%');
  assert.equal(videoProgressText(job()), '');
});

test('retry labels and eligibility respect terminal state, policy and action precedence', () => {
  const fromStart = job({ status: 'failed', next_action: 'from_start', retryability: { retryable: false } });
  assert.equal(canRetry(fromStart), true);
  assert.equal(retryFromStart(fromStart), true);
  assert.equal(retryLabel(fromStart), '从头处理');
  assert.equal(retryFromStart(job({ next_action: 'retry_from_start' })), true);
  assert.equal(retryLabel(job({ result: result({ retryability: 'from_start_required' }) })), '从头处理');

  const alignment = job({ status: 'failed', next_action: 'resume_alignment', retryability: { retryable: true }, result: result({ next_action: 'retry_from_start', retryability: 'from_start_required' }) });
  assert.equal(canRetry(alignment), true);
  assert.equal(retryFromStart(alignment), false);
  assert.equal(retryLabel(alignment), '恢复字幕对齐');
  assert.equal(retryLabel(job({ result: result({ next_action: 'retry_alignment' }) })), '恢复字幕对齐');

  const remaining = job({ status: 'cancelled', result: result({ retryability: 'retry' }) });
  assert.equal(canRetry(remaining), true);
  assert.equal(retryFromStart(remaining), false);
  assert.equal(retryLabel(remaining), '恢复未完成区间');

  assert.equal(canRetry({ ...fromStart, status: 'transcribing' }), false);
  assert.equal(canRetry({ ...remaining, retryability: 'exhausted' }), false);
  assert.equal(canRetry({ ...remaining, retryability: { retryable: false } }), false);
  assert.equal(canRetry(job({ status: 'failed' })), false);
});

test('active transcription uses live chunk counts and terminal transcription uses saved counts', () => {
  const saved = { complete: false, total_chunks: 9, resolved_chunks: 7, attempted_chunks: 9, gap_count: 2 };
  const live = { total_chunks: 10, resolved_chunks: 0, completed_chunks: 7, attempted_chunks: 3, gap_count: 0 };
  const task = job({ status: 'transcribing', completeness: saved, progress: live });

  assert.deepEqual(completeness(task), saved);
  assert.equal(progressText(task), '已解决 0 / 10 段');
  assert.equal(progressText({ ...task, status: 'failed' }), '已处理 9 / 9 段，2 处待确认');
  assert.equal(progressText(job({ status: 'transcribing', progress: { total_chunks: 4, completed_chunks: 1 } })), '已解决 1 / 4 段');
  assert.equal(progressText(job()), '');
});

test('quality gaps retain the saved labels and chunk-count fallbacks', () => {
  const task = job({ status: 'failed', error: { code: 'quality_incomplete', message: 'partial result' } });
  const gap = { chunk_index: 1, start: 1, end: 2, reason: 'review_budget_exhausted' };
  const saved = { complete: false, total_chunks: 4, gap_count: 1 };
  const nested = { ...task, completeness: { total_chunks: 0 }, result: result({ completeness: saved }) };

  assert.deepEqual(completeness(nested), saved);
  assert.equal(progressText(nested), '共 4 段，1 处待确认');
  assert.equal(progressText({ ...task, progress: { gap_count: 1 } }), '1 处待确认');
  assert.equal(jobStatusLabel(nested), '已处理，部分声音待回听确认');
  assert.equal(jobStatusLabel({ ...task, gaps: [gap] }), '已处理，部分声音待回听确认');
  assert.equal(jobStatusLabel({ ...task, result: result({ gaps: [gap] }) }), '已处理，部分声音待回听确认');
  assert.equal(jobStatusLabel(task), '处理失败');
});

test('status labels show the preprocessing phase and preserve unknown values', () => {
  assert.equal(jobStatusLabel(job()), '已完成');
  assert.equal(jobStatusLabel(job({ status: 'preprocessing', progress: { phase: 'waiting_for_video_capacity' } })), '音频已就绪，等待 GPU 空闲');
  assert.equal(jobStatusLabel(job({ status: 'preprocessing' })), '准备音频');
  assert.equal(phaseName('alignment_pending'), '字幕更新中');
  assert.equal(phaseName('future_phase'), 'future_phase');
});

test('byte formatting uses binary thresholds and preserves rounding', () => {
  assert.equal(bytes(Number.NaN), '—');
  assert.equal(bytes(Infinity), '—');
  assert.equal(bytes(-1024), '0 KiB');
  assert.equal(bytes(512), '1 KiB');
  assert.equal(bytes(1024 ** 2 - 1), '1024 KiB');
  assert.equal(bytes(1024 ** 2), '1.0 MiB');
  assert.equal(bytes(1024 ** 3 - 1), '1024.0 MiB');
  assert.equal(bytes(1024 ** 3), '1.0 GiB');
});

test('clock formatting truncates partial seconds and date formatting accepts an absent value', () => {
  assert.equal(clock(-1), '00:00:00');
  assert.equal(clock(59.9), '00:00:59');
  assert.equal(clock(3600), '01:00:00');
  assert.equal(clock(3661.9), '01:01:01');
  assert.equal(date(), '—');
});

test('an active transcription or video keeps both views refreshing', () => {
  for (const task of [
    job({ status: 'cancel_requested', video_asset: { state: 'ready' } }),
    job({ video_asset: { state: 'queued' } }),
    job({ video_asset: { state: 'preparing' } }),
  ]) {
    assert.equal(needsJobSummaryRefresh(task), true);
    assert.equal(needsJobDetailRefresh(task), true);
  }
  const inactive = job({ video_asset: { state: 'pending' } });
  assert.equal(needsJobSummaryRefresh(inactive), false);
  assert.equal(needsJobDetailRefresh(inactive), false);
});

test('the summary and detail use their own alignment status to decide when to refresh', () => {
  const summaryPending = job({ alignment_status: 'pending', result: result() });
  assert.equal(needsJobSummaryRefresh(summaryPending), true);
  assert.equal(needsJobDetailRefresh(summaryPending), false);

  const detailPending = job({ alignment_status: 'aligned', result: result({ alignment_status: 'pending' }) });
  assert.equal(needsJobSummaryRefresh(detailPending), false);
  assert.equal(needsJobDetailRefresh(detailPending), true);
});
