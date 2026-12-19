import { apiGet, apiPost }from './client.js'

// POST /api/update/check → 查一次服务器上的 latest.json。
// 失败也返回 200：{ available: false, error: '...' }；启动时失败静默放行，
// 只有服务器明确返回新版才进入强制更新页。
export function checkUpdate() {
  return apiPost('/api/update/check')
}

// POST /api/update/download/start → 下载上次检查里的安装包。
// 地址和 sha256 都由后端记着，前端不传 URL；返回状态或错误。
export function startUpdateDownload() {
  return apiPost('/api/update/download/start')
}

// GET /api/update/download/status → 下载/校验进度，供更新页轮询。
export function getUpdateDownloadStatus() {
  return apiGet('/api/update/download/status')
}

// POST /api/update/install → sha256 校验通过后启动安装程序。
// 只认后端上次检查/下载的文件，前端不能指定路径。
export function installUpdate() {
  return apiPost('/api/update/install')
}

// POST /api/update/open → 打开上次检查结果里的下载页。
// 设置页的“打开下载页”还留着；启动强制更新走 download/install。
export function openUpdateDownload() {
  return apiPost('/api/update/open')
}
