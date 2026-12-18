<!-- 意见反馈（12-05）：顶栏铃铛左边一颗按钮，随时能写。
     提交后先落本地 工作数据/反馈/，服务器配了地址才顺手发一份，断网不算失败。
     成功页给路径、复制、打开文件夹，别让人写完不知道存哪去了。 -->
<template>
  <n-modal
    :show="show"
    preset="card"
    class="feedback-card"
    :bordered="false"
    :mask-closable="!sending"
    style="width: 540px; max-width: calc(100vw - 40px)"
    aria-label="意见反馈"
    @update:show="onShowChange"
  >
    <template #header>
      <div class="fb-head">
        <div class="fb-head-main">
          <h2>意见反馈</h2>
          <n-button
            v-if="summary.count > 0 || view === 'history'"
            quaternary
            size="tiny"
            class="fb-history-toggle"
            @click="view = view === 'history' ? 'form' : 'history'"
          >
            {{ view === 'history' ? '写一条' : `最近记录（${summary.count}）` }}
          </n-button>
        </div>
        <span v-if="view === 'history'">只列最近5条，全部存在本地文件夹</span>
        <span v-else-if="!done">哪儿不对、想加什么，写在这儿</span>
        <span v-else>谢谢你，这一条存好了</span>
      </div>
    </template>

    <div v-if="view === 'history'" class="fb-history">
      <div v-if="summary.pending > 0" class="fb-pending-bar">
        <span>有{{ summary.pending }}条还没发到服务器</span>
        <n-button size="tiny" :loading="retrying" @click="retryPending">立即补发</n-button>
      </div>
      <ul v-if="summary.recent.length" class="fb-history-list">
        <li v-for="item in summary.recent" :key="item.id" class="fb-history-item">
          <div class="fb-history-meta">
            <n-tag size="tiny" :type="item.kind === 'bug' ? 'error' : 'info'" round>
              {{ item.kind === 'bug' ? '问题' : '建议' }}
            </n-tag>
            <time>{{ formatTime(item.createdAt) }}</time>
          </div>
          <p class="fb-history-text">{{ item.text }}</p>
        </li>
      </ul>
      <n-empty v-else size="small" description="还没有写过反馈" />
    </div>

    <div v-else-if="!done" class="fb-body">
      <n-radio-group v-model:value="kind" size="small" class="fb-kinds">
        <n-radio-button value="bug">出了问题</n-radio-button>
        <n-radio-button value="idea">提个建议</n-radio-button>
      </n-radio-group>

      <n-input
        v-model:value="text"
        type="textarea"
        class="fb-text"
        :rows="6"
        :maxlength="2000"
        show-count
        :disabled="sending"
        :placeholder="kind === 'bug' ? '怎么出现的、希望改成什么样' : '说说想加的功能或改进想法'"
        @keydown.ctrl.enter.prevent="submit"
      />

      <n-input
        v-model:value="contact"
        class="fb-contact"
        :maxlength="80"
        :disabled="sending"
        placeholder="QQ或邮箱，留了我才能回你"
      />

      <label class="fb-env">
        <n-checkbox v-model:checked="withEnv" :disabled="sending">带上版本和系统信息</n-checkbox>
        <small>{{ envLine }}</small>
      </label>

      <p v-if="error" class="fb-error">{{ error }}</p>
    </div>

    <div v-else class="fb-done">
      <p class="fb-done-title">已经存到本地，断网也不丢</p>
      <p class="fb-path">{{ result.path }}</p>
      <p v-if="result.uploaded" class="fb-upload">服务器那份也发过去了</p>
      <div v-else-if="result.uploadConfigured" class="fb-upload-row">
        <p class="fb-upload warn">服务器没发出去，本地这份还在，下次提交时自动补发</p>
        <n-button size="tiny" :loading="retrying" @click="retryAfterDone">立即重试</n-button>
      </div>
    </div>

    <template #footer>
      <div class="fb-foot">
        <template v-if="view === 'history'">
          <n-button quaternary @click="openFolder">打开文件夹</n-button>
          <n-button type="primary" @click="view = 'form'">写一条</n-button>
        </template>
        <template v-else-if="!done">
          <span v-if="text.trim().length < 4" class="fb-min-hint">至少4个字 · Ctrl+Enter提交</span>
          <n-button quaternary :disabled="sending" @click="close">取消</n-button>
          <n-button type="primary" :loading="sending" :disabled="!canSend" @click="submit">提交</n-button>
        </template>
        <template v-else>
          <n-button quaternary @click="copyText">复制内容</n-button>
          <n-button quaternary @click="openFolder">打开文件夹</n-button>
          <n-button type="primary" @click="writeAnother">再写一条</n-button>
        </template>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { computed, onMounted, ref, watch }from 'vue'
