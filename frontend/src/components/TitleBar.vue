<!-- 顶栏常驻 44px：面包屑 + 通知铃铛；窗口三键仅真实桌面壳显示。
     浏览器里没有系统窗口可控制，因此不再摆放只能弹提示的装饰三键。
     桌面壳为 frameless，三键继续通过 window.pywebview.api 调用
     minimize / toggle_maximize / close，拖拽和系统菜单也只在桌面壳生效。 -->
<template>
  <header class="titlebar">
    <div class="drag-zone" @mousedown="onDragStart" @dblclick="onDragDblclick" @contextmenu="onDragMenu">
      <span class="crumb">
        <AppIcon :name="section.icon" />
        <h1 class="crumb-text">{{ section.label }}</h1>
      </span>
    </div>

    <n-button
      quaternary
      class="fb-btn"
      aria-label="意见反馈"
      title="意见反馈"
      @click="feedbackOpen = true"
    >
      <AppIcon name="message" />
    </n-button>

    <n-button
      quaternary
      class="about-btn"
      aria-label="关于"
      title="关于"
      @click="aboutOpen = true"
    >
      <AppIcon name="info" />
    </n-button>

    <NoticeBell />

    <FeedbackDialog v-model:show="feedbackOpen" />
    <AboutDialog v-model:show="aboutOpen" />

    <!-- 浏览器只保留铃铛；桌面版使用 frameless 窗口，这里必须保留真三键。 -->
    <div v-if="isDesktop" class="winbtns">
      <n-button quaternary class="winbtn" title="最小化" aria-label="最小化" @click="winMin">—</n-button>
      <n-button quaternary class="winbtn" :title="maximized ? '还原' : '最大化'" :aria-label="maximized ? '还原' : '最大化'" @click="winMax"><AppIcon :name="maximized ? 'restore' : 'maximize'" /></n-button>
      <n-button quaternary class="winbtn close" title="关闭" aria-label="关闭" @click="winClose"><AppIcon name="close" /></n-button>
    </div>
  </header>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount }from 'vue'
import { NButton }from 'naive-ui'
import { useRoute }from 'vue-router'
import { isDesktopShell }from '../utils/shell.js'
import { useUiStore }from '../stores/ui.js'
import AppIcon from './AppIcon.vue'
import NoticeBell from './NoticeBell.vue'
import FeedbackDialog from './FeedbackDialog.vue'
import AboutDialog from './AboutDialog.vue'

// 桌面壳尚未注入桥时仍给轻提示；正常浏览器不会渲染窗口键。
const ui = useUiStore()

// 路由 → 面包屑。写在这里而不是 router 的 meta：这一轮不许动 router，
// 而且面包屑只是展示，放路由表里反而多一处要同步的地方。
const ROUTE_SECTIONS = {
  '/export': { label: '导出草稿', icon: 'download' },
  '/sprite-compose': { label: '立绘合成', icon: 'image' },
  '/assets': { label: '素材库', icon: 'folder' },
  '/more': { label: '更多功能', icon: 'grid' },
  '/douyin-emoji': { label: '表情下载', icon: 'download' },
  '/voice-synth': { label: '语音合成', icon: 'mic' },
  '/subtitle-recognize': { label: '字幕识别', icon: 'captions' },
  '/subtitle-align': { label: '字幕识别', icon: 'captions' },
  '/settings': { label: '设置', icon: 'settings' },
}
const FALLBACK_SECTION = { label: '创作工坊', icon: 'spark' }

const route = useRoute()
const section = computed(() => (route && ROUTE_SECTIONS[route.path]) || FALLBACK_SECTION)

