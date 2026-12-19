// 立绘合成的纯逻辑（R4 G4）：目录级联、批量队列、进度、文件名、表情搜索。
// 页面只负责调后端和渲染；这些函数不碰 fetch / DOM，方便单测。

export const BATCH_LIMIT = 500
export const BATCH_QUEUE_KEY = 'bingyiBatchQueue'

// ===== 目录级联（catalog 形状见 api/sprite.js 的 getCatalog）=====

export function gamesOf(catalog) {
  return Object.keys(catalog || {})
}

export function charactersOf(catalog, game) {
  return Object.keys((catalog || {})[game]?.characters || {})
}

export function bodiesOf(catalog, game, character) {
  return Object.keys((catalog || {})[game]?.characters?.[character]?.bodies || {})
}

export function facesOf(catalog, game, character, body) {
  return (catalog || {})[game]?.characters?.[character]?.bodies?.[body] || []
}

// 级联修正：上一级变了，下一级还合法就保留，不合法就取第一个（没有就 ''）。
// 和旧版 forge-tools.js 的 renderComposeCharacters/Bodies/Faces 同一条规则。
export function cascadeSelection(catalog, selection) {
  const games = gamesOf(catalog)
  const game = games.includes(selection.game) ? selection.game : (games[0] || '')
  const characters = charactersOf(catalog, game)
  const character = characters.includes(selection.character) ? selection.character : (characters[0] || '')
  const bodies = bodiesOf(catalog, game, character)
  const body = bodies.includes(selection.body) ? selection.body : (bodies[0] || '')
  const faces = facesOf(catalog, game, character, body)
  const face = faces.includes(selection.face) ? selection.face : (faces[0] || '')
  return { game, character, body, face }
}

export function isSelectionComplete(selection) {
  return Boolean(selection.game && selection.character && selection.body && selection.face)
}

// ===== 表情搜索（快速浏览弹窗 / 批量网格共用）=====

export function filterFaces(faces, keyword) {
  const word = (keyword || '').trim().toLowerCase()
  if (!word) return [...(faces || [])]
  return (faces || []).filter((face) => String(face).toLowerCase().includes(word))
}

// ===== 批量队列 =====

export function batchKey(item) {
  return [item.game, item.character, item.body, item.face].join('|')
}

// 把当前姿势下勾选的表情加入队列：去重、上限 500 张。回 { queue, added }。
export function batchQueueAdd(queue, base, faces) {
  const next = [...(queue || [])]
  const existing = new Set(next.map(batchKey))
  let added = 0
  for (const face of faces || []) {
    if (next.length >= BATCH_LIMIT) break
    const item = { ...base, face }
    const key = batchKey(item)
    if (existing.has(key)) continue
    next.push(item)
    existing.add(key)
    added += 1
  }
  return { queue: next, added }
}

export function batchQueueRemove(queue, index) {
  return (queue || []).filter((_, i) => i !== index)
}

export function batchQueueFromStorage(raw) {
  try {
    const parsed = JSON.parse(raw || '[]')
    return Array.isArray(parsed) ? parsed : []
  }catch {
    return []
  }
}

// ===== 批量进度 =====

export function batchProgressPercent(job) {
  const total = job?.total || 0
  if (total <= 0) return 0
  return Math.min(100, Math.round(((job.completed || 0) / total) * 100))
}

export function batchIsDone(job) {
  return job?.state === 'finished' || job?.state === 'failed'
}

export function batchResultText(job) {
  if (!job) return ''
  if (job.state === 'finished') {
    const failed = (job.total || 0) - (job.succeeded || 0)
    return `批量合成完成：成功${job.succeeded || 0}张${failed ? `，失败${failed}张` : ''}`
  }
  if (job.state === 'failed') {
    const errors = (job.errors || []).join('；')
    return `批量合成失败：${errors || '未知原因'}`
  }
  return ''
}

// ===== 导出文件名（和后端 safe_filename 规则对齐：非法字符换 _）=====

export function exportFileName(character, face) {
  const stem = `${character || ''}_${face || ''}`.replace(/[<>:\"/\\|?*]/g, '_')
  return `${stem}.png`
}
