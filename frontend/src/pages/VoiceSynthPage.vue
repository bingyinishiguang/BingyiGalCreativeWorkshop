<!-- 语音合成（独立工具页，不依赖项目）：
     复用配音页 VoicePage 的逻辑：getVoices / selectVoice / generateTake / takeMediaUrl。
     文字 1–1000 字，换声音先调 selectVoice 再生成；语种、切句、语速、停顿和
     采样步数按次传给后端，只在本次 take 冻结，不改音色预设。生成串行，一次一句；
     候选每条可试听、可采用、可下载。采用走 POST /api/voice-synth/adopt，
     已采用的走 GET /api/voice-synth/list。 -->
<template>
  <div class="voice-synth-pane">
    <audio ref="audioEl" preload="none" style="display: none" @ended="playingId = ''" />

    <div class="toolbar page-head">
      <n-button quaternary size="small" class="back-btn" @click="router.push('/more')"><AppIcon name="chevron-left" />返回更多功能</n-button>
    </div>

    <div class="status-row" aria-live="polite">
      <n-tag v-if="envLoading" round>正在检查语音环境…</n-tag>
      <template v-else>
        <n-tag round :type="component?.connected ? 'success' : 'warning'">
          {{ component?.connected ? `组件：${component.message || '已连接'}` : `组件未连接：${component?.message || ''}` }}
        </n-tag>
        <n-tag round :type="voices.length ? 'success' : 'warning'">
          {{ voices.length ? `音色：${voices.length}个可用` : '还没有音色' }}
        </n-tag>
        <n-tag round :type="deviceStatusClass === 'ok' ? 'success' : deviceStatusClass === 'warn' ? 'warning' : 'default'">{{ deviceStatusText }}</n-tag>
      </template>
      <span class="status-actions">
        <n-button v-if="!envLoading && !component?.connected" size="small" :disabled="componentBusy" @click="pickComponent">
          {{ componentBusy ? '正在选择…' : '选择语音组件' }}
        </n-button>
        <n-button v-if="settings" quaternary size="small" :disabled="deviceActionDisabled" @click="toggleDevice">
          {{ deviceSaving ? '正在切换…' : deviceActionText }}
        </n-button>
        <n-button quaternary size="small" :disabled="envLoading || componentBusy" @click="refreshEnvironment">
          重新检查
        </n-button>
      </span>
    </div>
    <p v-if="deviceMessage" class="hint device-hint">{{ deviceMessage }}</p>

    <n-card class="synth-box">
      <div class="synth-heading">
        <span class="field-label">文字，1到1000字</span>
        <span class="char-count">{{ text.length }}/1000</span>
      </div>
      <!-- R41：用户嫌 4 行太矮，加高到 6 行；CSS 的 min-height 同步抬到 150px。 -->
      <n-input
        id="synth-text"
        v-model:value="text"
        type="textarea"
        :rows="6"
        :maxlength="1000"
        placeholder="输一句要合成的话，比如一句台词或旁白"
      />
      <!-- 只显示常用的本次生成参数；温度、top_k、重复惩罚等固定参数不展开。 -->
      <div class="synth-params">
        <div class="param-grid">
          <div class="control-field">
            <span class="field-label">目标语种</span>
            <n-select id="synth-language" v-model:value="textLanguage" :options="[{ label: '中文', value: 'zh' }, { label: '日语', value: 'ja' }]" />
          </div>
          <div class="control-field">
            <span class="field-label">切句方式</span>
            <n-select id="synth-split" v-model:value="textSplitMethod" :options="[{ label: '每50字合并，默认', value: 'cut2' }, { label: '按标点切', value: 'cut5' }, { label: '每4句合并', value: 'cut1' }, { label: '整段不切', value: 'cut0' }]" />
          </div>
          <div class="control-field range-field">
            <span class="field-label">语速<b>{{ speed.toFixed(2) }}×</b></span>
            <n-slider id="synth-speed" v-model:value="speed" :min="0.5" :max="2" :step="0.05" />
          </div>
          <div class="control-field range-field">
            <span class="field-label">采样步数<b>{{ sampleSteps }}</b></span>
            <n-slider id="synth-steps" v-model:value="sampleSteps" :min="4" :max="32" :step="4" />
            <span class="param-note">越大越稳，也越慢</span>
          </div>
        </div>
        <span class="param-note param-footer">只影响下一次生成</span>
      </div>
      <div class="synth-controls">
        <div class="control-field">
          <span class="field-label">声音</span>
          <n-select
            id="synth-voice"
            :value="selectedVoiceId"
            clearable
            placeholder="未选声音"
            :options="voices.map((v) => ({ label: v.name + (v.work ? ` · ${v.work}` : ''), value: v.id }))"
            @update:value="(id) => onVoiceChange(id || '')"
          />
        </div>
        <div class="control-field">
          <span class="field-label">音频名称</span>
          <n-input
            id="adopt-name"
            v-model:value="adoptName"
            class="adopt-name-input"
            :maxlength="60"
            placeholder="不填就按文字前8个字命名"
          />
        </div>
        <div class="generate-controls">
          <span class="progress-text" role="status">{{ progress }}</span>
          <n-button type="primary" class="generate-btn" :disabled="busy || !canGenerate" @click="generate">
            {{ busy ? '生成中…' : '生成' }}
          </n-button>
        </div>
      </div>
      <p v-if="error" class="error-text">{{ error }}</p>
    </n-card>

    <!-- 候选列表：照搬配音页候选 take 的形态（试听 / 采用 / 下载） -->
    <div v-if="takes.length" class="takes-block">
      <div class="sec">候选（{{ takes.length }}条）</div>
      <div
        v-for="(take, ti) in takes"
        :key="take.takeId"
        class="take-row"
        :class="{ adopted: adoptedTakeIds.includes(take.takeId) }"
      >
        <span class="take-index" aria-hidden="true">{{ ti + 1 }}</span>
        <div class="take-main">
          <span class="take-text">{{ take.text }}</span>
          <span class="muted take-meta">{{ take.voiceName }} · {{ formatDuration(take.duration) }}</span>
        </div>
        <div class="take-actions">
          <n-button quaternary size="small" @click="playTake(take.takeId, `take-${ti}`)">
            {{ playingId === `take-${ti}` ? '播放中…' : '试听' }}
          </n-button>
          <n-button
            v-if="!adoptedTakeIds.includes(take.takeId)"
            size="small"
            :disabled="adoptingId === take.takeId"
            @click="adopt(take)"
          >
            {{ adoptingId === take.takeId ? '采用中…' : '采用' }}
          </n-button>
          <n-tag v-else type="success" size="small" round>已采用</n-tag>
          <n-button quaternary size="small" :disabled="savingId === take.takeId" :loading="savingId === take.takeId" @click="saveTake(take)">下载</n-button>
        </div>
      </div>
    </div>
    <n-empty v-else class="empty-hint" description="还没生成。输文字、选声音，点“生成”" />

    <!-- 已采用的：后端 /api/voice-synth/list，url 就是下载地址 -->
    <div v-if="adopted.length" class="adopted-block">
      <div class="adopted-heading">
        <div class="sec">已采用（{{ adopted.length }}条）</div>
        <div class="adopted-head-actions">
          <n-button v-if="lastSaveDir" quaternary size="small" @click="openSavedDir">打开所在文件夹</n-button>
          <n-button quaternary size="small" @click="router.push('/subtitle-recognize')">去字幕识别</n-button>
        </div>
      </div>
      <div v-for="(item, ai) in adopted" :key="item.path" class="take-row">
        <span class="take-index" aria-hidden="true">{{ ai + 1 }}</span>
        <div class="take-main">
          <span class="take-text">{{ item.name }}</span>
          <span class="muted take-meta">{{ formatDuration(item.duration) }}{{ item.size ? ` · ${formatSize(item.size)}` : '' }}{{ item.created ? ` · ${formatStamp(item.created)}` : '' }}</span>
        </div>
        <div class="take-actions">
          <n-button quaternary size="small" @click="playUrl(item.url, item.path)">
            {{ playingId === item.path ? '播放中…' : '试听' }}
          </n-button>
          <n-button size="small" :disabled="savingId === item.name" :loading="savingId === item.name" @click="saveAdopted(item)">下载</n-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref }from 'vue'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import {
  adoptVoiceTake,
  getComponentStatus,
  getDevices,
  getHardware,
  getTtsSettings,
  getVoices,
  generateTake,
  listAdoptedVoices,
  pickTtsComponent,
  saveTtsSettings,
  saveVoiceFile,
  selectVoice,
  takeMediaUrl,
}from '../api/voice.js'
import { openFolder }from '../api/export.js'
import { useUiStore }from '../stores/ui.js'
import { formatDuration, formatStamp }from '../utils/voice.js'
import { NButton, NCard, NEmpty, NInput, NSelect, NSlider, NTag }from 'naive-ui'