// 桌面壳判定（URL 带 ?shell=desktop，app_launcher 起窗口时追加）。
// 窗口三键、拖拽和右键系统菜单都只在这个模式启用。
const isDesktop = ref(false)
const maximized = ref(false)
const feedbackOpen = ref(false)
const aboutOpen = ref(false)
onMounted(() => {
  isDesktop.value = isDesktopShell(window.location.search)
  if (isDesktop.value) {
    window.addEventListener('pywebviewready', syncMaxIcon)
    syncMaxIcon()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('pywebviewready', syncMaxIcon)
})

// ===== 窗口三键与拖拽：约定照抄老 UI forge-app.js =====
function chromeApi() {
  return (window.pywebview && window.pywebview.api) || null
}

function syncMaxIcon() {
  const api = chromeApi()
  if (!api) return
  Promise.resolve(api.get_state())
    .then((state) => {
      maximized.value = Boolean(state && state.maximized)
    })
    .catch(() => {})
}

// 桌面页加载早于 pywebviewready 时，点击窗口键也不裸调用空桥。
function needShell() {
  const api = chromeApi()
  if (!api) {
    ui.showToast('窗口键仅桌面版可用')
    return null
  }
  return api
}

function winMin() {
  const api = needShell()
  if (!api) return
  api.minimize()
}

async function winMax() {
  const api = needShell()
  if (!api) return
  await api.toggle_maximize()
  syncMaxIcon()
}

function winClose() {
  const api = needShell()
  if (!api) return
  api.close()
}

// 拖拽只在左端空白区上触发，按钮点的是按钮，不会误拖。
function onDragStart(event) {
  if (!isDesktop.value || event.button !== 0) return
  chromeApi()?.begin_move()
}

async function onDragDblclick() {
  if (!isDesktop.value) return
  const api = chromeApi()
  if (!api) return
  await api.toggle_maximize()
  syncMaxIcon()
}

function onDragMenu(event) {
  if (!isDesktop.value) return
  event.preventDefault()
  chromeApi()?.show_system_menu(event.screenX, event.screenY)
}
</script>

<style scoped>
/* 44px 一条：透明底 + 一条发丝线，不抢主区域的注意力。 */
.titlebar {
  height: 44px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px 0 14px;
  background: transparent;
  border-bottom: 1px solid var(--border-soft);
  user-select: none;
}

/* 左端空白：既放面包屑，也是拖窗口的区域（浏览器里拖拽是空操作）。 */
.drag-zone {
  flex: 1;
  align-self: stretch;
  min-width: 8px;
  display: flex;
  align-items: center;
}

.crumb {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: var(--fs-caption);
  color: var(--muted);
  letter-spacing: 0.04em;
}

.crumb svg {
  width: 14px;
  height: 14px;
  color: var(--faint);
}

.crumb-text {
  margin: 0;
  color: var(--text);
  font-size: var(--fs-body);
  font-weight: 500;
  line-height: 1;
}

/* 反馈/关于按钮跟铃铛同尺寸，颜色压到次要，不抢窗口三键 */
.fb-btn,
.about-btn {
  width: var(--btn-md);
  height: var(--btn-md);
  padding: 0;
  flex-shrink: 0;
  border-radius: var(--radius-md);
  color: var(--muted);
}

.fb-btn:hover,
.about-btn:hover {
  color: var(--text);
}

.fb-btn svg,
.about-btn svg {
  width: 16px;
  height: 16px;
}
.fb-btn :deep(.app-icon) {
  width: 16px;
  height: 16px;
}

.winbtns {
  display: flex;
  flex-shrink: 0;
  border-left: 1px solid var(--border-soft);
  margin-left: 4px;
  padding-left: 6px;
}

.winbtn {
  width: var(--btn-md);
  height: var(--btn-md);
  padding: 0;
  color: var(--muted);
  font-size: 13px;
  border-radius: var(--radius-sm);
}
.winbtn :deep(.app-icon) {
  width: 15px;
  height: 15px;
}

/* 关闭键 hover 是整块红底（Windows 习惯），盖过 NButton 的淡色 hover */
.winbtn.close:hover {
  background: var(--danger) !important;
  color: var(--text) !important;
}
</style>
