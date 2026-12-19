import { defineStore }from 'pinia'

// 界面状态（不存后端）：首页子视图、流水线显隐、画布当前行、轻提示、通知列表。
// castRoot / assetsRoot 只给测试用：立绘页 URL 带 ?castRoot= / ?assetsRoot= 时，
// 画布和立绘页就用替身根目录（Box / 工作区没有 F:\Assets）；PC 上是空的，走默认库。
const TOAST_MS = 2600

// 通知只活在前端内存里：不落 localStorage、不落后端，刷新就清空（够用，也不膨胀）。
// 序号放模块级而不是 state：pinia 的 state 是响应式的，放进去会多一层无意义的依赖追踪。
let noticeSeq = 0
const NOTICE_MAX = 20

export const useUiStore = defineStore('ui', {
  state: () => ({
    homeView: 'workshop',
    showPipelineStrip: false,
    selectedRowId: '',
    toast: '',
    castRoot: '',
    assetsRoot: '',
    feedbackOpen: false,
    notices: [],
  }),
  getters: {
    // 顶栏铃铛上那颗小红点的开关：只要还有未读就亮。
    unreadCount: (state) => state.notices.filter((n) => !n.read).length,
  },
  actions: {
    showHomeView(view) {
      if (['workshop', 'tools', 'all'].includes(view)) this.homeView = view
    },
    togglePipelineStrip() {
      this.showPipelineStrip = !this.showPipelineStrip
    },
    selectRow(id) {
      this.selectedRowId = id || ''
    },
    setCastRoots(castRoot, assetsRoot) {
      this.castRoot = castRoot || ''
      this.assetsRoot = assetsRoot || ''
    },
    showToast(message) {
      clearTimeout(this._toastTimer)
      this.toast = message || ''
      if (!this.toast) return
      // 轻提示同时留一份进通知列表：toast 2.6 秒就消失，事后还能翻。
      // 只在这一处挂钩，20 多个调用点不用动。
      this.pushNotice(this.toast)
      this._toastTimer = setTimeout(() => {
        this.toast = ''
      }, TOAST_MS)
    },
    pushNotice(text) {
      if (!text) return
      this.notices.unshift({ id: ++noticeSeq, text, at: Date.now(), read: false })
      if (this.notices.length > NOTICE_MAX) this.notices.length = NOTICE_MAX
    },
    markNoticesRead() {
      this.notices.forEach((n) => {
        n.read = true
      })
    },
    clearNotices() {
      this.notices = []
    },
    openFeedback() {
      this.feedbackOpen = true
    },
  },
})