const router = useRouter()
const ui = useUiStore()

const text = ref('')
const adoptName = ref('')
const textLanguage = ref('zh')
const textSplitMethod = ref('cut2')
const speed = ref(1)
const sampleSteps = ref(32)
const fixedFragmentInterval = 0.1
const voices = ref([]) // 只留ready的（和配音页一样）
const component = ref(null)
const settings = ref(null)
const device = ref(null) // 组件内Torch的真实CUDA能力
const hardware = ref(null) // nvidia-smi的硬件能力，和Torch状态分开
const deviceLoading = ref(false)
const deviceSaving = ref(false)
const componentBusy = ref(false)
const envLoading = ref(true)
const selectedVoiceId = ref('')
const currentVoiceId = ref('')

const takes = ref([]) // 候选：{takeId, audioId, duration, voiceId, voiceName, text, generatedAt}
const adoptedTakeIds = ref([]) // 只有成功调用adopt的候选才进入这里
const adopted = ref([]) // 已采用的：{name, path, duration, size, url, created}
const busy = ref(false)
const adoptingId = ref('')
const savingId = ref('')
const lastSaveDir = ref('')
const progress = ref('')
const error = ref('')

const audioEl = ref(null)
const playingId = ref('')
let parametersInitialized = false

const canGenerate = computed(() => {
  const len = text.value.trim().length
  return len >= 1 && len <= 1000 && !!selectedVoiceId.value
})

