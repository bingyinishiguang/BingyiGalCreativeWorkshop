<!-- R34 简化版壳子（2026-11-20）：左侧边栏 + 右边一列（顶栏 + 主区域）。
     导航和设置入口都在侧边栏里；顶栏（R35）只剩窗口镶边——拖拽区 + 窗口三键。
     悬浮宠物已拿掉（R34）；2026-11-27 导出页那版妃爱也整组撤下，
     PetCompanion.vue、pet.js、pet-*.png 一类旧文件都归到 legacy/ 里。 -->
<template>
  <n-config-provider :theme="darkTheme" :theme-overrides="naiveOverrides">
  <n-dialog-provider>
  <n-message-provider>
  <div class="shell">
    <Sidebar />
    <div class="body">
      <TitleBar />
      <main class="main">
        <RouterView />
      </main>
    </div>
    <div v-if="ui.toast" class="toast">{{ ui.toast }}</div>
    <UpdateGate v-if="updateInfo" :info="updateInfo" @dismiss="updateInfo = null" />
  </div>
  </n-message-provider>
  </n-dialog-provider>
  </n-config-provider>
</template>

<script setup>
import { onMounted, ref }from 'vue'
import { useUiStore }from './stores/ui.js'
import TitleBar from './components/TitleBar.vue'
import Sidebar from './components/Sidebar.vue'
import UpdateGate from './components/UpdateGate.vue'
import { checkUpdate }from './api/update.js'
import { NConfigProvider, NDialogProvider, NMessageProvider, darkTheme }from 'naive-ui'
import { naiveOverrides }from './styles/naive-theme.js'

const ui = useUiStore()
const updateInfo = ref(null)

onMounted(async () => {
  // 启动检查：断网/404/JSON 坏了都静默放行，不弹错；只有服务器明确返回新版才拦。
  try {
    const result = await checkUpdate()
    if (result?.available) updateInfo.value = result
  }catch {
    // 离线不拦启动
  }
})
</script>

<style scoped>
.shell {
  display: flex;
  height: 100vh;
  background: var(--bg);
  color: var(--text);
}

.body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.main {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  /* 主区域一层极淡的主色氛围光：侧边栏有渐变，右边不铺一点光会显得"空一块"。 */
  background: var(--bg);
}

/* 轻提示：只报信，不挡操作（R35：胶囊 + 毛玻璃）。 */
.toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  background: rgba(14, 28, 48, 0.92);
  backdrop-filter: blur(10px);
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  box-shadow: var(--shadow-2);
  color: var(--text);
  font-size: var(--fs-body);
  padding: 9px 18px;
  pointer-events: none;
  z-index: 50;
  white-space: nowrap;
  max-width: calc(100vw - 40px);
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
