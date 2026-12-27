export interface User { id: string; username: string; is_admin: boolean; disabled?: boolean }
export interface StorageUsage {
  saved_bytes: number;
  text_bytes: number;
  temporary_bytes: number;
  reserved_bytes: number;
  used_bytes: number;
  allocated_bytes: number;
  quota_bytes: number;
  available_bytes: number;
  disk_free_bytes?: number;
}
export interface AudioAsset {
  state: 'preparing' | 'ready' | 'failed';
  codec?: string;
  bitrate_bps?: number;
  sample_rate?: number;
  channels?: number;
  size_bytes?: number;
  duration_seconds?: number;
  sha256?: string;
  source_stream_index?: number;
  source_audio_streams?: number;
}
export interface VideoAsset {
  state: 'pending' | 'queued' | 'preparing' | 'ready' | 'failed' | 'not_applicable' | 'unavailable';
  sha256?: string; size_bytes?: number; duration_seconds?: number; width?: number; height?: number;
  audio_offset_seconds?: number; error_code?: string;
  encoder?: 'libx264' | 'h264_nvenc';
  progress?: { phase?: string; percent?: number; processed_seconds?: number; duration_seconds?: number };
}
export interface Speaker { name: string; scope: string; source_speaker?: string; chunk_index?: number }
export const speakerColor = (id: string | null | undefined) => ['#0C91FA', '#9B7624', '#7856A6', '#328079'][Math.max(0, Number(id?.slice(1) || 1) - 1) % 4];
export interface ModelOption {
  id: string;
  provider: string;
  default: boolean;
  engine_id: string;
  pipelines: string[];
  capabilities: { forced_alignment: boolean; timestamps: string[]; languages: string[]; segment_timestamps: boolean; diarization: boolean; speaker_resolution_modes?: string[]; validated_anchor_replay_speakers?: number };
}
export interface Capabilities {
  domains: { id: string; label: string }[];
  quality_profiles: { id: string; label: string; validated?: boolean }[];
  models: ModelOption[];
  default_model?: string;
  default_quality_profile?: string;
  max_upload_bytes: number;
  chunk_size: number;
  max_duration_seconds: number;
  retention_days: number;
  storage: { used_bytes: number; quota_bytes: number };
}
export interface Issue { code?: string; kind?: string; type?: string; message?: string; start?: number; end?: number; chunk_index?: number }
export interface Segment { id: string; index: number; start: number; end: number; text: string; raw_text?: string; timestamps?: unknown[]; speaker_id?: string | null; model_speaker_id?: string | null; speaker_assignment?: string; speaker_resolution?: string; speaker_scope?: string; speaker?: string | null; source_speaker?: string | null; chunk_index?: number | null; text_edited?: boolean }
export function pendingSpeaker(segment: Segment, speakers: Record<string, Speaker>, raw = false) {
  const id = raw ? segment.model_speaker_id : segment.speaker_id;
  if (!id) return true;
  if (!raw && segment.speaker_assignment === 'user') return false;
  return speakers[id]?.scope !== 'global' || ['new_candidate', 'unresolved'].includes(segment.speaker_resolution || '');
}
export interface Completeness { complete?: boolean | null; resolved_chunks?: number; total_chunks?: number; gap_count?: number; attempted_chunks?: number }
export interface Gap { chunk_index: number; start: number; end: number; reason: string; alignment_status?: string; stop_reason?: string }
export type Retryability = { retryable: boolean; reason?: string } | 'retry' | 'exhausted' | 'from_start_required';
export interface Result {
  text: string;
  raw_text?: string;
  segments: Segment[];
  speakers?: Record<string, Speaker>;
  speaker_count_mismatch?: boolean; expected_speakers?: number;
  diarization?: {status: string; speaker_scope: string};
  version: number;
  versions?: { version: number; created_at: string; alignment_status: string }[];
  alignment_status: 'aligned' | 'segment_timed' | 'pending' | 'failed' | 'unavailable' | 'incomplete';
  quality?: { issues?: Issue[]; profile_version?: string; validation_status?: string };
  changes?: unknown[];
  completeness?: Completeness;
  gaps?: Gap[];
  retryability?: Retryability;
  next_action?: string;
}
export interface Job {
  id: string;
  filename: string;
  status: string;
  created_at: string;
  completed_at?: string;
  expires_at?: string;
  queue_position?: number;
  revision?: number;
  has_result?: boolean;
  alignment_status?: string;
  model?: string;
  audio_asset?: AudioAsset;
  video_asset?: VideoAsset;
  expected_speakers?: number;
  audio_size_bytes?: number;
  progress?: { phase?: string; percent?: number; completed_chunks?: number; resolved_chunks?: number; attempted_chunks?: number; total_chunks?: number; current_chunk?: number; text?: string; gap_count?: number; next_attempt_at?: string; start?: number; end?: number };
  completeness?: Completeness;
  gaps?: Gap[];
  retryability?: Retryability;
  next_action?: string | null;
  next_attempt_at?: string;
  recovery?: { infrastructure_retries?: number; operation_retries?: number; next_attempt_at?: string; last_error_code?: string };
  result?: Result | null;
  error?: { code: string; message: string } | null;
}
export interface JobPage { jobs: Job[]; next_cursor: number | null }
export interface Upload { id: string; offset: number; size_bytes: number; chunk_size: number; job_id?: string | null }
export interface Term { canonical: string; aliases: string[]; domain: string; auto_normalize: boolean }
export class ApiError extends Error { constructor(message: string, public status: number, public code?: string) { super(message); } }
export const errorNames: Record<string, string> = {
  unauthorized: '登录已失效，请重新登录。', forbidden: '你没有执行此操作的权限。', username_exists: '这个用户名已存在。',
  login_rate_limited: '登录尝试过于频繁，请一分钟后重试。', upload_completed: '素材已提交，请在我的任务中管理或删除。',
  workbench_busy: '工作台正在处理较多请求，请稍后重试。',
  upload_not_found: '上传记录已过期或已删除，请重新选择文件。', job_not_found: '任务已过期或已删除。',
  audio_not_ready: '回听音频还在准备中，请稍后再试。', result_not_ready: '转录结果尚未生成。',
  alignment_pending: '字幕正在更新，请稍后再导出。', alignment_incomplete: '字幕尚未完成对齐，可先导出文字。',
  version_conflict: '内容已在其他页面更新，请刷新后再修改。', storage_quota_exceeded: '存储空间不足，请删除不再需要的任务后重试。',
  speaker_already_assigned: '选中的片段里有归属已确认的片段，请刷新后重新选择。',
  replacement_too_long: '替换后的文本太长，请缩短替换内容。',
  storage_unavailable: '服务器可用磁盘空间不足，请联系管理员。', audio_too_large: '文件超过服务允许的上传大小。',
  duration_limit_exceeded: '音频时长超过服务限制。', audio_decode_failed: '无法读取素材的音轨，请检查文件是否完整。',
  source_unavailable: '任务音频已不可用，无法重新处理此任务。', resume_version_unavailable: '原流程版本不可用，请从头重试或重新提交素材。',
  checkpoint_version_mismatch: '已保存进度与当前音频处理版本不一致，请从头重试。',
  mp3_encoder_unavailable: '服务器缺少 MP3 编码器，请联系管理员。',
  retained_audio_invalid: '已保存音频校验失败，请重新上传素材。', cleanup_failed: '临时音频清理失败，系统会继续重试。',
  audio_encoder_unavailable: '服务器缺少 MP3 编码器，请联系管理员。', audio_integrity_failed: '素材音轨未通过完整性校验，请检查文件后重试。',
  upload_offset_mismatch: '上传位置已变化，请重试以从服务器记录的位置继续。', upload_corrupt: '上传文件不完整，请重新上传。',
  job_not_retryable: '此任务当前无法重试。', cross_origin_request: '请从工作台自己的地址打开页面后重试。',
  quality_incomplete: '已处理，部分声音待回听确认。已保存可用文字与回听位置。',
  inference_unavailable: '转录服务正在恢复，请稍后再试。', worker_quarantined: '转录设备正在隔离恢复，已有文字与回听仍可使用。',
  attempt_superseded: '此轮处理已被取消或替代，请刷新任务。', infrastructure_retry_exhausted: '自动恢复次数已用完，已保存进度。',
  gpu_unavailable: '转录设备暂不可用，请联系管理员或稍后重试。', capability_not_supported: '服务尚未启用所需的转录或字幕对齐能力，请联系管理员。',
};