const deviceStatusText = computed(() => {
  if (!settings.value) return '设备：未知'
  const configured = settings.value.device === 'cuda' ? 'CUDA' : 'CPU'
  if (deviceLoading.value) return `设备：${configured} · 正在检测CUDA`
  if (device.value?.gpu) return `设备：${configured} · CUDA可用`
  if (device.value) return `设备：${configured} · CUDA不可用`
  return `设备：${configured} · 未检测`
})

const deviceStatusClass = computed(() => {
  if (settings.value?.device === 'cuda' && device.value?.gpu) return 'ok'
  if (settings.value?.device === 'cuda' && device.value && !device.value.gpu) return 'warn'
  return ''
})

const deviceMessage = computed(() => {
  // 检测中那一句状态胶囊里已经有（“正在检测CUDA”），这里不再重复一行。
  if (deviceLoading.value) return ''
  if (device.value && !device.value.gpu) return device.value.message || '组件不支持CUDA'
  if (settings.value?.device === 'cpu' && device.value?.gpu) {
    return `CUDA已可用${device.value.name ? `：${device.value.name}` : ''}，建议切到CUDA。`
  }
  return ''
})

const deviceActionText = computed(() => settings.value?.device === 'cuda' ? '改用CPU' : '使用CUDA')
const deviceActionDisabled = computed(() => {
  if (busy.value || deviceSaving.value || !settings.value) return true
  return settings.value.device !== 'cuda' && (deviceLoading.value || !device.value?.gpu)
})

