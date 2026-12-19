<template>
  <div class="update-gate" role="dialog" aria-modal="true" aria-labelledby="update-title">
    <n-card class="panel" :bordered="false" content-style="padding: 26px">
      <p class="eyebrow">{{ info.mandatory ? '必须更新' : '发现新版本' }}</p>
      <h2 id="update-title">冰翼Gal创作工坊{{ info.remoteVersion }}</h2>
      <p class="muted version-line">本机版本{{ info.localVersion }} · 新版本{{ info.remoteVersion }}</p>
      <n-alert v-if="info.mandatory" type="info" class="notice" :show-icon="false">不更新不能用</n-alert>

      <p v-if="info.notes" class="notes">更新说明：{{ info.notes }}</p>

      <div class="progress-block" v-if="downloadStarted">
        <div class="progress-meta">
          <span>{{ phaseText }}</span>
          <span v-if="progress.total">{{ formatBytes(progress.downloaded) }} / {{ formatBytes(progress.total) }}</span>
          <span v-else>{{ formatBytes(progress.downloaded) }}</span>
        </div>
        <n-progress type="line" :percentage="progress.percent" :show-indicator="false" />
      </div>

      <n-alert v-if="error" type="error" class="error" :show-icon="false">{{ error }}</n-alert>
      <n-alert v-if="phase === 'installed'" type="success" class="notice" :show-icon="false">安装包已打开，装完重开软件就行</n-alert>

      <div class="actions">
        <n-button v-if="phase === 'idle' || phase === 'error'" type="primary" @click="startDownload">
          {{ phase === 'error' ? '重新下载' : '下载更新' }}
        </n-button>
        <n-button v-if="phase === 'downloading' || phase === 'verifying'" type="primary" disabled>
          {{ phase === 'verifying' ? '校验中…' : '下载中…' }}
        </n-button>
        <n-button v-if="phase === 'ready' || phase === 'installing'" type="primary" disabled>
          打开安装程序
        </n-button>
        <n-button v-if="phase === 'error'" @click="quitApp">
          退出程序
        </n-button>
        <n-button v-if="!info.mandatory && (phase === 'idle' || phase === 'error')" @click="$emit('dismiss')">
          暂不更新
        </n-button>
      </div>

      <p v-if="info.mandatory && phase !== 'installed'" class="muted foot-note">
        关闭窗口会退出程序
      </p>
    </n-card>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref }from 'vue'
import { NAlert, NButton, NCard, NProgress }from 'naive-ui'
import { humanError }from '../utils/humanError.js'
import { startUpdateDownload, getUpdateDownloadStatus, installUpdate }from '../api/update.js'

const props = defineProps({
  info: { type: Object, required: true },
})
defineEmits(['dismiss'])

const phase = ref('idle')
const error = ref('')
const downloadStarted = ref(false)
const progress = reactive({ downloaded: 0, total: null, percent: 0 })
let pollTimer = null
let installStarted = false

const phaseText = computed(() => ({
  downloading: '正在下载安装包…',
  verifying: '下载完成，正在校验…',
  ready: '校验通过，准备打开安装程序…',
  installing: '正在打开安装程序…',
  installed: '安装包已打开',
  error: '下载失败',
}[phase.value] || '准备下载'))

function formatBytes(bytes) {
  const value = Number(bytes) || 0
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)}MB`
  if (value >= 1024) return `${(value / 1024).toFixed(0)}KB`
  return `${value}B`
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function applyStatus(status) {
  if (!status) return
  progress.downloaded = status.downloaded || 0
  progress.total = status.total || null
  progress.percent = Math.max(0, Math.min(100, Number(status.percent) || 0))
  phase.value = status.state || 'idle'
  if (status.error) error.value = status.error
  if (status.state === 'ready' && !installStarted) {
    installStarted = true
    installNow()
  }
  if (['ready', 'installing', 'installed', 'error'].includes(status.state)) stopPolling()
}

async function installNow() {
  phase.value = 'installing'
  try {
    const result = await installUpdate()
    if (result?.installed) {
      phase.value = 'installed'
    }else {
      error.value = result?.error || '安装程序没起来。再点一次'
      phase.value = 'error'
    }
  }catch (err) {
    error.value = `安装程序启动失败：${humanError(err)}`
    phase.value = 'error'
  }
}

function beginPolling() {
  stopPolling()
  pollTimer = setInterval(async () => {
    try {
      applyStatus(await getUpdateDownloadStatus())
    }catch (err) {
      stopPolling()
      error.value = `读取下载进度失败：${humanError(err)}`
      phase.value = 'error'
    }
  }, 500)
}

async function startDownload() {
  if (phase.value === 'downloading' || phase.value === 'verifying' || phase.value === 'installing') return
  downloadStarted.value = true
  installStarted = false
  phase.value = 'downloading'
  error.value = ''
  progress.downloaded = 0
  progress.total = props.info.size || null
  progress.percent = 0
  try {
    const status = await startUpdateDownload()
    applyStatus(status)
    if (status?.state === 'error') {
      error.value = status.error || '下载没有开始'
      phase.value = 'error'
      return
    }
    if (status?.state !== 'ready') beginPolling()
  }catch (err) {
    error.value = `下载请求失败：${humanError(err)}`
    phase.value = 'error'
  }
}

function quitApp() {
  window.close()
}

onMounted(() => {
  if (props.info.mandatory) startDownload()
})

onBeforeUnmount(stopPolling)
</script>

<style scoped>
.update-gate {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(4, 10, 20, 0.86);
  backdrop-filter: blur(8px);
}

.panel {
  width: min(560px, 100%);
  max-height: calc(100vh - 48px);
  overflow: auto;
}

.eyebrow {
  margin: 0 0 8px;
  color: var(--accent);
  font-size: var(--fs-caption);
  letter-spacing: 0.08em;
}

h2 {
  margin: 0 0 8px;
  font-size: var(--fs-page);
}

.version-line {
  margin: 0 0 12px;
  font-size: var(--fs-body-sm);
}

.notice {
  margin: 12px 0;
  font-size: var(--fs-body-sm);
}

.notes {
  margin: 12px 0;
  padding: 12px;
  border-radius: var(--radius-md);
  background: var(--bg);
  color: var(--muted);
  font-size: var(--fs-body-sm);
  white-space: pre-line;
  max-height: 180px;
  overflow: auto;
}

.progress-block {
  margin: 16px 0 12px;
}

.progress-meta {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  color: var(--muted);
  font-size: var(--fs-caption);
  font-variant-numeric: tabular-nums;
}

.progress-block .n-progress {
  margin-top: 8px;
}

.error {
  margin: 12px 0;
  font-size: var(--fs-body-sm);
  overflow-wrap: anywhere;
}

.actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 16px;
}

.foot-note {
  margin: 12px 0 0;
  font-size: var(--fs-caption);
}
</style>
