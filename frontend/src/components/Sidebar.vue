<!-- 左侧边栏（R36 按 VoiceStudio 实测度量重做）：
     结构与度量来源 electron/src/renderer/src/components/app-shell/workspace-sidebar.tsx +
     workspace-menu.tsx：品牌行右侧就是收起按钮；导航项 32px 高 / 13px 字 / 16px 图标 /
     10px 内边距；hover 一层白色渐变洗 + 内高光 + 一枚柔和投影，每个图标各带一种微动效。
     行为照旧（可拖拽改宽、≤1200px 自动收成 48px 图标栏、Ctrl+B 切换）；
     选中态保持 R35 已认可的横向渐变淡底 + 右端发光小圆点，只补一条顶部内高光。
     导航只有三项：立绘合成 / 素材库 / 更多功能；设置固定在底部，标题栏不再重复这个入口。 -->
<template>
  <aside class="sidebar" :class="{ collapsed }" :style="{ width: widthPx + 'px' }" aria-label="导航">
    <div class="side-head">
      <!-- 一颗按钮两个身份（R38，照用户给的 VoiceStudio 做法）：
           · 展开态 = 品牌入口，点了回首页（行为不变）；
           · 收起态 = 那一格就是「展开侧边栏」按钮：默认显示应用图标，悬浮/聚焦时图标淡出、
             原地浮现 32×32 方钮，点一下展开。收起态不再另设任何独立按钮。
           title/aria-label 跟着身份换，屏幕阅读器读到的就是当前点下去会发生什么。 -->
      <n-button
        quaternary
        class="brand"
        @click="onBrandClick"
        :title="collapsed ? '展开侧边栏Ctrl+B' : '回到首页'"
        :aria-label="collapsed ? '展开侧边栏' : '冰翼Gal创作工坊'"
      >
        <!-- src 走绑定：静态 src="/app-icon.png" 会被 SFC 编译器当资源导入，vitest 收不到这个文件 -->
        <img :src="appIcon" alt="" class="brand-icon" />
        <span v-if="!collapsed" class="brand-text">冰翼<b>Gal</b>创作工坊</span>
        <span v-if="collapsed" class="brand-toggle"><AppIcon name="panel-left-open" /></span>
      </n-button>

      <!-- 展开态专属的收起按钮：画「方框 + 竖线」，安静地贴在品牌行右端，不抢导航的视觉份量。
           收起态不渲染（收起态的展开入口是上面那格品牌图标，见 .brand-toggle）。
           不放 .tip（收起态只有 48px，tip 会盖住按钮本身），信息走 title 属性。 -->
      <n-button
        v-if="!collapsed"
        quaternary
        class="collapse-btn"
        @click="toggleCollapsed"
        :title="collapsed ? '展开侧边栏Ctrl+B' : '收起侧边栏Ctrl+B'"
        :aria-label="collapsed ? '展开侧边栏' : '收起侧边栏'"
        :aria-expanded="!collapsed"
      >
        <AppIcon :name="collapsed ? 'panel-left-open' : 'panel-left'" />
      </n-button>
    </div>

    <!-- 菜单度量一整套锁在「两条左竖线」上（R44 全局排版修复）：
         · 图标列左竖线 = 侧栏内边距8 + rootIndent10 = 18px，品牌图标、分组标题、菜单图标格共用；
         · 文字列左竖线 = 18 + 图标格28 + 间距8 = 54px，品牌字、菜单标签共用。
         icon-size 28 = 品牌图标同宽，图标格与品牌图标同格对齐；indent 归零让分组子项和根项同缩进
         （naive 默认分组子项是 indent/2 + 组缩进，天然多出16px，就是上一版四列各自为政的原因）。 -->
    <n-menu
      class="nav"
      :value="route.path"
      :collapsed="collapsed"
      :collapsed-width="32"
      :collapsed-icon-size="16"
      :icon-size="28"
      :root-indent="10"
      :indent="0"
      :options="navOptions"
      :render-label="renderNavLabel"
      :render-icon="renderNavIcon"
      :theme-overrides="menuTheme"
    />

    <!-- 底部回到「分隔线 + 设置」两件套：收起态的展开入口在品牌那一格，底部不放按钮。 -->
    <div class="side-foot">
      <div class="divider"></div>
      <n-menu
        class="foot-nav"
        :value="route.path"
        :collapsed="collapsed"
        :collapsed-width="32"
        :collapsed-icon-size="16"
        :icon-size="28"
        :root-indent="10"
        :indent="0"
        :options="footOptions"
        :render-label="renderNavLabel"
        :render-icon="renderNavIcon"
        :theme-overrides="menuTheme"
      />
    </div>
  </aside>
