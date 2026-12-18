<!-- 表情下载：登录用户自己的抖音，拉最近一批自定义表情，勾选后存到本地。 -->
<template>
  <div class="douyin-pane page-pane">
    <div class="toolbar page-head">
      <n-button quaternary size="small" class="back-btn" @click="router.push('/more')">
        <AppIcon name="chevron-left" />返回更多功能
      </n-button>
    </div>

    <div v-if="statusLoading" class="status-row">
      <n-tag round>正在检查登录状态…</n-tag>
    </div>
    <div v-else class="status-row">
      <n-tag round :type="capability?.ok ? 'success' : 'warning'">
        {{ capability?.ok ? '下载组件可用' : '下载组件不可用' }}
      </n-tag>
      <n-tag v-if="loggedIn" round type="success">已登录：{{ nickname || '抖音账号' }}</n-tag>
      <n-tag v-else round type="warning">还没登录</n-tag>
      <n-button quaternary size="small" :disabled="busy || statusLoading" @click="refreshStatus">
        重新检查
      </n-button>
      <n-button v-if="loggedIn" quaternary size="small" :disabled="busy" @click="logout">退出登录</n-button>
    </div>
    <p v-if="!capability?.ok" class="error-text">{{ capability?.message }}</p>

    <n-card v-if="!loggedIn" class="login-card">
      <div class="login-head">
        <div>
          <h2>登录抖音</h2>
        </div>
        <n-tag round size="small">只存本机</n-tag>
      </div>

      <div class="login-hero">
        <n-steps vertical :current="1" size="small">
          <n-step title="点“打开登录窗口”" />
          <n-step title="在弹出的窗口里扫码登录" />
          <n-step title="检测到登录后自动读取表情" />
        </n-steps>
        <n-button type="primary" size="large" class="login-window-button" :disabled="loginBusy || !capability?.ok" @click="startLoginWindow">
          <AppIcon name="key" />{{ loginBusy ? '正在打开登录窗口…' : '打开抖音登录窗口' }}
        </n-button>
      </div>
      <p v-if="loginWindowState === 'verifying'" class="login-wait" role="status">
        已经拿到登录，正在核对，稍等
      </p>
      <p v-else-if="loginWindowState === 'waiting'" class="login-wait" role="status">
        登录窗口已打开，扫码后会自动继续<template v-if="loginWaitSeconds">（已等{{ loginWaitSeconds }}秒）</template>
      </p>
      <n-button
        v-if="loginWindowState === 'waiting'"
        quaternary
        size="small"
        class="login-reopen"
        :disabled="loginBusy"
        @click="reopenLoginWindow"
      >
        窗口没弹出来或卡住了？重新打开
      </n-button>
      <p v-if="loginError" class="error-text">{{ loginError }}</p>

      <n-collapse class="login-advanced">
        <n-collapse-item title="窗口打不开？用Cookie登录">
          <div class="advanced-body">
            <ol class="login-steps">
              <li>在浏览器打开抖音并登录。</li>
              <li>按F12，在Network里点一个抖音请求，复制请求头里的Cookie</li>
              <li>把整段Cookie贴到下面。</li>
            </ol>
            <div class="advanced-actions">
              <n-button quaternary size="small" @click="openLogin">在浏览器打开抖音<AppIcon name="arrow-right" /></n-button>
            </div>
            <form @submit.prevent="submitLogin">
              <label class="cookie-field">
                <span>Cookie</span>
                <n-input id="douyin-cookie" v-model:value="cookieInput" type="textarea" :rows="4" :input-props="{ spellcheck: 'false' }" placeholder="sessionid=...; passport_csrf_token=...; 整段粘进来" />
              </label>
              <div class="login-actions">
                <n-button attr-type="submit" :disabled="busy || !cookieInput.trim() || !capability?.ok">
                  {{ busy ? '正在登录…' : '用Cookie登录' }}
                </n-button>
              </div>
            </form>
          </div>
        </n-collapse-item>
      </n-collapse>

      <aside class="login-aside">
        <h3>登录后</h3>
        <div class="aside-row">
          <span>可下载</span>
          <b>账号里收藏的自定义表情</b>
        </div>
        <div class="aside-row">
          <span>读取范围</span>
          <b>最多读取最近79张</b>
        </div>
        <div class="aside-row">
          <span>保存位置</span>
          <b>下载目录下的“冰翼抖音表情”文件夹</b>
        </div>
      </aside>
    </n-card>

    <template v-else>
      <n-card class="list-card">
        <div class="section-head">
          <div>
            <h2>我的表情</h2>
            <p class="hint">{{ listNote || '先把账号里的表情读出来。' }}</p>
          </div>
          <div class="head-actions">
            <n-tag v-if="emojis.length" round>{{ emojis.length }}张</n-tag>
            <n-button size="small" :disabled="busy" @click="loadList">
              {{ busy ? '正在读取…' : emojis.length ? '刷新列表' : '读取表情' }}
            </n-button>
          </div>
        </div>

        <div v-if="emojis.length" class="download-row">
          <div class="selection-bar">
            <span class="selection-count">已选<strong>{{ selected.length }}</strong>张</span>
            <n-button quaternary size="small" :disabled="!emojis.length" @click="selectAll">全选</n-button>
            <n-button quaternary size="small" :disabled="!selected.length" @click="selected = []">清空</n-button>
          </div>
          <label class="folder-field">
            <span>保存到</span>
            <n-input id="douyin-folder" v-model:value="folder" :input-props="{ spellcheck: 'false' }" />
          </label>
          <n-checkbox v-model:checked="includeInStory" class="story-sync">同时加入表情包素材库</n-checkbox>
          <n-button
            type="primary"
            class="download-button"
            :disabled="busy || !selected.length"
            @click="downloadSelected"
          >
            {{ downloading ? '正在下载…' : `下载${selected.length}张` }}
          </n-button>
        </div>

        <p v-if="listError" class="error-text">{{ listError }}</p>
        <n-alert v-if="downloadMessage" :type="failedCount ? 'warning' : 'success'" class="result-alert" :show-icon="true">
          {{ downloadMessage }}
        </n-alert>
        <div class="download-actions">
          <n-button v-if="lastFolder" size="small" class="open-folder" @click="openFolder">打开文件夹</n-button>
          <n-button v-if="lastFolder || folder" quaternary size="small" :disabled="importing" @click="importToStory">
            {{ importing ? '正在加入…' : '把已下载的加入表情包讲故事' }}
          </n-button>
          <n-button quaternary size="small" @click="router.push('/export')">去表情包讲故事<AppIcon name="arrow-right" /></n-button>
        </div>

        <n-spin v-if="listLoading" class="empty-frame" description="正在从抖音读表情…" />

        <n-empty v-else-if="!emojis.length && !listError" class="empty-frame" description="还没读取表情。点“读取表情”" />

        <div v-else class="emoji-grid">
          <div
            v-for="item in emojis"
            :key="item.id"
            class="emoji-card"
            :class="{ picked: selected.includes(item.id), broken: failedIds.includes(item.id) }"
            @click="toggle(item.id)"
          >
            <n-checkbox
              class="emoji-check"
              :checked="selected.includes(item.id)"
              @update:checked="toggle(item.id)"
              @click.stop
            />
            <img :src="item.proxyUrl" alt="抖音表情" loading="lazy" @error="markFailed(item.id)" />
          </div>
        </div>
      </n-card>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref }from 'vue'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import { useUiStore }from '../stores/ui.js'
