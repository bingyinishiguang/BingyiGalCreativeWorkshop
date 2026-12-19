// 立绘接口：立绘库（forge-cast）+ 背景/BGM 素材索引（forge-assets），都只读，不搬家。
// root 只给测试用：Box / 工作区没有 F:\Assets 时传替身根目录；PC 上不传，走默认库。
import { apiGet, apiPost }from './client.js'

function withRoot(path, root) {
  if (!root) return path
  const joiner = path.includes('?') ? '&' : '?'
  return `${path}${joiner}root=${encodeURIComponent(root)}`
}

export const listCastWorks = (root) => apiGet(withRoot('/api/forge-cast/works', root))

export const listCastExpressions = (work, role, root) =>
  apiGet(
    withRoot(
      `/api/forge-cast/expressions?work=${encodeURIComponent(work)}&role=${encodeURIComponent(role)}`,
      root,
    ),
  )

// 立绘图地址：按「作品/角色/组/表情」找最接近的一张（后端模糊匹配，缺表情会退到同组任意一张）。
export const castMediaUrl = (work, role, group, expression, root) =>
  withRoot(
    `/api/forge-cast/media?work=${encodeURIComponent(work)}&role=${encodeURIComponent(role)}&group=${encodeURIComponent(group || '')}&expression=${encodeURIComponent(expression || '')}`,
    root,
  )

export const listAssets = (kind, root) =>
  apiGet(withRoot(`/api/forge-assets/list?kind=${encodeURIComponent(kind)}`, root))

// 素材档案只改显示名 / 标签 / 收藏，不复制、改名或搬动外部文件。
// 单条更新保留未传字段；批量更新一次写盘，addTags 是追加而不是覆盖。
export function updateAssetCard(kind, key, patch, root = '') {
  const payload = { kind, key, patch }
  if (root) payload.root = root
  return apiPost('/api/forge-assets/card', payload)
}

export function updateAssetBatch(kind, keys, patch, root = '') {
  const payload = { kind, keys, patch }
  if (root) payload.root = root
  return apiPost('/api/forge-assets/batch', payload)
}

// 背景图 / BGM 试听地址：path 是项目里存的绝对路径。
export const assetMediaUrl = (path, root) =>
  withRoot(`/api/forge-assets/media?path=${encodeURIComponent(path)}`, root)