</template>

<script setup>
import { ref, computed, h, onMounted, onBeforeUnmount }from 'vue'
import { RouterLink, useRoute, useRouter }from 'vue-router'
import { NButton, NMenu }from 'naive-ui'
import AppIcon from './AppIcon.vue'

// motion：每个图标各一种 hover 微动效（lift / nudge / tilt），三项目录不重样。
const NAV_ITEMS = [
  { to: '/export', label: '导出草稿', icon: 'download', motion: 'lift' },
  { to: '/sprite-compose', label: '立绘合成', icon: 'image', motion: 'nudge' },
  { to: '/assets', label: '素材库', icon: 'folder', motion: 'tilt' },
  { to: '/more', label: '更多功能', icon: 'grid', motion: 'lift' },
]

const appIcon = '/app-icon.png'

const COLLAPSED_KEY = 'bgcw.sidebar.collapsed'
// 展开态宽度写死 196：横向不再给拖动，多宽就多宽，收起态 Windows 48px（Mac 是 64px）。
const WIDTH_FIXED = 196
const WIDTH_COLLAPSED = 48

const router = useRouter()
const route = useRoute()

// 导航走 NMenu：label 渲染成 RouterLink（href/右键新开都保留），icon 套回原来的
// .nav-icon 壳子，hover 微动效的 data-motion 不变。选中态由 route.path 驱动。
const menuTheme = {
  itemHeight: '32px',
  itemTextColor: 'var(--muted)',
  itemTextColorHover: 'var(--text)',
  itemTextColorActive: 'var(--text)',
  itemTextColorActiveHover: 'var(--text)',
  itemColorHover: 'rgba(105, 184, 239, 0.08)',
  itemColorActive: 'rgba(105, 184, 239, 0.1)',
  itemColorActiveHover: 'rgba(105, 184, 239, 0.1)',
  itemIconColor: 'var(--muted)',
  itemIconColorHover: 'var(--text)',
  itemIconColorActive: 'var(--accent-bright)',
  itemIconColorActiveHover: 'var(--accent-bright)',
  groupTextColor: 'var(--faint)',
  fontSize: '13px',
}

const navOptions = [
  {
    type: 'group',
    label: '工具',
    key: 'tools',
    children: NAV_ITEMS.map((item) => ({ label: item.label, key: item.to, iconName: item.icon, motion: item.motion })),
  },
]

const footOptions = [{ label: '设置', key: '/settings', iconName: 'settings' }]

function renderNavLabel(option) {
  return h(RouterLink, { to: option.key, class: 'nav-link', title: option.label, 'aria-label': option.label }, { default: () => option.label })
}

function renderNavIcon(option) {
  return h('span', { class: 'nav-icon', 'data-motion': option.motion }, [h(AppIcon, { name: option.iconName })])
}
const collapsed = ref(false)

const widthPx = computed(() => (collapsed.value ? WIDTH_COLLAPSED : WIDTH_FIXED))

function goHome() {
  router.push('/export')
}

// 品牌那一格点下去做什么，取决于当前形态（R38，照 VoiceStudio）：
// 收起态这一格画的就是「展开侧边栏」方钮 —— 点它展开；
// 展开态它就是品牌入口 —— 点它回首页，行为与 R34 一致。
function onBrandClick() {
  if (collapsed.value) {
    toggleCollapsed()
    return
  }
  goHome()
}

function toggleCollapsed() {
  collapsed.value = !collapsed.value
  try {
    localStorage.setItem(COLLAPSED_KEY, collapsed.value ? '1' : '0')
  }catch {
    // 隐私模式写不进 localStorage 也不影响用，宽度只活在这一回。
  }
}

function onKeydown(event) {
  if ((event.ctrlKey || event.metaKey) && (event.key === 'b' || event.key === 'B')) {
    event.preventDefault()
    toggleCollapsed()
  }
}

let mediaQuery = null
function onMediaChange(event) {
  collapsed.value = event.matches
}

// 收起状态记在 localStorage；宽度固定 196，不再读写宽度键。

onMounted(() => {
  try {
    const savedCollapsed = localStorage.getItem(COLLAPSED_KEY)
    if (savedCollapsed === '1' || savedCollapsed === '0') {
      collapsed.value = savedCollapsed === '1'
    }else if (typeof window.matchMedia === 'function') {
      collapsed.value = window.matchMedia('(max-width: 1200px)').matches
    }
  }catch {
    // localStorage 不可用时用默认值。
  }
  window.addEventListener('keydown', onKeydown)
  if (typeof window.matchMedia === 'function') {
    mediaQuery = window.matchMedia('(max-width: 1200px)')
    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', onMediaChange)
    }else if (typeof mediaQuery.addListener === 'function') {
      mediaQuery.addListener(onMediaChange)
    }
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  if (mediaQuery) {
    if (typeof mediaQuery.removeEventListener === 'function') {
      mediaQuery.removeEventListener('change', onMediaChange)
    }else if (typeof mediaQuery.removeListener === 'function') {
      mediaQuery.removeListener(onMediaChange)
    }
  }
})
</script>

