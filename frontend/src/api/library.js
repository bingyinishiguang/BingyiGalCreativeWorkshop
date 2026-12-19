// 立绘库管理接口（sprite_library，SQLite 索引）：
//   列表 / 更新（标签、收藏、改名、备注）/ 移入回收站 / 恢复 / 彻底删除 / 在文件夹中显示
//   图片导入（原生选框 + 提交）/ 链接导入 / 发现未入库图片 / 失联重新定位
//   素材包（列表、预览、复制/链接导入、删除、移除链接）/ 重新扫描。
// 素材库浏览和管理的两边现在都读这一套（方案 B）：浏览的立绘/背景 tab 是
//   GET /api/library 的行（自有行 + 链接行），BGM/音效 tab 还在 forge-assets
//   上（音频进不了只认图片的立绘库，二期没动它）；/api/backgrounds、/api/audio
//   是旧版另一套实现（ProductionAPI），本页不用，别混用。
// 后端一律以 { error } 回中文错（sprite_composer.py _do_post 的统一 except），
//   apiPost 收到非 2xx 就按 body.error 抛错，前端直接显示后端原文。
// 特殊界面模式已移除：永远不传 special=true，后端会 403。
import { apiGet, apiPost }from './client.js'

// GET /api/library?search=&game=&character=&tag=&favorite=1&trash=1&offset=
// → { items, total, tags, games, characters, scopedGames, gameCharacters }，默认每页 48 条。
// item: { id, game, character, body, face, category, width, height, savedAt, updatedAt,
//         deletedAt, displayName, note, favorite, tags, missing }
export function listLibraryItems(params = {}) {
  const qs = new URLSearchParams()
  if (params.search) qs.set('search', params.search)
  if (params.game) qs.set('game', params.game)
  if (params.character) qs.set('character', params.character)
  if (params.tag) qs.set('tag', params.tag)
  if (params.favorite) qs.set('favorite', '1')
  if (params.trash) qs.set('trash', '1')
  if (params.offset) qs.set('offset', String(params.offset))
  const suffix = qs.toString()
  return apiGet(suffix ? `/api/library?${suffix}` : '/api/library')
}

// GET /api/library/image?id=&size=thumb[&trash=1]：缩略图（webp）；不带 size 取原图。
export const libraryThumbUrl = (id, trash) =>
  `/api/library/image?id=${encodeURIComponent(id)}&size=thumb${trash ? '&trash=1' : ''}`
export const libraryImageUrl = (id, trash) =>
  `/api/library/image?id=${encodeURIComponent(id)}${trash ? '&trash=1' : ''}`

// POST /api/library/update { id, displayName, note, favorite, tags? } → 更新后的 item。
// displayName/note/favorite 每次都会整份写回：只改收藏也要把现有的 displayName/note
//   一起传，否则会被清空；tags 不传保留、传空列表清空、传列表整份替换。
export function updateLibraryItem(id, { displayName, note, favorite, tags } = {}) {
  const payload = { id, displayName, note, favorite }
  if (tags !== undefined) payload.tags = tags
  return apiPost('/api/library/update', payload)
}

// POST /api/library/trash { id } → 移入回收站后的 item；
// POST /api/library/restore { id } → 恢复后的 item；
// POST /api/library/delete { id } → { deleted: true }；
// 不存在时后端回 404 { error: '立绘不存在或当前模式不可删除' }（等）。
export const trashLibraryItem = (id) => apiPost('/api/library/trash', { id })
export const restoreLibraryItem = (id) => apiPost('/api/library/restore', { id })
export const deleteLibraryItem = (id) => apiPost('/api/library/delete', { id })

// POST /api/library/reveal { id } → { path, selected }；仅 Windows（explorer 选中文件），
//   非 Windows 后端回 400 '打开文件夹目前仅支持 Windows'。
export const revealLibraryItem = (id) => apiPost('/api/library/reveal', { id })

// POST /api/library/import-pick {} → { paths }：Windows 弹原生多选文件框，取消回 []；
//   非 Windows 后端直接回 []（file_dialog.browse_for_images），前端把空当作没选。
export const pickImportImages = () => apiPost('/api/library/import-pick', {})

