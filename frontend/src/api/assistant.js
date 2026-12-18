import { apiGet, apiPost }from './client.js'

// 模型配置和字幕助手共用一份：models 里每项是 { id, name, baseUrl, model, hasApiKey }，
// 密钥只存在服务端，读出来时只有 hasApiKey。
export const getAssistantSettings = () => apiGet('/api/assistant/settings')
// 整份 models 一起存，activeModelId 指向正在用的那个；某项 apiKey 留空表示沿用原来的密钥。
export const saveAssistantSettings = (payload) => apiPost('/api/assistant/settings', payload)