<style scoped>
/* 三行网格：品牌行 / 导航（可滚）/ 底部（分隔线 + 设置）。overflow 一律交给内层。 */
.sidebar {
  flex-shrink: 0;
  height: 100vh;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 6px;
  padding: 12px 8px 10px;
  background: var(--bg-elevated);
  border-right: 1px solid var(--border-soft);
  position: relative;
  user-select: none;
}

/* ===== 品牌行（品牌 + 收起按钮） ===== */
.side-head {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

/* 品牌字整串纯白（R37）：用户要「确保是白色」，所以不用带蓝调的 --text，
   同时让 <b>Gal</b> 只保留字重、颜色继承，不再单独染成 --accent-bright。 */
.brand {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
  gap: 8px;
  height: 40px;
  /* 10px 内边距 = 菜单项的内边距：品牌图标、分组标题、菜单图标共用一条左竖线。
     右内边距收到 4px：全名比旧名长两个字，给品牌字多让 6px，196px 里才不撑出省略号。 */
  padding: 0 4px 0 10px;
  border-radius: 8px;
  background: none;
  border: none;
  color: var(--text);
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.03em;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
  position: relative;
}

.brand:hover {
  background: rgba(255, 255, 255, 0.05);
}

.brand :deep(.n-button__content) {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

.brand-icon {
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: 8px;
  object-fit: cover;
  /* 图标不再带常驻描边/光晕；只有收起态 hover 时才出现展开按钮。 */
  /* 收起态悬浮时让位给 .brand-toggle（见下方规则）。 */
  transition: opacity var(--dur-fast) var(--ease);
}

.brand-text {
  /* 全名「冰翼Gal创作工坊」14px 会撑出省略号，收到 12px 放下 */
  font-size: 12px;
  letter-spacing: 0.01em;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.brand-text b {
  font-weight: 600;
  /* R37：颜色继承父级（纯白），不再是天蓝 --accent-bright。 */
  color: inherit;
}

/* 收起态专属：盖在应用图标原位上的「展开侧边栏」方钮（R38，照 VoiceStudio）。
   绝对定位于 .brand 正中央，32×32 与收起态的 .brand 同尺寸，不会撑破 48px 轨道。
   平时 opacity:0 + pointer-events:none，悬浮/键盘聚焦到这一格时才浮现。 */
.brand-toggle {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border-soft);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.06);
  color: var(--text);
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--dur-fast) var(--ease), background-color var(--dur-fast) var(--ease);
}

.brand-toggle svg {
  width: 16px;
  height: 16px;
}

/* 收起态：悬浮 / 键盘聚焦时，图标淡出、方钮淡入 —— 那一格原地变成「展开」按钮。 */
.sidebar.collapsed .brand:hover .brand-icon,
.sidebar.collapsed .brand:focus-visible .brand-icon {
  opacity: 0;
}

.sidebar.collapsed .brand:hover .brand-toggle,
.sidebar.collapsed .brand:focus-visible .brand-toggle {
  opacity: 1;
  pointer-events: auto;
}

.sidebar.collapsed .brand:hover .brand-toggle {
  background: rgba(255, 255, 255, 0.1);
}

/* 收起按钮：28px 方框，安静地贴在品牌行右端，不抢导航的视觉份量。 */
.collapse-btn {
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  padding: 0;
  border: 1px solid var(--border-soft);
  border-radius: 8px;
  color: var(--muted);
}

.collapse-btn svg {
  width: 16px;
  height: 16px;
}

/* ===== 导航（分组标签一起滚） ===== */
.nav {
  min-height: 0;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding-right: 2px;
}

.nav :deep(.n-menu-item-group-title) {
  font-size: var(--fs-caption);
  font-weight: 500;
  letter-spacing: 0.08em;
  color: var(--faint);
  padding: 0 10px;
  margin: 4px 0;
}

/* 下面这几条打的都是 naive 渲染出来的内层（.nav-icon / .nav-link 是 h() 建的，
   .n-menu-item-content 是菜单内层），scoped 的 data-v 落不到它们头上，
   必须 :deep 才真正生效。R44 全局排查发现：上一版这几条全是死规则，
   图标尺寸、图标间距、hover 微动效从来没按设计跑过。 */
