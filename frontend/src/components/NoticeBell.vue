<!-- 通知铃铛（R36）：顶栏右侧、窗口三键左边，位置照 VoiceStudio 主区顶栏。
     数据源是 ui store 的 notices（showToast 顺手 push 一份），所以后端还没接通知接口也能用。
     交互：点开合、开即已读（未读条目仍以左侧竖条标出"这次打开时是新的"）、
     点外部 / Esc / 换路由自动关；清空按钮只在有内容时出现。
     红点只画一个小圆点，不写数字——顶栏位置太窄，数字会挤成一团。 -->
<template>
  <div class="notice-bell" ref="root">
    <n-popover
      trigger="click"
      placement="bottom-end"
      :show-arrow="false"
      class="notice-pop"
      style="width: 300px; padding: 8px"
      :show="open"
      @update:show="onShowChange"
    >
      <template #trigger>
        <n-badge dot :show="ui.unreadCount > 0">
          <n-button
            quaternary
            class="bell-btn"
            aria-label="通知"
            aria-haspopup="dialog"
            :aria-expanded="open"
            title="通知"
          >
            <AppIcon name="bell" />
          </n-button>
        </n-badge>
      </template>
      <div class="pop-head">
        <span class="pop-title">通知</span>
        <n-button v-if="ui.notices.length" quaternary size="tiny" class="pop-clear" @click="ui.clearNotices()">
          清空
        </n-button>
      </div>

      <ul v-if="ui.notices.length" class="pop-list">
        <li
          v-for="notice in ui.notices"
          :key="notice.id"
          class="pop-item"
          :class="{ 'is-new': isFresh(notice.id) }"
        >
          <span class="pop-text">{{ notice.text }}</span>
          <time class="pop-time">{{ relativeTime(notice.at) }}</time>
        </li>
      </ul>
      <n-empty v-else class="pop-empty" size="small" description="暂无通知" />
    </n-popover>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount }from 'vue'
import { NBadge, NButton, NEmpty, NPopover }from 'naive-ui'
import { useRoute }from 'vue-router'
import { useUiStore }from '../stores/ui.js'
import AppIcon from './AppIcon.vue'

const MINUTE = 60 * 1000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR
// 相对时间每 30 秒刷一次就够了（最小刻度是「分钟」）。
const TICK_MS = 30 * 1000

const ui = useUiStore()
const route = useRoute()
const root = ref(null)
const open = ref(false)
// 打开那一刻的未读 id 快照：标记已读后仍能标出"这次打开看到的新条目"。
const freshIds = ref([])
// 相对时间的基准；开面板时起个 30 秒的定时器推它。
const now = ref(Date.now())

let tickTimer = null

const routePath = computed(() => (route && route.fullPath) || '')

function isFresh(id) {
  return freshIds.value.includes(id)
}

/**
 * 把时间戳说成人话：刚刚 / N 分钟前 / N 小时前 / N 天前。
 * @param {number} at 毫秒时间戳
 * @returns {string} 相对时间文案
 */
function relativeTime(at) {
  const diff = now.value - at
  if (!Number.isFinite(diff) || diff < MINUTE) return '刚刚'
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)}分钟前`
  if (diff < DAY) return `${Math.floor(diff / HOUR)}小时前`
  return `${Math.floor(diff / DAY)}天前`
}

function startTick() {
  stopTick()
  now.value = Date.now()
  tickTimer = setInterval(() => {
    now.value = Date.now()
  }, TICK_MS)
}

function stopTick() {
  if (tickTimer) {
    clearInterval(tickTimer)
    tickTimer = null
  }
}

function openPanel() {
  // 先快照未读，再标已读——顺序反了竖条就永远不会出现。
  freshIds.value = ui.notices.filter((n) => !n.read).map((n) => n.id)
  open.value = true
  ui.markNoticesRead()
  startTick()
}

function close() {
  open.value = false
  stopTick()
}

function onShowChange(next) {
  if (next) openPanel()
  else close()
}

function onDocMousedown(event) {
  if (!open.value) return
  const el = root.value
  if (el && event.target instanceof Node && el.contains(event.target)) return
  // 弹层内容 teleport 到 body，不在 root 里面，点弹层内部不算点外面
  const pop = document.querySelector('.notice-pop')
  if (pop && event.target instanceof Node && pop.contains(event.target)) return
  close()
}

function onDocKeydown(event) {
  if (event.key === 'Escape') close()
}

// 换路由就关掉：面板是绝对定位的浮层，跨页留着会显得卡住。
watch(routePath, () => {
  if (open.value) close()
})

onMounted(() => {
  document.addEventListener('mousedown', onDocMousedown)
  document.addEventListener('keydown', onDocKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocMousedown)
  document.removeEventListener('keydown', onDocKeydown)
  stopTick()
})
</script>

<style scoped>
.notice-bell {
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
}

.bell-btn {
  width: var(--btn-md);
  height: var(--btn-md);
  padding: 0;
  border-radius: var(--radius-md);
  color: var(--muted);
}

.bell-btn svg {
  width: 16px;
  height: 16px;
}

/* 弹层宽度与内边距（定位/阴影交给 NPopover）。 */
.notice-pop {
  width: 300px;
  padding: 8px;
}

.pop-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 4px 6px;
}

.pop-title {
  font-size: var(--fs-body-sm);
  font-weight: 600;
  color: var(--text);
}

.pop-clear {
  color: var(--muted);
  font-size: var(--fs-caption);
}

.pop-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 320px;
  overflow-y: auto;
}

.pop-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-md);
  font-size: var(--fs-body-sm);
  line-height: 1.6;
  color: var(--text);
}

/* 打开时仍是新的条目：左侧 2px 主色竖条 + 一档更淡的主色底。 */
.pop-item.is-new {
  background: var(--accent-softer);
}

.pop-text {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.pop-time {
  flex-shrink: 0;
  font-size: var(--fs-caption);
  color: var(--faint);
  white-space: nowrap;
}

.pop-empty {
  padding: 24px 0;
}
</style>
