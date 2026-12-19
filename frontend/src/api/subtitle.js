// 字幕接口：后端 analyze/peaks + 助手任务轮询。
import { apiGet, apiPost, apiUpload }from './client.js'

/**
 * 分析某一行的字幕：后端先修音（去 filler + 尾静音），再在修过音的 wav 上从 0 计时。
 * jpText 是这一行的日语原文（定时间轴），text 是中文（配上去；没有就只出日语时间轴）。
 * 返回后端原样：{cues, jpCues, segmentSpans, finePauses, duration, trim, ...}。
 */
export function analyzeRowSubtitles(projectId, rowId, jpText, zhText) {
  return apiPost('/api/forge-subtitle/analyze', {
    project: projectId,
    row: rowId,
    jpText: jpText || '',
    text: zhText || '',
  })
}

/** 分析整段配音（口播）的字幕：修音缓存是 trim/whole.wav。 */
export function analyzeWholeSubtitles(projectId, jpText, zhText) {
  return apiPost('/api/forge-subtitle/analyze', {
    project: projectId,
    whole: 1,
    jpText: jpText || '',
    text: zhText || '',
  })
}

/** 取某一行修过音的波形（buckets 越多越细，默认 160）。 */
export function getRowPeaks(projectId, rowId, buckets = 160) {
  return apiGet(`/api/forge-subtitle/peaks?project=${encodeURIComponent(projectId)}&row=${encodeURIComponent(rowId)}&trimmed=1&buckets=${buckets}`)
}

/** 取整段配音修过音的波形。 */
export function getWholePeaks(projectId, buckets = 160) {
  return apiGet(`/api/forge-subtitle/peaks?project=${encodeURIComponent(projectId)}&whole=1&trimmed=1&buckets=${buckets}`)
}

/** 助手异步任务状态（翻译/生成是后台跑的，轮询这个等它完成）。 */
export function getAssistantJob(jobId) {
  return apiGet(`/api/assistant/job?id=${encodeURIComponent(jobId)}`)
}

/** 某一行修过音的试听地址（去 filler + 尾静音，播放头对得上字幕时间）。 */
export const rowAudioUrl = (projectId, rowId) =>
  `/api/forge-media/row-audio?project=${encodeURIComponent(projectId)}&row=${encodeURIComponent(rowId)}&trimmed=1`

/** 整段配音修过音的试听地址。 */
export const wholeAudioUrl = (projectId) =>
  `/api/forge-voice/whole-media?project=${encodeURIComponent(projectId)}&trimmed=1`

// 独立字幕识别工具（/subtitle-recognize）：不依赖项目，只对一段音频。
// 音频可以来自语音合成已采用列表，也可以由用户自己上传。
/** 已上传到字幕识别工具的外挂音频列表。 */
export function listSubtitleUploads() {
  return apiGet('/api/subtitle-align/uploads')
}

/** 上传外部音频：后端统一转成 16kHz 单声道 WAV 再收下。 */
export function uploadSubtitleAudio(file) {
  const form = new FormData()
  form.append('file', file, file.name)
  return apiUpload('/api/subtitle-align/upload', form)
}

/**
 * 字幕识别：本地中文 ASR。path 可以是已采用音频，也可以是上传音频；
 * text 有原稿时用识别时间戳给原稿打轴，没有原稿时返回识别草稿。
 */
export function recognizeStandaloneSubtitles(path, text) {
  return apiPost('/api/subtitle-align/recognize', {
    path,
    text: text || '',
  })
}

/**
 * 分析一段独立音频的字幕：path 是 pick-audio 选出来的 wav，
 * jpText 是日语原文（可选，给了对得更准），text 是中文（必填）。
 * 返回和 /api/forge-subtitle/analyze 同形状的结果，另加 mediaUrl（修过音的试听地址）。
 */
export function analyzeStandaloneSubtitles(path, jpText, text) {
  return apiPost('/api/subtitle-align/analyze', {
    path,
    jpText: jpText || '',
    text: text || '',
  })
}

/** 导出SRT直接落盘（WebView2下Blob下载无效）。 */
export function exportSrtFile(content, name = '字幕识别') {
  return apiPost('/api/subtitle-align/export-srt', { content, name })
}