/* 链接铺满菜单项整格：点图标右侧空白也能跳，命中区从 17px 文字高扩到 32px 整行 */
.sidebar :deep(.n-menu-item-content-header) {
  display: flex;
  align-items: center;
  align-self: stretch;
  min-width: 0;
}

.sidebar :deep(.nav-link) {
  display: flex;
  align-items: center;
  align-self: stretch;
  flex: 1;
  min-width: 0;
  color: inherit;
  text-decoration: none;
}

.sidebar :deep(.nav-icon) {
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.sidebar :deep(.nav-icon svg) {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

/* 展开态图标格左对齐（R44）：28px 图标格只当「列」用，16px 字形贴格子左缘，
   于是品牌图标左缘、分组标题、菜单字形、底部设置字形全在 18px 一条竖线上；
   收起态格子居中（48px 图标栏按中线对齐，见下方收起态规则）。 */
.sidebar:not(.collapsed) :deep(.n-menu-item-content__icon) {
  justify-content: flex-start;
}

/* 每个图标一种 hover 微动效，时长 400–440ms；keyframes 一次跑到头，不来回弹。 */
.sidebar :deep(.n-menu-item-content:hover .nav-icon[data-motion='lift']) {
  animation: nav-icon-lift 400ms var(--ease) both;
}

.sidebar :deep(.n-menu-item-content:hover .nav-icon[data-motion='nudge']) {
  animation: nav-icon-nudge 400ms var(--ease) both;
}

.sidebar :deep(.n-menu-item-content:hover .nav-icon[data-motion='tilt']) {
  animation: nav-icon-tilt 440ms var(--ease) both;
}

@keyframes nav-icon-lift {
  45% {
    transform: translateY(-2px);
  }
}

@keyframes nav-icon-nudge {
  45% {
    transform: translateX(3px);
  }
}

@keyframes nav-icon-tilt {
  40% {
    transform: rotate(-12deg);
  }
  72% {
    transform: rotate(6deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .sidebar :deep(.nav-icon) {
    animation: none !important;
  }
}

/* ===== 底部：发丝线 +（收起态才有的）收起按钮 + 设置 ===== */
.side-foot {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
  min-width: 0;
}

.divider {
  height: 1px;
  flex-shrink: 0;
  background: var(--border-soft);
  margin: 6px 2px;
}

.settings-item {
  flex-shrink: 0;
}

/* ===== 收起态（48px）：一条图标栏，全部居中 ===== */
.sidebar.collapsed {
  padding: 10px 8px;
}

/* R37：收起态标题行只剩品牌图标一个元素，不再需要竖排（原来的 flex-direction: column
   是为了把收起按钮摞在品牌下面，按钮已挪到底部；R38 起底部那颗也删了，
   收起态的展开入口就是这一格本身）。 */
.sidebar.collapsed .brand {
  flex: none;
  width: 32px;
  height: 32px;
  padding: 0;
  gap: 0;
  justify-content: center;
}

.sidebar.collapsed .brand-text {
  display: none;
}

/* 收起态品牌格：内容居中，28px 图标才正落在 48px 轨道的中线上
   （展开态内容铺满走左对齐，两种形态各配各的对齐）。 */
.sidebar.collapsed .brand :deep(.n-button__content) {
  justify-content: center;
}

/* 收起态分组标题：naive 收起时只藏标签不藏标题，48px 里「工具」被挤成两字竖排，
   图标栏不需要组标题，直接藏掉。 */
.sidebar.collapsed .nav :deep(.n-menu-item-group-title) {
  display: none;
}

/* 收起态的菜单提示由 NMenu 自带（hover 浮出文字），这里只清掉展开态给滚动条留的余量，
   图标才和品牌图标严格对齐。 */
.sidebar.collapsed .nav {
  padding-right: 0;
}

/* 收起态品牌那一格的悬浮提示（R38）：这一格现在点下去是「展开」，提示语跟着改成
   「展开侧边栏Ctrl+B」，与按钮的 title / aria-label 语义一致，不再写工坊名字
   （写工坊名字会让人以为点下去还是回首页）。 */
.sidebar.collapsed .brand:hover::after {
  content: '展开侧边栏Ctrl+B';
  position: absolute;
  left: calc(100% + 10px);
  top: 50%;
  transform: translateY(-50%);
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  color: var(--text);
  font-size: var(--fs-body-sm);
  padding: 6px 10px;
  white-space: nowrap;
  box-shadow: var(--shadow-2);
  z-index: 60;
  pointer-events: none;
}

/* 宽度固定 196，右沿不再有拖拽条，也就没有焦点提示线那一套。 */
</style>
