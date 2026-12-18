import { apiGet, apiPost }from './client.js'

// 恢复默认就存这一份（和后端 AppSettings._defaults 对得上）：
// 只有保存位置四项，AI 模型的 key 在另一套设置里，恢复默认碰不到它。
export const DEFAULT_SETTINGS = { singleMode: 'folder', singlePath: '', batchPath: '', dragPath: '' }

// GET /api/settings → 快照（含 default* / effective* 生效路径）
export function getSettings() {
  return apiGet('/api/settings')
}

// POST /api/settings → 保存后的快照；文件夹不存在后端会报中文错
export function saveSettings(values) {
  return apiPost('/api/settings', values)
}

// POST /api/settings/choose-folder → { path }（服务端原生目录框；取消返回空串）
// target 是 single | batch | drag；initial 是框打开时的初始目录。
// signal 用来等框超时或手动取消：服务是脱机起的，框弹不出来，不能无限等。
export function chooseFolder(target, initial, signal) {
  return apiPost('/api/settings/choose-folder', { target, initial }, { signal })
}