export async function api<T>(path: string, options: RequestInit = {}, login = false): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && typeof options.body === 'string') headers.set('Content-Type', 'application/json');
  const response = await fetch(`/api${path}`, { ...options, headers, credentials: 'same-origin' });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (response.status === 401 && !login) window.dispatchEvent(new Event('asr:unauthorized'));
    const code = data?.error?.code;
    const detail = typeof data?.detail === 'string' ? data.detail : Array.isArray(data?.detail) ? data.detail.map((item: { msg?: string }) => item.msg).join('；') : '';
    throw new ApiError(login && response.status === 401 ? '用户名或密码不正确。' : errorNames[code] || data?.error?.message || detail || `请求失败 (${response.status})`, response.status, code);
  }
  if (response.status === 204) return undefined as T;
  const body = await response.text();
  return body.trim() ? JSON.parse(body) as T : undefined as T;
}

export async function jobDetail(jobId: string, etag?: string): Promise<{ job?: Job; etag?: string }> {
  const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, {
    credentials: 'same-origin', headers: etag ? { 'If-None-Match': etag } : {},
  });
  if (response.status === 304) return { etag };
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('asr:unauthorized'));
    const data = await response.json().catch(() => null);
    throw new ApiError(errorNames[data?.error?.code] || data?.error?.message || `请求失败 (${response.status})`, response.status, data?.error?.code);
  }
  return { job: await response.json() as Job, etag: response.headers.get('ETag') || undefined };
}

export function message(error: unknown): string { return error instanceof Error ? error.message : '操作失败，请重试'; }
