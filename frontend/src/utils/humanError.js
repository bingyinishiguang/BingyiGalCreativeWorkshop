export function humanError(e) {
  const m = (e && e.message) || ''
  if (/WinError\s*32|另一个程序正在使用此文件|being used by another process/i.test(m)) {
    return '文件被占用了，先关掉剪映或换个草稿名再试'
  }
  return /[\u4e00-\u9fff]/.test(m) ? m : '本地服务未连接，重启软件试试'
}