import { useRoute }from 'vue-router'
import { NButton, NCheckbox, NEmpty, NInput, NModal, NRadioButton, NRadioGroup, NTag }from 'naive-ui'
import { getBrand }from '../api/brand.js'
import { getFeedbackSummary, openFeedbackFolder, retryFeedback, sendFeedback }from '../api/feedback.js'
import { humanError }from '../utils/humanError.js'
import { useUiStore }from '../stores/ui.js'

const CONTACT_KEY = 'bgcw.feedback.contact'

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show'])

const ui = useUiStore()
const route = useRoute()

const view = ref('form')
const kind = ref('bug')
const text = ref('')
const contact = ref('')
const withEnv = ref(true)
const sending = ref(false)
const retrying = ref(false)
const error = ref('')
const done = ref(false)
const result = ref({ path: '', uploaded: false, uploadConfigured: false, text: '' })
const version = ref('')
const summary = ref({ count: 0, pending: 0, recent: [] })

const canSend = computed(() => text.value.trim().length >= 4 && !sending.value)

const PAGE_LABELS = {
  '/export': '导出草稿',
  '/sprite-compose': '立绘合成',
  '/assets': '素材库',
  '/more': '更多功能',
  '/douyin-emoji': '表情下载',
  '/voice-synth': '语音合成',
  '/subtitle-recognize': '字幕识别',
  '/subtitle-align': '字幕识别',
  '/settings': '设置',
}
const pageLabel = computed(() => PAGE_LABELS[route?.path] || '首页')

const systemLine = computed(() => {
  const ua = typeof navigator === 'undefined' ? '' : navigator.userAgent || ''
  if (!ua) return '未知系统'
  if (/Windows NT 10/.test(ua)) return 'Windows 10/11'
  if (/Windows NT 6\.1/.test(ua)) return 'Windows 7'
  if (/Mac OS X/.test(ua)) return 'macOS'
  if (/Linux/.test(ua)) return 'Linux'
  return '未知系统'
})

const screenLine = computed(() => {
  if (typeof window === 'undefined' || !window.screen) return ''
  return `${window.screen.width}×${window.screen.height}`
})

const envLine = computed(() => {
  const parts = []
  if (version.value) parts.push(`v${version.value}`)
  parts.push(systemLine.value)
  parts.push(pageLabel.value)
  if (screenLine.value) parts.push(screenLine.value)
  return `只带这些：${parts.join(' · ')}`
})

function envPayload() {
  if (!withEnv.value) return {}
  return {
    version: version.value,
    system: systemLine.value,
    page: route?.path || '',
    screen: screenLine.value,
  }
}

function loadSavedContact() {
  try {
    return localStorage.getItem(CONTACT_KEY) || ''
  }catch {
    return ''
  }
}

function saveContact(value) {
  try {
    if (value) localStorage.setItem(CONTACT_KEY, value)
    else localStorage.removeItem(CONTACT_KEY)
  }catch {
    // 隐私模式写不进也不影响提交
  }
}

function formatTime(iso) {
  if (!iso) return ''
  return String(iso).replace('T', ' ').slice(0, 16)
}

function reset() {
  view.value = 'form'
  kind.value = 'bug'
  text.value = ''
  contact.value = loadSavedContact()
  withEnv.value = true
  error.value = ''
  done.value = false
  sending.value = false
}

function close() {
  if (sending.value) return
  emit('update:show', false)
}

function onShowChange(next) {
  if (!next) close()
  else emit('update:show', true)
}

async function submit() {
  if (!canSend.value) return
  sending.value = true
  error.value = ''
  const trimmedContact = contact.value.trim()
  try {
    result.value = await sendFeedback({
      kind: kind.value,
      text: text.value.trim(),
      contact: trimmedContact,
      env: envPayload(),
    })
    saveContact(trimmedContact)
    done.value = true
    void refreshSummary()
  }catch (e) {
    error.value = humanError(e)
  }finally {
    sending.value = false
  }
}