import AppIcon from '../components/AppIcon.vue'
import {
  downloadDouyinEmojis,
  cancelDouyinLoginWindow,
  getDouyinLoginWindowStatus,
  getDouyinStatus,
  importDouyinEmojisToStory,
  listDouyinEmojis,
  loginDouyin,
  logoutDouyin,
  openDouyinFolder,
  openDouyinLogin,
  startDouyinLoginWindow,
}from '../api/douyin.js'
import { NAlert, NButton, NCard, NCheckbox, NCollapse, NCollapseItem, NEmpty, NInput, NSpin, NStep, NSteps, NTag }from 'naive-ui'

const router = useRouter()
const ui = useUiStore()

const statusLoading = ref(true)
const capability = ref(null)
const loggedIn = ref(false)
const nickname = ref('')
const busy = ref(false)
const downloading = ref(false)
const cookieInput = ref('')
const loginError = ref('')
const loginBusy = ref(false)
const loginWindowState = ref('')
const loginJob = ref('')
const loginWaitSeconds = ref(0)
let loginPoll = 0
const listError = ref('')
const listLoading = ref(false)
const listNote = ref('')
const emojis = ref([])
const failedIds = ref([])
const selected = ref([])
const folder = ref('')
const lastFolder = ref('')
const includeInStory = ref(true)
const importing = ref(false)
const downloadMessage = ref('')
const downloadFailed = ref(0)
const failedCount = computed(() => downloadFailed.value)