async function detectDevices() {
  if (deviceLoading.value) return
  deviceLoading.value = true
  try {
    const [deviceResult, hardwareResult] = await Promise.allSettled([getDevices(), getHardware()])
    device.value = deviceResult.status === 'fulfilled'
      ? deviceResult.value
      : { gpu: false, message: `CUDA检测失败：${deviceResult.reason?.message || '组件无响应'}` }
    hardware.value = hardwareResult.status === 'fulfilled' ? hardwareResult.value : null
  }finally {
    deviceLoading.value = false
  }
}

async function refreshEnvironment() {
  envLoading.value = true
  try {
    component.value = await getComponentStatus()
  }catch (e) {
    component.value = { connected: false, message: e.message }
  }
  try {
    const catalog = await getVoices()
    voices.value = (catalog.items || []).filter((v) => v.ready)
  }catch {
    voices.value = []
  }
  try {
    settings.value = await getTtsSettings()
    hydrateParameters(settings.value)
  }catch {
    settings.value = null
  }
  envLoading.value = false
  // Torch 检测可能较慢，不挡住文字和音色区；结果回来后再启用 CUDA 切换。
  void detectDevices()
}

function hydrateParameters(info) {
  if (parametersInitialized || !info) return
  if (['zh', 'ja'].includes(info.textLanguage)) textLanguage.value = info.textLanguage
  if (['cut0', 'cut1', 'cut2', 'cut5'].includes(info.textSplitMethod)) {
    textSplitMethod.value = info.textSplitMethod
  }
  const speedValue = Number(info.speed)
  if (Number.isFinite(speedValue) && speedValue >= 0.5 && speedValue <= 2) {
    speed.value = speedValue
  }
  const sampleStepsValue = Number(info.sampleSteps)
  if (Number.isFinite(sampleStepsValue) && sampleStepsValue >= 4 && sampleStepsValue <= 32) {
    sampleSteps.value = sampleStepsValue
  }
  parametersInitialized = true
}

async function pickComponent() {
  if (componentBusy.value) return
  componentBusy.value = true
  error.value = ''
  try {
    const result = await pickTtsComponent()
    if (!result.cancelled) await refreshEnvironment()
  }catch (e) {
    error.value = `选择语音组件失败：${humanError(e)}`
  }finally {
    componentBusy.value = false
  }
}

async function toggleDevice() {
  if (!settings.value || deviceSaving.value) return
  const target = settings.value.device === 'cuda' ? 'cpu' : 'cuda'
  if (target === 'cuda' && !device.value?.gpu) {
    error.value = device.value?.message || '正在检测CUDA，稍等'
    return
  }
  deviceSaving.value = true
  error.value = ''
  try {
    settings.value = await saveTtsSettings({ device: target })
    progress.value = target === 'cuda'
      ? '已切到CUDA，首次会慢一点'
      : '已切到CPU，会慢一些'
  }catch (e) {
    error.value = `设备切换失败：${humanError(e)}`
  }finally {
    deviceSaving.value = false
  }
}

async function loadAdopted() {
  try {
    const data = await listAdoptedVoices()
    adopted.value = data.items || []
  }catch {
    adopted.value = []
  }
}

async function onVoiceChange(id) {
  selectedVoiceId.value = id
  if (!id) return
  try {
    await selectVoice(id)
    currentVoiceId.value = id
  }catch (e) {
    error.value = `切声音失败：${humanError(e)}`
  }
}

function playUrl(url, playId) {
  if (!audioEl.value || !url) return
  audioEl.value.src = url
  playingId.value = playId
  const p = audioEl.value.play()
  if (p && p.catch) p.catch(() => { playingId.value = '' })
}

function playTake(takeId, playId) {
  playUrl(takeMediaUrl(takeId), playId)
}

function formatSize(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)}KB`
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`
}

