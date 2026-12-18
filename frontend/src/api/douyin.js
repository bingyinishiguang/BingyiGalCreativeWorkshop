// 抖音表情下载：登录态留在本机数据目录，列表和图片都由后端转发。
import { apiGet, apiPost }from './client.js'

export function getDouyinStatus() {
  return apiGet('/api/douyin-emoji/status')
}

export function openDouyinLogin() {
  return apiPost('/api/douyin-emoji/open-login', {})
}

export function loginDouyin(cookie) {
  return apiPost('/api/douyin-emoji/login', { cookie })
}

export function startDouyinLoginWindow() {
  return apiPost('/api/douyin-emoji/login-window/start', {})
}

export function getDouyinLoginWindowStatus(job) {
  return apiPost('/api/douyin-emoji/login-window/status', { job })
}

export function cancelDouyinLoginWindow(job) {
  return apiPost('/api/douyin-emoji/login-window/cancel', { job })
}

export function logoutDouyin() {
  return apiPost('/api/douyin-emoji/logout', {})
}

export function listDouyinEmojis() {
  return apiPost('/api/douyin-emoji/list', {})
}

export function downloadDouyinEmojis(ids, folder, includeInStory = true) {
  return apiPost('/api/douyin-emoji/download', { ids, folder, includeInStory })
}

export function importDouyinEmojisToStory(folder) {
  return apiPost('/api/douyin-emoji/import-library', { folder })
}

export function openDouyinFolder(folder) {
  return apiPost('/api/douyin-emoji/open-folder', { folder })
}
