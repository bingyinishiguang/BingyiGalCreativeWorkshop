import { apiPost }from './client.js'

// AI 排表情的五步：看状态 → 认没认过的表情 → 按台词挑图 → 记下被换掉的 → 测连接。
// 模型配置在设置页，走 api/assistant.js。
export const emojiAiStatus = () => apiPost('/api/emoji-story/ai-status')
export const emojiAiLearn = (limit = 72) => apiPost('/api/emoji-story/ai-learn', { limit })
export const emojiAiArrange = (units) => apiPost('/api/emoji-story/ai-arrange', { units })
// 按台词内容分镜：告诉前端哪几句之后换图，换图节奏不写死
export const emojiAiPlan = (rows) => apiPost('/api/emoji-story/ai-plan', { rows })
export const emojiAiReject = (id) => apiPost('/api/emoji-story/ai-reject', { id }).catch(() => null)
export const emojiAiTest = () => apiPost('/api/emoji-story/ai-test')
