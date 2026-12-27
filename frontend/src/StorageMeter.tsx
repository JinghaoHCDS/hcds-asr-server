import type { StorageUsage } from './api';
import { bytes } from './format';

export function StorageMeter({ storage }: { storage: StorageUsage }) {
  const allocated = storage.allocated_bytes;
  const saved = storage.saved_bytes + storage.text_bytes;
  const processing = storage.temporary_bytes + storage.reserved_bytes;
  return <div className="storage-meter" aria-label="工作台容量"><div><span>工作台配额</span><strong>{bytes(allocated)} <small>/ {bytes(storage.quota_bytes)}</small></strong></div><div className="progress-track" role="meter" aria-label="配额分配比例" aria-valuemin={0} aria-valuemax={storage.quota_bytes} aria-valuenow={Math.min(allocated, storage.quota_bytes)} aria-valuetext={`${bytes(allocated)} / ${bytes(storage.quota_bytes)}`}><span style={{ transform: `scaleX(${Math.min(1, storage.quota_bytes ? allocated / storage.quota_bytes : 0)})` }} /></div><dl className="storage-breakdown"><div><dt>已保存</dt><dd>{bytes(saved)}</dd></div><div><dt>处理占用及预留</dt><dd>{bytes(processing)}</dd></div><div><dt>剩余可分配</dt><dd>{bytes(storage.available_bytes)}</dd></div></dl><p className="footnote">已保存含音视频、文字及版本；处理占用随任务结束释放。</p></div>;
}