// 生成：串行，一次一句；换声音先调 selectVoice 再生成（和配音页 generateOne 一样）。
async function generate() {
  if (busy.value || !canGenerate.value) return
  const managedCuda = settings.value?.device === 'cuda' && settings.value?.serviceMode !== 'external'
  if (managedCuda && deviceLoading.value) {
    error.value = '正在检测CUDA，等一下再生成'
    return
  }
  if (managedCuda && device.value && !device.value.gpu) {
    error.value = '组件不支持CUDA。改用CPU，或装GPU加速扩展'
    return
  }
  const input = text.value.trim()
  const voice = voices.value.find((v) => v.id === selectedVoiceId.value)
  if (!voice) {
    error.value = '先选一个声音'
    return
  }
  busy.value = true
  error.value = ''
  progress.value = '正在生成…'
  try {
    if (selectedVoiceId.value !== currentVoiceId.value) {
      await selectVoice(selectedVoiceId.value)
      currentVoiceId.value = selectedVoiceId.value
    }
    const record = await generateTake({
      text: input,
      name: `语音合成-${input.slice(0, 8)}`,
      textLanguage: textLanguage.value,
      textSplitMethod: textSplitMethod.value,
      speed: Number(speed.value),
      fragmentInterval: fixedFragmentInterval,
      sampleSteps: Number(sampleSteps.value),
    })
    if (!record || !record.duration) throw new Error('没有拿到音频时长')
    const take = {
      takeId: record.id,
      audioId: record.audioId || '',
      duration: Number(record.duration),
      voiceId: selectedVoiceId.value,
      voiceName: voice.name,
      text: input,
      generatedAt: new Date().toISOString().slice(0, 19).replace('T', ' '),
    }
    takes.value = [...takes.value, take]
    // 生成只产生候选；必须等 adopt 接口成功，才能显示“已采用”。
    progress.value = `已生成，${formatDuration(take.duration)}`
  }catch (e) {
    error.value = `生成失败：${humanError(e)}`
    progress.value = ''
  }finally {
    busy.value = false
  }
}

async function adopt(take) {
  if (adoptingId.value) return
  adoptingId.value = take.takeId
  error.value = ''
  try {
    const name = adoptName.value.trim() || take.text.slice(0, 8) || '语音合成'
    await adoptVoiceTake(take.takeId, name)
    adoptedTakeIds.value = [...new Set([...adoptedTakeIds.value, take.takeId])]
    progress.value = `已采用“${name}”`
    await loadAdopted()
  }catch (e) {
    error.value = `采用失败：${humanError(e)}`
  }finally {
    adoptingId.value = ''
  }
}

async function saveTake(take) {
  if (savingId.value) return
  savingId.value = take.takeId
  error.value = ''
  try {
    const label = adoptName.value.trim() || take.text.slice(0, 8) || '语音合成'
    const res = await saveVoiceFile({ takeId: take.takeId, label })
    lastSaveDir.value = res?.dir || ''
    progress.value = `已保存“${res?.name || label}”`
    ui.showToast(`已保存${res?.name || '音频'}`)
  }catch (e) {
    const msg = `保存失败：${humanError(e)}`
    error.value = msg
    ui.showToast(msg)
  }finally {
    savingId.value = ''
  }
}

async function saveAdopted(item) {
  if (savingId.value) return
  savingId.value = item.name
  error.value = ''
  try {
    const res = await saveVoiceFile({ name: item.name })
    lastSaveDir.value = res?.dir || ''
    progress.value = `已定位“${res?.name || item.name}”`
    ui.showToast(`已保存到本地：${res?.name || item.name}`)
  }catch (e) {
    const msg = `保存失败：${humanError(e)}`
    error.value = msg
    ui.showToast(msg)
  }finally {
    savingId.value = ''
  }
}

async function openSavedDir() {
  if (!lastSaveDir.value) return
  try {
    await openFolder(lastSaveDir.value)
  }catch (e) {
    ui.showToast(`打开文件夹失败：${humanError(e)}`)
  }
}

onMounted(async () => {
  await refreshEnvironment()
  await loadAdopted()
})
</script>