// POST /api/library/import-commit { paths, character, game, tags, force }
// → { results, imported, duplicate, warning, rejected }；
//   作品名和角色名都必填（缺一个后端就 400 拒绝，文案见 sprite_composer.py）；
//   单张结果 { name, character, game, reason, width, height, metrics, status, id?, item? }，
//   status 是 imported / duplicate / warning / rejected；warning 是可强制导入的警告，
//   force=true 只覆盖透明度警告，不绕过格式与解码校验。
export function commitLibraryImport({ paths, character, game, tags, force }) {
  return apiPost('/api/library/import-commit', {
    paths,
    character,
    game,
    tags,
    force: force === true,
  })
}

// POST /api/library/link-import { paths, character, game, tags, force, body?, face? }
// → { results, linked, duplicate, warning, rejected }；作品名和角色名都必填（和
//   import-commit 同一套校验文案）；body/face 整批共用，逐文件指定组/表情要按文件调一次；
//   单张结果 { name, character, game, reason, width, height, metrics, status, id?, item? }，
//   status 是 linked / duplicate / warning / rejected；warning 是可强制链接的警告。
export function linkLibraryImport({ paths, character, game, tags, force, body, face }) {
  const payload = { paths, character, game, tags, force: force === true }
  if (body !== undefined) payload.body = body
  if (face !== undefined) payload.face = face
  return apiPost('/api/library/link-import', payload)
}

// POST /api/library/discover { roots?, limit? }
// → { candidates, total, truncated, roots, unavailable }；
//   candidates: [{ path, name, size, mtime }]；roots 不传走后端默认根（forge 立绘根 +
//   背景/道具根，素材包不在里面）；只读发现，不入库、不算哈希。
export function discoverLibrary(payload = {}) {
  return apiPost('/api/library/discover', payload)
}

// POST /api/library/relocate { id, path } → 更新后的 item；
//   只对链接行有效（自有行没有 external_path，不用定位）；
//   路径不存在 / 不是图片 / 已被别的行链接，后端回 400 原文。
export const relocateLibraryItem = (id, path) => apiPost('/api/library/relocate', { id, path })

// POST /api/library/orphans：只扫描库内未被数据库引用的旧图片/缩略图。
// clean 会删除扫描到的文件，前端必须先展示数量与体积，再让用户二次确认。
export const scanLibraryOrphans = () => apiPost('/api/library/orphans', { action: 'scan' })
export const cleanLibraryOrphans = () => apiPost('/api/library/orphans', { action: 'clean' })

// GET /api/packs → { packs: [{ name, path, source }] }，source 是 builtin（本地包）或 link（链接包）。
export const listPacks = () => apiGet('/api/packs')

// POST /api/packs：
//   { action: 'preview', path } → 分析结果 { ok, errors, packName, sourceRoot, pbdCount,
//       txtCount, pngCount, fileCount, totalBytes, games, existing, pngPositionOk, pngChecked }；
//   { action: 'copy'|'link', path, confirmUpdate? } → 分析结果 + { restartRequired: true }（201）；
//   link 只支持已解包的目录，zip 用 link 后端回 400 '压缩包请用「复制导入」…'；
//   { action: 'delete', name } → { ok, name, restartRequired: true }（删本地包文件）；
//   { action: 'remove-link', name } → { ok }（只删链接记录，不删文件）。
// 路径不存在、已存在同名包（未勾确认覆盖）、不支持的压缩格式（.rar/.7z 等）
//   都会在 errors 里或以 { error } 返回，后端原文直接显示。
export function packAction(payload) {
  return apiPost('/api/packs', payload)
}

// POST /api/rescan {} → { cleared, restarting }：清扫描缓存并重启程序，
//   调用前必须让用户知道程序会重启。
export const rescanLibrary = () => apiPost('/api/rescan', {})

// POST /api/settings/choose-pack-dir {} → { path }：服务端原生文件框，选一个素材包 zip；
//   取消回空串。素材库导入素材包时不用手敲路径。
export const choosePackZip = () => apiPost('/api/settings/choose-pack-dir', {})
