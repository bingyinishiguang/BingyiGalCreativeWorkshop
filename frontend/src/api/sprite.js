// 立绘合成的后端接口（R4 G4）。后端在 backend/sprite_composer.py（服务端入口同一进程），
// 路由早已注册，前端之前零调用。5 条旧路由全部在工作区真服务上调通过（见 README R4 小节）。
// 注意：服务端下发的 catalog 只含普通姿势（build_catalog_bytes 里过滤掉了非 normal），
// 所以预览/导出/批量都不用带 special=1；批量接口本身也只接受普通组合。
import { apiGet, apiPost }from './client.js'

// 素材目录：{ 作品: { characters: { 角色: { bodies: { 姿势: [表情] }, bodyCategories, isolatedBodies } } } }
export function getCatalog() {
  return apiGet('/api/catalog')
}

// 单张合成预览 / 导出用的 query（game / character / body / face）。
export function composeQuery(selection) {
  const params = new URLSearchParams({
    game: selection.game,
    character: selection.character,
    body: selection.body,
    face: selection.face,
  })
  return params.toString()
}

export function previewUrl(selection, cacheBuster = Date.now()) {
  return `/api/preview?${composeQuery(selection)}&t=${cacheBuster}`
}

export function exportUrl(selection) {
  return `/api/export?${composeQuery(selection)}`
}

export function exportFile(selection) {
  return apiPost('/api/export-file', selection)
}

// 表情小图：默认 240，size='detail' 时 640。
export function expressionPreviewUrl(selection, size = '') {
  const query = composeQuery(selection)
  return `/api/expression-preview?${query}${size ? `&size=${size}` : ''}`
}

// 开始批量合成：items 是 [{ game, character, body, face }]，回 { id }（202）。
export function startBatch(items) {
  return apiPost('/api/custom-batch', { items })
}

// 查批量任务：回 { id, state, total, completed, succeeded, current, errors, output }。
export function getBatchJob(id) {
  return apiGet(`/api/custom-batch?id=${encodeURIComponent(id)}`)
}

// 打开冰翼取用精灵（更多功能页）：POST /api/picker/open，body 不带参数。
// 成功回 {ok: true}；失败时后端报中文错
// （如「冰翼取用精灵目前仅支持 Windows」「没找到带PySide6的Python」），
// apiPost 会把它抛成 Error，调用方直接拿 e.message 展示。
export function openPicker() {
  return apiPost('/api/picker/open', {})
}

// 问一句取用精灵打不打得开（更多功能页的卡片）：GET /api/picker/status，
// 回 { ok, available, detail }。只查不启动，detail 是可用时“可用”、不可用时的原因。
export function getPickerStatus() {
  return apiGet('/api/picker/status')
}