async function refreshSummary() {
  try {
    const data = await getFeedbackSummary()
    summary.value = {
      count: Number(data?.count) || 0,
      pending: Number(data?.pending) || 0,
      recent: Array.isArray(data?.recent) ? data.recent : [],
    }
  }catch {
    // 读不到摘要不挡着写反馈
  }
}

async function retryPending() {
  if (retrying.value) return
  retrying.value = true
  try {
    const res = await retryFeedback()
    const sent = Number(res?.sent) || 0
    await refreshSummary()
    ui.showToast(sent ? `补发了${sent}条` : '还是没连上，先留在本地')
  }catch (e) {
    ui.showToast(humanError(e))
  }finally {
    retrying.value = false
  }
}

async function retryAfterDone() {
  if (retrying.value) return
  retrying.value = true
  try {
    const res = await retryFeedback()
    await refreshSummary()
    if ((Number(res?.pending) || 0) === 0 || (Number(res?.sent) || 0) > 0) {
      result.value = { ...result.value, uploaded: true }
      ui.showToast('补发成功')
    }else {
      ui.showToast('还是没连上，先留在本地')
    }
  }catch (e) {
    ui.showToast(humanError(e))
  }finally {
    retrying.value = false
  }
}

async function copyText() {
  const body = result.value.text || text.value
  try {
    await navigator.clipboard.writeText(body)
    ui.showToast('复制好了')
  }catch {
    ui.showToast('复制不了，去文件夹里打开吧')
  }
}

async function openFolder() {
  try {
    await openFeedbackFolder()
  }catch (e) {
    ui.showToast(humanError(e))
  }
}

function writeAnother() {
  reset()
}

// 每次打开都清回表单：上次那条已经存好了，再点开是要写新的。
watch(() => props.show, async (open) => {
  if (!open) return
  reset()
  void refreshSummary()
  try {
    const brand = await getBrand()
    version.value = brand?.version || ''
  }catch {
    version.value = ''
  }
})

onMounted(async () => {
  if (!props.show) return
  reset()
  void refreshSummary()
  try {
    const brand = await getBrand()
    version.value = brand?.version || ''
  }catch {
    version.value = ''
  }
})
</script>

<style scoped>
.feedback-card {
  width: 540px;
  max-width: calc(100vw - 40px);
}
.fb-head-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.fb-head h2 {
  margin: 0;
  font-size: var(--fs-title);
  font-weight: 600;
  color: var(--text);
}
.fb-history-toggle {
  color: var(--accent);
}
.fb-head span {
  display: block;
  margin-top: 4px;
  color: var(--faint);
  font-size: var(--fs-caption);
}
.fb-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.fb-kinds {
  align-self: flex-start;
}
.fb-text :deep(textarea) {
  font-size: var(--fs-body-sm);
  line-height: 1.7;
}
.fb-contact :deep(input) {
  font-size: var(--fs-body-sm);
}
.fb-env {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.fb-env small {
  color: var(--faint);
  font-size: var(--fs-caption);
  line-height: 1.4;
}
.fb-error {
  margin: 0;
  color: var(--danger);
  font-size: var(--fs-caption);
}
.fb-done {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 4px 0 2px;
}
.fb-done-title {
  margin: 0;
  color: var(--text);
  font-size: var(--fs-body);
  font-weight: 600;
}
.fb-path {
  margin: 0;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--accent-softer);
  color: var(--muted);
  font-size: var(--fs-caption);
  line-height: 1.5;
  overflow-wrap: anywhere;
  user-select: text;
}
.fb-upload {
  margin: 0;
  color: var(--faint);
  font-size: var(--fs-caption);
}
.fb-upload.warn {
  color: var(--gold);
}
.fb-upload-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.fb-history {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fb-pending-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--gold-soft);
  color: var(--gold);
  font-size: var(--fs-caption);
}
.fb-history-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 280px;
  overflow-y: auto;
}
.fb-history-item {
  padding: 10px 12px;
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  background: var(--bg-soft);
}
.fb-history-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.fb-history-meta time {
  color: var(--faint);
  font-size: var(--fs-caption);
  font-variant-numeric: tabular-nums;
}
.fb-history-text {
  margin: 0;
  color: var(--text);
  font-size: var(--fs-body-sm);
  line-height: 1.5;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.fb-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.fb-min-hint {
  margin-right: auto;
  color: var(--faint);
  font-size: var(--fs-caption);
}
</style>