async function refreshStatus() {
  statusLoading.value = true
  try {
    const data = await getDouyinStatus()
    capability.value = data.capability
    loggedIn.value = data.loggedIn
    nickname.value = data.nickname || ''
    if (!folder.value) folder.value = data.defaultFolder || ''
    if (loggedIn.value && !emojis.value.length) await loadList()
  }catch (error) {
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
  }finally {
    statusLoading.value = false
  }
}

async function openLogin() {
  try {
    await openDouyinLogin()
    ui.showToast('已在浏览器打开抖音，登录后回来用Cookie登录')
  }catch (error) {
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
  }
}

function stopLoginPoll() {
  if (loginPoll) {
    clearInterval(loginPoll)
    loginPoll = 0
  }
}

async function pollLoginOnce() {
  if (!loginJob.value) return
  try {
    const data = await getDouyinLoginWindowStatus(loginJob.value)
    if (data.state === 'ok') {
      stopLoginPoll()
      loggedIn.value = true
      nickname.value = data.nickname || '抖音账号'
      loginWindowState.value = ''
      loginBusy.value = false
      loginWaitSeconds.value = 0
      ui.showToast('抖音登录成功')
      await loadList()
    }else if (data.state === 'verifying') {
      loginWindowState.value = 'verifying'
    }else if (data.state === 'error' || data.state === 'closed') {
      stopLoginPoll()
      loginWindowState.value = data.state
      loginWaitSeconds.value = 0
      loginError.value = data.message || '登录窗口没登录成功'
      loginBusy.value = false
    }else {
      loginWindowState.value = 'waiting'
      loginWaitSeconds.value = data.waited || 0
    }
  }catch (error) {
    stopLoginPoll()
    loginWindowState.value = 'error'
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
    loginBusy.value = false
  }
}

async function startLoginWindow() {
  if (loginBusy.value) return
  loginBusy.value = true
  loginError.value = ''
  loginWindowState.value = ''
  try {
    const data = await startDouyinLoginWindow()
    loginJob.value = data.job
    loginWindowState.value = 'waiting'
    await pollLoginOnce()
    if (loginWindowState.value === 'waiting' && !loginPoll) {
      loginPoll = window.setInterval(pollLoginOnce, 1000)
    }
  }catch (error) {
    loginWindowState.value = 'error'
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
  }finally {
    loginBusy.value = false
  }
}

async function reopenLoginWindow() {
  // 窗口卡住或没弹出来：先把旧任务掐掉，再重开一扇，不要复用死掉的那扇。
  if (loginBusy.value) return
  loginBusy.value = true
  stopLoginPoll()
  loginError.value = ''
  try {
    if (loginJob.value) await cancelDouyinLoginWindow(loginJob.value).catch(() => null)
    loginJob.value = ''
    loginWaitSeconds.value = 0
    loginWindowState.value = 'waiting'
    const data = await startDouyinLoginWindow()
    loginJob.value = data.job
    await pollLoginOnce()
    if (!loginPoll) loginPoll = window.setInterval(pollLoginOnce, 1000)
  }catch (error) {
    loginWindowState.value = 'error'
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
  }finally {
    loginBusy.value = false
  }
}

