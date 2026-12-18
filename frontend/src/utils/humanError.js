export function humanError(e) {
  const m = (e && e.message) || ''
  return /[\u4e00-\u9fff]/.test(m) ? m : '本地服务未连接，重启软件试试'
}
