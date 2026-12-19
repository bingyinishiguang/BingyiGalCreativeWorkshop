// 配音接口：GPT-SoVITS api_v2（端口 9880）经由本机 Python 服务。
// 生成是串行的：一次只调一个 /api/localtts/generate；换音色先调 voice-select
// （后端 generate 不从 POST 里接 preset，沿用老 UI 的做法）。
import { apiGet, apiPost }from './client.js'

export const getComponentStatus = () => apiGet('/api/localtts/component')
export const pickTtsComponent = () => apiPost('/api/localtts/component-pick')
export const getVoices = () => apiGet('/api/localtts/voices')
export const getDevices = () => apiGet('/api/localtts/devices')
export const getHardware = () => apiGet('/api/localtts/hardware')
export const getTtsSettings = () => apiGet('/api/localtts/settings')
export const saveTtsSettings = (payload) => apiPost('/api/localtts/settings', payload)
export const selectVoice = (id) => apiPost('/api/localtts/voice-select', { id })
export const generateTake = (payload) => apiPost('/api/localtts/generate', payload)
export const purgeTakes = (ids) => apiPost('/api/localtts/purge-takes', { ids })

// 独立语音合成工具（/voice-synth）：不依赖项目。采用一条候选 → 存进语音库，
// 返回 {name, path, duration, size, url}，url 就是下载地址。
export const adoptVoiceTake = (takeId, name) =>
  apiPost('/api/voice-synth/adopt', { takeId, name })
export const saveVoiceFile = (payload) => apiPost('/api/voice-synth/save', payload)
export const listAdoptedVoices = () => apiGet('/api/voice-synth/list')
export const generateWhole = (text, voice = {}) => apiPost('/api/forge-voice/whole', { text, voice })
export const importWholeAudio = (paths) =>
  apiPost('/api/forge-voice/whole-import', paths ? { paths } : {})

// 试听：逐句走 take 的流地址；整段走项目里存的那条整段音频。
export const takeMediaUrl = (takeId) => `/api/localtts/media?id=${encodeURIComponent(takeId)}`
export const wholeMediaUrl = (projectId) =>
  `/api/forge-voice/whole-media?project=${encodeURIComponent(projectId)}`
