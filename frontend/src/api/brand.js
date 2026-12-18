import { apiGet }from './client.js'

// GET /api/brand → { appName, appNameEn, tagline, version, creator, copyright, ... }
// 关于卡片只用 appName / version / tagline；versionLabel（“开发中”）不显示。
export function getBrand() {
  return apiGet('/api/brand')
}
