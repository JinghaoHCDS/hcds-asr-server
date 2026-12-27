import type { Completeness, Job } from './api.ts';
import { clock } from './format.ts';

export const terminal = (status: string) => ['completed', 'failed', 'cancelled', 'expired'].includes(status);
export const videoPending = (job: Job) => ['queued', 'preparing'].includes(job.video_asset?.state || '');
export const needsJobSummaryRefresh = (job: Job) => !terminal(job.status) || videoPending(job) || job.alignment_status === 'pending';
export const needsJobDetailRefresh = (job: Job) => !terminal(job.status) || videoPending(job) || job.result?.alignment_status === 'pending';
export const showingVideoProgress = (job: Job) => videoPending(job) && terminal(job.status);
export const jobProgress = (job: Job): NonNullable<Job['progress']> => showingVideoProgress(job)
  ? job.video_asset?.progress || { phase: job.video_asset?.state === 'queued' ? 'queued_video' : 'preparing_video' }
  : job.progress || {};
export const retryFromStart = (job: Job) => ['from_start', 'retry_from_start'].includes(job.next_action || job.result?.next_action || '') || (job.retryability || job.result?.retryability) === 'from_start_required';
export const canRetry = (job: Job) => {
  const policy = job.retryability || job.result?.retryability;
  return (retryFromStart(job) || (typeof policy === 'object' ? policy.retryable : policy === 'retry')) && terminal(job.status);
};
export const retryLabel = (job: Job) => retryFromStart(job) ? '从头处理' : ['retry_alignment', 'resume_alignment'].includes(job.next_action || job.result?.next_action || '') ? '恢复字幕对齐' : '恢复未完成区间';
export const completeness = (job: Job): Completeness => job.completeness?.total_chunks ? job.completeness : job.result?.completeness || {};
export const videoProgressText = (job: Job) => {
    const progress = job.video_asset?.progress;
    const amount = progress?.percent != null ? `${Math.floor(progress.percent)}%` : '';
    const time = progress?.processed_seconds != null && progress.duration_seconds != null ? `${clock(progress.processed_seconds)} / ${clock(progress.duration_seconds)}` : '';
    const encoder = progress?.phase === 'encoding_video' ? job.video_asset?.encoder === 'h264_nvenc' ? 'GPU' : job.video_asset?.encoder === 'libx264' ? 'CPU' : '' : '';
    return [amount, time, encoder].filter(Boolean).join(' · ');
};
export const jobProgressText = (job: Job) => showingVideoProgress(job) ? videoProgressText(job) : progressText(job);
export const progressText = (job: Job) => {
  const done = completeness(job); const processing = !terminal(job.status) && !!job.progress?.total_chunks;
  const total = processing ? job.progress?.total_chunks : done.total_chunks || job.progress?.total_chunks;
  const resolved = processing ? job.progress?.resolved_chunks ?? job.progress?.completed_chunks ?? done.resolved_chunks ?? 0 : done.resolved_chunks ?? job.progress?.resolved_chunks ?? job.progress?.completed_chunks ?? 0;
  const gaps = processing ? job.progress?.gap_count ?? done.gap_count ?? 0 : done.gap_count ?? job.progress?.gap_count ?? 0;
  const attempted = processing ? job.progress?.attempted_chunks ?? done.attempted_chunks : done.attempted_chunks ?? job.progress?.attempted_chunks;
  if (gaps > 0) return total ? `${attempted !== undefined ? `已处理 ${attempted} / ${total} 段` : `共 ${total} 段`}，${gaps} 处待确认` : `${gaps} 处待确认`;
  return total ? `已解决 ${resolved} / ${total} 段` : '';
};
export const jobStatusLabel = (job: Job) => job.error?.code === 'quality_incomplete' && (completeness(job).gap_count || job.gaps?.length || job.result?.gaps?.length) ? '已处理，部分声音待回听确认' : phaseName(job.status === 'preprocessing' ? jobProgress(job).phase || job.status : job.status);
export const phaseNames: Record<string, string> = {
  cleanup_pending: '正在清理临时音频', retry_wait: '服务正在恢复', paused_for_release: '已保存进度，等待服务更新',
  queued: '排队中', preprocessing: '准备音频', splitting: '分析语音边界', loading_model: '准备模型',
  preparing_playback_audio: '准备回听音频', preparing_recognition_audio: '准备识别音频',
  waiting_for_video_capacity: '音频已就绪，等待 GPU 空闲',
  queued_video: '等待处理视频', preparing_video: '准备回看视频', checking_video: '检查原始视频',
  encoding_video: '压缩视频', finalizing_video: '整理视频文件', verifying_video: '校验回看视频',
  transcribing: '转录中', reviewing: '复核片段', aligning: '对齐字幕', merging: '整理结果',
  completed: '已完成', failed: '处理失败', cancel_requested: '等待取消', cancelled: '已取消',
  expired: '已过期', uploading: '上传中', pending: '字幕更新中', alignment_pending: '字幕更新中',
};
export const phaseName = (value: string) => phaseNames[value] || value;
