// 桌面壳判定：app_launcher.py 起 pywebview 窗口时给 URL 追加 ?shell=desktop，
// 只有这时才显示窗口三键（最小化/最大化/关闭）并启用拖拽；浏览器直连时没有。
export function isDesktopShell(search = '') {
  try {
    return new URLSearchParams(search || '').get('shell') === 'desktop'
  }catch {
    return false
  }
}
