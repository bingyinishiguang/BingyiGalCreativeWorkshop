import { apiGet, apiPost, apiUpload }from './client.js'

export function listEmojiStoryAssets(params = {}) {
  const query = new URLSearchParams()
  for (const key of ['offset', 'limit', 'search', 'category', 'favorite', 'refresh', 'ids']) {
    const value = params[key]
    if (key === 'ids') {
      const ids = Array.isArray(value) ? value : (value ? [value] : [])
      for (const id of ids) if (id) query.append('ids', String(id))
      continue
    }
    if (value === undefined || value === null || value === '' || value === false) continue
    query.set(key, value === true ? '1' : String(value))
  }
  return apiGet(`/api/emoji-story/list${query.size ? `?${query}` : ''}`)
}
export const setEmojiStoryRoot = (root) => apiPost('/api/emoji-story/root', { root })
export const favoriteEmojiStoryAsset = (id, favorite) =>
  apiPost('/api/emoji-story/favorite', { id, favorite })
// 在文件夹里选中这一张表情（仅 Windows）→ { path, selected }
export const revealEmojiStoryAsset = (id) => apiPost('/api/emoji-story/reveal', { id })
export const analyzeEmojiStoryLine = (takeId, text) =>
  apiPost('/api/emoji-story/analyze', { takeId, text })
export const analyzeEmojiStoryAudio = (audioId, text) =>
  apiPost('/api/emoji-story/analyze', { audioId, text })
export const buildEmojiStoryDraft = (payload) => apiPost('/api/emoji-story/draft', payload)
export const emojiStoryAudioUrl = (audioId) => `/api/emoji-story/audio?id=${encodeURIComponent(audioId)}`
export function uploadEmojiStoryAudio(file) {
  const form = new FormData()
  form.append('file', file, file.name)
  return apiUpload('/api/emoji-story/import-audio', form)
}
// 稿子（txt/docx）读成纯文本：后端只负责把文字交回来，拆段仍在前端
export function uploadEmojiStoryText(file) {
  const form = new FormData()
  form.append('file', file, file.name)
  return apiUpload('/api/emoji-story/import-text', form)
}
// 整篇一条配音切成 N 段：段文字由前端带过去，切完后端顺手对齐字幕
export const splitEmojiStoryAudio = (audioId, texts) =>
  apiPost('/api/emoji-story/split-audio', { audioId, texts })
// 只给了配音、没写故事：本地中文识别出段落文字
export const transcribeEmojiStoryAudio = (audioId) =>
  apiPost('/api/emoji-story/transcribe', { audioId })
// 微软Edge免费联网配音 → 返回同 import-audio 的 {id, name, duration, size, mediaUrl}
export const synthesizeEdgeTts = (payload) =>
  apiPost('/api/emoji-story/edge-tts', payload)
// 整篇配音不动刀：按语音时间给每段和每条字幕定位，文字仍用原稿
// segments 是刚听写出来的原始句时间，带上就不用后端再识别一遍
export const alignEmojiStoryWhole = (audioId, texts, segments) =>
  apiPost('/api/emoji-story/align-whole', segments?.length ? { audioId, texts, segments } : { audioId, texts })