async function submitLogin() {
  if (busy.value) return
  stopLoginPoll()
  busy.value = true
  loginError.value = ''
  try {
    const data = await loginDouyin(cookieInput.value.trim())
    loggedIn.value = true
    nickname.value = data.nickname || '抖音账号'
    cookieInput.value = ''
    loginWindowState.value = ''
    ui.showToast('抖音登录成功')
    await loadList()
  }catch (error) {
    loginError.value = /[\u4e00-\u9fff]/.test(error.message || '') ? error.message : '本地服务未连接，重启软件试试'
  }finally {
    busy.value = false
  }
}

async function loadList() {
  if (listLoading.value) return
  listLoading.value = true
  busy.value = true
  listError.value = ''
  downloadMessage.value = ''
  try {
    const data = await listDouyinEmojis()
    emojis.value = data.items || []
    failedIds.value = []
    listNote.value = data.note || ''
    selected.value = emojis.value.map((item) => item.id)
  }catch (error) {
    listError.value = humanError(error)
    emojis.value = []
    selected.value = []
  }finally {
    listLoading.value = false
    busy.value = false
  }
}

function toggle(id) {
  const at = selected.value.indexOf(id)
  if (at >= 0) selected.value.splice(at, 1)
  else selected.value.push(id)
}

function markFailed(id) {
  if (!failedIds.value.includes(id)) failedIds.value.push(id)
}

function selectAll() {
  selected.value = emojis.value.map((item) => item.id)
}

async function downloadSelected() {
  if (downloading.value || !selected.value.length) return
  downloading.value = true
  busy.value = true
  downloadMessage.value = ''
  downloadFailed.value = 0
  try {
    const data = await downloadDouyinEmojis(selected.value, folder.value.trim(), includeInStory.value)
    lastFolder.value = data.folder
    folder.value = data.folder
    downloadFailed.value = (data.failed || []).length
    const library = data.library || null
    const syncText = library?.error
      ? `，但没加入表情包讲故事：${library.error}`
      : library?.imported
        ? `，已加入表情包讲故事${library.imported}张`
        : ''
    downloadMessage.value = downloadFailed.value
      ? `下好${data.count}张${syncText}，${downloadFailed.value}张失败。再点一次补下。`
      : `已下载${data.count}张到本地${syncText}。`
    ui.showToast(downloadFailed.value ? `已下载${data.count}张，${downloadFailed.value}张失败` : `已下载${data.count}张表情`)
  }catch (error) {
    downloadMessage.value = humanError(error)
  }finally {
    downloading.value = false
    busy.value = false
  }
}

async function openFolder() {
  try {
    await openDouyinFolder(lastFolder.value || folder.value)
  }catch (error) {
    downloadMessage.value = humanError(error)
  }
}

async function importToStory() {
  if (importing.value) return
  importing.value = true
  downloadMessage.value = ''
  try {
    const data = await importDouyinEmojisToStory(lastFolder.value || folder.value)
    downloadMessage.value = data.imported
      ? `已加入${data.imported}张，回导出页能选`
      : '这些表情已经在素材库里'
  }catch (error) {
    downloadMessage.value = humanError(error)
  }finally {
    importing.value = false
  }
}

async function logout() {
  if (busy.value) return
  stopLoginPoll()
  loginWindowState.value = ''
  loginJob.value = ''
  busy.value = true
  try {
    const data = await logoutDouyin()
    loggedIn.value = data.loggedIn
    nickname.value = ''
    emojis.value = []
    selected.value = []
    lastFolder.value = ''
    downloadMessage.value = ''
    listError.value = ''
    listNote.value = ''
  }catch (error) {
    listError.value = humanError(error)
  }finally {
    busy.value = false
  }
}

onMounted(refreshStatus)
onBeforeUnmount(stopLoginPoll)
</script>

