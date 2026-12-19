import { apiGet, apiPost }from './client.js'

// 意见反馈：后端先写本地 工作数据/反馈/，配了服务器地址再顺手发一份。

export function sendFeedback(payload) {
  return apiPost('/api/feedback', payload)
}

export function getFeedbackSummary() {
  return apiGet('/api/feedback')
}

export function openFeedbackFolder() {
  return apiPost('/api/feedback/open')
}

// 补发上次没发出去的那几条，回 {sent, pending}
export function retryFeedback() {
  return apiPost('/api/feedback/retry')
}