<style scoped>
.voice-synth-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  /* R35：.main 是 overflow:hidden 的 flex 列，页面根必须自己 flex:1 + 滚；
     少了这两行，候选/已采用列表超过一屏就被 .main 裁掉、整条链上没有滚动条。 */
  flex: 1;
  overflow-x: hidden;
  overflow-y: auto;
  /* R35：横向留白对齐全站页面节奏（原来 16px 贴边） */
  padding: var(--pad-page-y) var(--pad-page-x) var(--pad-page-bottom);
  /* R35：内容栏宽和全站统一，页头横坐标切页不跳；flex/overflow 三行原样不动 */
  width: 100%;
  max-width: var(--page-max);
  margin: 0 auto;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.toolbar .page-sub {
  flex: 1;
  min-width: 0;
  margin: 0;
}

.toolbar .back-btn {
  margin-left: auto;
  color: var(--muted);
}

.hint {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  margin: 0;
  line-height: 1.7;
}

.error-text {
  color: var(--danger);
  font-size: var(--fs-body-sm);
  margin: 2px 0;
  /* r25 T7：报错里可能带长路径，允许断词换行 */
  overflow-wrap: break-word;
}

.status-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.device-hint {
  margin: 0;
  max-width: 100%;
}

/* 三个操作按钮绑成一组：窄窗换行时整组一起走，不会只剩“重新检查”一个掉到下一行 */
.status-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sec {
  font-size: var(--fs-caption);
  color: var(--muted);
  margin: 4px 0 6px;
}

.synth-box :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.synth-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.synth-box :deep(.n-input__textarea-el) {
  /* R41：90px 只够看两行，用户嫌矮；给到 150px，想更大还能自己拉。 */
  min-height: 150px;
}

.field-label {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  flex-shrink: 0;
}

.synth-params {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--border-soft);
}

.param-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.param-note {
  color: var(--faint);
  font-size: var(--fs-caption);
  line-height: 1.5;
}

.param-footer {
  align-self: flex-start;
  margin-top: 2px;
}

.range-field .field-label {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.range-field .field-label b {
  color: var(--text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.range-field :deep(.n-slider) {
  margin: 5px 0 2px;
}

.synth-controls {
  display: grid;
  grid-template-columns: minmax(200px, 1fr) minmax(220px, 1fr) auto;
  align-items: end;
  gap: 12px;
}

.control-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.generate-controls {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  min-width: 112px;
}

.generate-btn {
  width: 112px;
}

.char-count {
  color: var(--faint);
  font-size: var(--fs-caption);
  white-space: nowrap;
}

.progress-text {
  max-width: 260px;
  color: var(--muted);
  font-size: var(--fs-caption);
  text-align: right;
}

.takes-block,
.adopted-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.adopted-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.adopted-heading .sec {
  margin-bottom: 0;
}

.adopted-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.take-row {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  background: rgba(255, 255, 255, 0.018);
}

.take-row.adopted {
  border-color: rgba(105, 184, 239, 0.34);
  background: var(--accent-softer);
}

.take-index {
  color: var(--faint);
  font-size: var(--fs-caption);
  text-align: center;
}

.take-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.take-text {
  min-width: 0;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
}

.take-meta {
  font-size: var(--fs-caption);
}

.take-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex-wrap: wrap;
}

.muted {
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.empty-hint {
  padding: 16px;
  border: 1px dashed var(--border-soft);
  border-radius: var(--radius-md);
}

@media (max-width: 1180px) {
  .param-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .synth-controls {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .generate-controls {
    grid-column: 1 / -1;
    flex-direction: row;
    align-items: center;
    justify-content: flex-end;
  }

  .progress-text {
    margin-right: auto;
    text-align: left;
  }
}

@media (max-width: 720px) {
  .take-row {
    grid-template-columns: 24px minmax(0, 1fr);
  }

  .take-actions {
    grid-column: 2;
    justify-content: flex-start;
  }
}

@media (max-width: 560px) {
  .param-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .param-footer {
    align-self: stretch;
    text-align: left;
  }

  .synth-controls {
    grid-template-columns: minmax(0, 1fr);
  }

  .generate-controls {
    grid-column: auto;
    flex-direction: column;
    align-items: stretch;
  }

  .generate-btn {
    width: 100%;
  }

  .progress-text {
    max-width: 100%;
  }
}
</style>