<style scoped>
.douyin-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
  max-width: var(--page-max);
  margin: 0 auto;
}

.page-head .back-btn {
  margin-left: auto;
  color: var(--muted);
}

.status-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.login-card p {
  margin: 0;
}

.login-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
}

.login-head h2 {
  margin: 0;
  font-size: var(--fs-title);
}

.login-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 28px;
  margin: 18px 0;
  padding: 20px;
  /* 平色就够分层，不铺渐变 */
  background: var(--accent-softer);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
}

.login-window-button {
  white-space: nowrap;
}

.login-wait {
  margin: 0 0 12px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--accent-softer);
  color: var(--muted);
  font-size: var(--fs-body-sm);
  line-height: 1.6;
}

.login-reopen {
  margin: -6px 0 12px;
  color: var(--muted);
}

.login-advanced {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--hairline);
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.advanced-body {
  padding: 16px;
  background: var(--bg-soft);
  border-radius: var(--radius-md);
}

.advanced-actions {
  margin: 8px 0 14px;
}

.login-aside {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 18px;
  padding: 16px;
  background: var(--bg-soft);
  border-radius: var(--radius-md);
}

.login-aside h3 {
  margin: 0 0 4px;
  font-size: var(--fs-body);
}

.login-aside .aside-row {
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr);
  gap: 12px;
  align-items: baseline;
}

.aside-row span {
  color: var(--muted);
  font-size: var(--fs-caption);
}

.aside-row b {
  color: var(--text);
  font-size: var(--fs-body-sm);
  font-weight: 500;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.section-head h2 {
  margin: 0;
  font-size: var(--fs-title);
}

.section-head .hint {
  margin-top: 4px;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.login-steps {
  margin: 16px 0;
  padding-left: 20px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
  line-height: 1.8;
}

.cookie-field,
.folder-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.login-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
}

.emoji-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-top: 16px;
}

.emoji-card {
  position: relative;
  display: block;
  min-width: 0;
  aspect-ratio: 1;
  padding: 8px;
  background: var(--mat-light);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  cursor: pointer;
  overflow: hidden;
}

.emoji-card.picked {
  border-color: var(--accent);
}

.emoji-card img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  border-radius: 4px;
}

.emoji-check {
  position: absolute;
  top: 7px;
  left: 7px;
  z-index: 1;
}

.emoji-card.broken img {
  visibility: hidden;
}

.emoji-card.broken::after {
  content: '加载失败';
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--muted);
  font-size: var(--fs-caption);
}

.empty-frame {
  display: grid;
  place-items: center;
  min-height: 240px;
  margin-top: 16px;
  padding: 24px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
  text-align: center;
  background: var(--bg-soft);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
}

.download-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding: 10px;
  background: var(--bg-soft);
  border-radius: var(--radius-md);
}

.selection-bar {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-right: auto;
  white-space: nowrap;
}

.selection-count {
  margin-right: 6px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.selection-count strong {
  color: var(--text);
  font-variant-numeric: tabular-nums;
}

.folder-field {
  flex: 1;
  min-width: 220px;
}

.download-row .folder-field {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 8px;
}

.result-alert {
  margin-top: 10px;
}

.story-sync {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  white-space: nowrap;
}

.download-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.open-folder {
  align-self: flex-start;
}

@media (max-width: 1100px) {
  .emoji-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .login-aside {
    display: none;
  }

  .login-hero {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }

  .login-window-button {
    justify-self: start;
  }
}

@media (max-width: 720px) {
  .emoji-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .section-head {
    align-items: stretch;
  }

  .head-actions,
  .login-actions {
    width: 100%;
  }

  .head-actions :deep(.n-button),
  .login-actions :deep(.n-button) {
    flex: 1;
  }

  .download-row {
    align-items: stretch;
  }

  .folder-field {
    min-width: 100%;
  }

  .download-row .folder-field {
    grid-template-columns: 1fr;
    align-items: start;
  }

  .download-button {
    width: 100%;
  }
}
</style>
