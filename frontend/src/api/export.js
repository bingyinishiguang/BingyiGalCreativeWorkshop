// 导出接口：默认目录、打开文件夹。
import { apiGet, apiPost }from './client.js'

/** 导出默认设置：草稿输出目录（空着 = 剪映自己的草稿目录）。 */
export function getExportOptions() {
  return apiGet('/api/forge-export/options')
}

/** 问问填的这个草稿目录在本机在不在，顺便把本机能探测到的默认目录带回来。 */
export function checkDraftDirectory(path) {
  return apiGet(`/api/forge-export/dir-check?path=${encodeURIComponent(path || '')}`)
}

/** 导出成功后打开草稿所在文件夹（只在 Windows 桌面上能做）。 */
export function openFolder(path) {
  return apiPost('/api/forge-export/open-folder', { path })
}
