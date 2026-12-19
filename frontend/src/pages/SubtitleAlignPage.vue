<!-- 字幕识别（独立工具页，不依赖项目）：
     专门处理字幕：从语音合成已采用的音频里挑一段 → 识别中文（可带原稿锚定）
     → 逐条改字/时间 → 导出 SRT。
     识别是草稿，不假装已经人工校对；有原稿时用 ASR 时间戳给原稿打轴，
     没原稿时直接给识别结果。 -->
<template>
  <div class="subtitle-align-pane">
    <audio
      ref="audioEl"
      preload="none"
      style="display: none"
      @timeupdate="onTimeUpdate"
      @ended="onAudioEnded"
    />

    <div class="toolbar page-head">
      <n-button quaternary size="small" class="back-btn" @click="router.push('/more')"><AppIcon name="chevron-left" />返回更多功能</n-button>
    </div>

    <!-- 模式选择：这是两条独立链路，不混在一个按钮里。
         跨文字对齐沿用日文原稿当时间尺；中文语音识别走本地 ASR。 -->
    <n-card class="step-box mode-box">
      <div class="sec">识别模式</div>
      <n-radio-group class="mode-switch" :value="mode" aria-label="字幕识别模式" @update:value="setMode">
        <n-radio class="mode-card" :class="{ active: mode === 'cross' }" value="cross">
          <span class="mode-title">跨文字对齐</span>
          <span class="mode-desc">日文配音→中文字幕，日文原稿负责时间轴</span>
        </n-radio>
        <n-radio class="mode-card" :class="{ active: mode === 'zh' }" value="zh">
          <span class="mode-title">中文语音识别</span>
          <span class="mode-desc">中文配音→中文字幕，本地ASR直接识别</span>
        </n-radio>
      </n-radio-group>
      <p class="hint">{{ modeHint }}</p>
    </n-card>

    <!-- 第一步：音频可以来自语音合成已采用列表，也可以直接上传外部音频 -->
    <n-card class="step-box">
      <div class="sec">1 · 选音频</div>
      <div class="step-row audio-upload-row">
        <n-button size="small" :disabled="uploading" @click="audioFile.click()">
          {{ uploading ? '上传中…' : '上传音频' }}
        </n-button>
        <span class="hint">wav/mp3/m4a/flac/ogg，200MB以内</span>
        <span v-if="mode === 'cross'" class="guide-warn upload-warn">跨文字对齐按本软件合成的语音调优，外部音频可能对不准</span>
      </div>
      <input
        ref="audioFile"
        class="file-input"
        type="file"
        accept=".wav,.mp3,.m4a,.flac,.ogg,audio/*"
        @change="uploadAudio"
      />
      <p v-if="listLoading" class="muted">正在读取语音库…</p>
      <p v-else-if="listError" class="error-text">{{ listError }}</p>
      <div v-else-if="!adopted.length" class="empty-state">
        <p class="muted">还没有音频。点“上传音频”，或去语音合成生成</p>
        <n-button type="primary" @click="router.push('/voice-synth')">去语音合成</n-button>
      </div>
      <div v-else class="audio-list">
        <p v-if="!audioPath" class="guide-warn">还没选音频：点一下下面任意一条音频，选中后才能识别</p>
        <p v-else class="guide-ok">已选中音频，点下方“{{ mode === 'zh' ? '识别中文' : '开始对齐' }}”</p>
        <div
          v-for="item in adopted"
          :key="item.path"
          class="audio-row"
          :class="{ selected: item.path === audioPath }"
          @click="selectAudio(item)"
        >
          <span class="audio-dot" :class="{ on: item.path === audioPath }" aria-hidden="true" />
          <span class="audio-name">{{ item.name }}</span>
          <n-tag v-if="item.path === audioPath" size="small" type="info" round>已选中</n-tag>
          <n-tag class="source-chip" size="small" round>{{ item.source === 'upload' ? '上传' : '已采用' }}</n-tag>
          <span class="muted">{{ formatDuration(item.duration) }}{{ item.size ? ` · ${formatSize(item.size)}` : '' }}{{ item.created ? ` · ${formatStamp(item.created)}` : '' }}</span>
          <n-button quaternary size="small" @click.stop="playUrl(item.url, item.path)">
            {{ playingId === item.path ? '播放中…' : '试听' }}
          </n-button>
        </div>
      </div>
    </n-card>

    <!-- 第二步：文字。跨文字对齐要日文原稿 + 中文翻译；中文识别只要中文，
         原稿可留空（留空就是纯 ASR 草稿）。 -->
    <n-card class="step-box">
      <div class="sec">2 · 文字</div>
      <template v-if="mode === 'cross'">
        <div class="field-row">
          <span class="field-label">日文原稿*</span>
          <n-button quaternary size="small" @click="jpFile.click()">上传txt</n-button>
        </div>
        <n-input
          id="align-jp"
          v-model:value="jpText"
          type="textarea"
          :rows="5"
          placeholder="和配音逐字对应的日文原稿"
        />
        <input
          ref="jpFile"
          class="file-input"
          type="file"
          accept=".txt,text/plain"
          @change="loadText($event, 'jp')"
        />
        <p v-if="jpFrom" class="file-note">已读入{{ jpFrom }}（{{ jpEnc }}）</p>
      </template>

      <div class="field-row">
        <span class="field-label">{{ mode === 'cross' ? '中文翻译*' : '中文原稿，可留空' }}</span>
        <n-button quaternary size="small" @click="zhFile.click()">上传txt</n-button>
      </div>
      <n-input
        id="align-zh"
        v-model:value="zhText"
        type="textarea"
        :rows="5"
        :placeholder="mode === 'cross' ? '这段日文配音对应的中文翻译' : '没有原稿就留空'"
      />
      <input
        ref="zhFile"
        class="file-input"
        type="file"
        accept=".txt,text/plain"
        @change="loadText($event, 'zh')"
      />
      <p v-if="zhFrom" class="file-note">已读入{{ zhFrom }}（{{ zhEnc }}）</p>
      <p v-if="recognizing" class="hint">正在识别，第一次要加载模型</p>
      <p v-if="recognizeWarning" class="hint warn">{{ recognizeWarning }}</p>
      <p v-if="recognizeInfo" class="hint">{{ recognizeInfo }}</p>

      <div class="step-row">
        <n-button
          v-if="mode === 'cross'"
          type="primary"
          class="run-btn"
          :disabled="!canCross || analyzing"
          @click="analyze"
        >
          {{ analyzing ? '对齐中…' : '跨文字对齐' }}
        </n-button>
        <n-button
          v-else
          type="primary"
          class="run-btn"
          :disabled="!audioPath || recognizing"
          @click="recognizeChinese"
        >
          {{ recognizing ? '识别中…' : '识别中文' }}
        </n-button>
        <span class="progress-text">{{ progress }}</span>
      </div>
      <p v-if="mode === 'cross' && !jpText.trim() && audioPath" class="hint">没有日文原稿就切到“中文语音识别”</p>
      <p v-if="analyzeError" class="error-text">{{ analyzeError }}</p>
      <p v-if="trimmedMs" class="hint">
        修过音：{{ formatDuration(trimmedMs / 1000) }}，去掉开头
        {{ formatDuration((headTrimMs || 0) / 1000) }}杂音 · 共{{ cues.length }}条
      </p>
      <p v-if="timingSourceText" class="hint">
        时间来源：{{ timingSourceText }}<span v-if="confCounts"> · {{ confCounts }}</span>
      </p>
    </n-card>

    <!-- 第三步：cue 列表（单条列表，照搬字幕页的编辑形态） -->
    <div v-if="cues.length" class="cue-block">
      <div class="cue-header">
        <div class="cue-title-group">
          <div class="sec">3 · 字幕</div>
          <div class="cue-legend">
            <template v-if="mode === 'zh'">
              <span class="legend-item"><n-tag class="conf-chip mfa" type="info" size="small" round>ASR</n-tag>中文识别</span>
            </template>
            <template v-else>
              <span class="legend-item"><n-tag class="conf-chip mfa" type="info" size="small" round>MFA</n-tag>强制对齐</span>
              <span class="legend-item"><n-tag class="conf-chip snapped" type="success" size="small" round>TOKEN</n-tag>生成日志计时</span>
              <span class="legend-item"><n-tag class="conf-chip snapped" type="success" size="small" round>SNAPPED</n-tag>贴上真停顿</span>
              <span class="legend-item"><n-tag class="conf-chip est" type="warning" size="small" round>EST</n-tag>比例估计，等耳朵验</span>
            </template>
          </div>
        </div>
        <div class="cue-actions-top">
          <n-button size="small" secondary @click="playAll">
            {{ playingId === '__all__' ? '播放中…' : '试听音频' }}
          </n-button>
          <n-button type="primary" size="small" :disabled="!cues.length || srtExporting" :loading="srtExporting" @click="exportSrt">导出SRT</n-button>
          <n-button v-if="srtExportDir" size="small" secondary @click="openSrtDir">打开所在文件夹</n-button>
        </div>
      </div>
      <div
        v-for="(cue, ci) in cues"
        :key="ci"
        class="cue-row"
        :class="{ active: playheadMs >= cue.startMs && playheadMs < cue.endMs }"
      >
        <n-button quaternary size="small" title="从这条开始试听" @click="playCue(cue)">▶</n-button>
        <n-input
          class="time-input"
          size="small"
          :value="formatTime(cue.startMs)"
          title="开始时间，如0:01.2"
          @change="(v) => commitCueTime(ci, 'startMs', v)"
        />
        <span class="dash">–</span>
        <n-input
          class="time-input"
          size="small"
          :value="formatTime(cue.endMs)"
          title="结束时间"
          @change="(v) => commitCueTime(ci, 'endMs', v)"
        />
        <n-input
          class="cue-text"
          size="small"
          :value="cue.text"
          placeholder="字幕文字"
          @change="(v) => commitCueText(ci, v)"
        />
        <n-tag class="conf-chip" :class="confClass(cue.conf)" size="small" round :type="confClass(cue.conf) === 'mfa' ? 'info' : confClass(cue.conf) === 'snapped' ? 'success' : 'warning'">{{ cue.conf }}</n-tag>
        <n-button quaternary size="small" title="和下一条并成一条" :disabled="ci === cues.length - 1" @click="mergeOneCue(ci)">合并</n-button>
        <n-button quaternary size="small" title="删掉这条" @click="deleteOneCue(ci)">删除</n-button>
      </div>
      <p v-if="editError" class="error-text">{{ editError }}</p>
      <!-- 第 3 阶段：耳检清单——后端 verify()/ear_check_list 标出来的条目，
           按语速异常 → EST 边界 → 时长异常排好，先听这些。 -->
      <div v-if="earCheck.length" class="ear-block">
        <div class="sec">耳检清单，先听这{{ earCheck.length }}条</div>
        <div v-for="item in earCheck" :key="item.cue" class="ear-row">
          <span class="ear-time">{{ formatTime(item.start * 1000) }}–{{ formatTime(item.end * 1000) }}</span>
          <span class="ear-text">{{ item.text }}</span>
          <span class="muted">{{ earReason(item) }}</span>
        </div>
      </div>
    </div>
    <p v-else-if="analyzed" class="hint">没切出字幕，可能没人声或文字是空的。</p>
    <p v-else class="hint">
      {{ mode === 'cross'
        ? '还没对齐。填原稿和翻译，点“跨文字对齐”。'
        : '还没识别。选中文配音，点“识别中文”' }}
    </p>
  </div>
</template>

<script setup>
import { computed, onMounted, ref }from 'vue'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import { analyzeStandaloneSubtitles, exportSrtFile, listSubtitleUploads, recognizeStandaloneSubtitles, uploadSubtitleAudio }from '../api/subtitle.js'
import { openFolder }from '../api/export.js'
import { listAdoptedVoices }from '../api/voice.js'
import { useUiStore }from '../stores/ui.js'
import AppIcon from '../components/AppIcon.vue'
import { formatDuration, formatStamp }from '../utils/voice.js'
import { decodeTextWithEncoding }from '../utils/text-decode.js'
import {
  buildRowCues,
  clampCues,
  deleteCue,
  formatSrt,
  formatTime,
  mergeCueWithNext,
  parseTimeToMs,
}from '../utils/subtitle.js'
import { NButton, NCard, NInput, NRadio, NRadioGroup, NTag }from 'naive-ui'

const router = useRouter()
const ui = useUiStore()

const audioPath = ref('')
const adopted = ref([]) // 已采用配音 + 自己上传的音频：{name, path, duration, size, url, created, source}
const audioFile = ref(null)
const uploading = ref(false)
const listLoading = ref(true)
const listError = ref('')

// 两种模式各走各的接口：
// cross = 日文原稿当日文时间尺，中文翻译挂到时间轴上；
// zh    = 中文语音识别，中文原稿可选，给了就按原稿打轴。
const mode = ref('cross')
const modeHint = computed(() => (
  mode.value === 'cross'
    ? '日文原稿打轴，中文翻译挂上去'
    : '本地识别中文配音，原稿可留空'
))

const zhText = ref('')
const jpText = ref('')
const zhFrom = ref('') // R41：读入的txt文件名，读进来才显示
const jpFrom = ref('')
// R41：认出来的编码（UTF-8 / gbk / shift_jis）。显示出来是为了认错时用户一眼能看见，
// 比静默猜测强；识别逻辑见 utils/text-decode.js。
const zhEnc = ref('')
const jpEnc = ref('')
const zhFile = ref(null)
const jpFile = ref(null)
const analyzing = ref(false)
const recognizing = ref(false)
const analyzeError = ref('')
const recognizeWarning = ref('')
const recognizeInfo = ref('')
const analyzed = ref(false)
const progress = ref('')

// R41：本地 txt 上传上限。剧本 txt 一般几十 KB，2 MB 够宽了，再大肯定是拿错了文件。
const MAX_TXT_BYTES = 2 * 1024 * 1024

const cues = ref([])
const trimmedMs = ref(0)
const headTrimMs = ref(0)
const mediaUrl = ref('')
const editError = ref('')
// 第 3 阶段：新管线的时间来源（MFA / EST）+ 耳检清单（后端 ear_check）。
// 没日文走旧路子时，这两个是空的，界面不显示。
const timingSource = ref('')
const earCheck = ref([])

const audioEl = ref(null)
const playingId = ref('')
const playheadMs = ref(0)
const stopAtMs = ref(null)

const canCross = computed(() => (
  !!audioPath.value && !!zhText.value.trim() && !!jpText.value.trim()
))

// R41：文本解码搬到了 utils/text-decode.js（纯函数，可单测）：
// 先按 UTF-8 严格解，不行再让 GBK / Shift-JIS 各解一次、打分取胜者。
// 这里不做「谁先解成功算谁」——那样 Shift-JIS 的日文会被 GBK 蒙掉，正文变乱码。
// 解码结果自带 encoding 名字，用来告诉用户是按哪种编码读的。

// R41：读本地 txt 进对应的 textarea。纯前端，不发请求、不落盘。
async function loadText(event, kind) {
  const file = event.target.files?.[0]
  event.target.value = '' // 允许同一个文件再选一次
  if (!file) return
  if (file.size > MAX_TXT_BYTES) {
    ui.showToast('txt太大，2MB以内')
    return
  }
  try {
    const buffer = await file.arrayBuffer()
    const { text, encoding } = decodeTextWithEncoding(buffer)
    if (!text.trim()) throw new Error('文件是空的')
    if (kind === 'zh') {
      zhText.value = text
      zhFrom.value = file.name
      zhEnc.value = encoding
    }else {
      jpText.value = text
      jpFrom.value = file.name
      jpEnc.value = encoding
    }
    ui.showToast(`已读入${file.name}（${encoding}）：${text.length}字`)
  }catch (error) {
    ui.showToast(`读不了这个文件：${humanError(error)}`)
  }
}

async function loadAdopted() {
  listLoading.value = true
  listError.value = ''
  try {
    const [voiceData, uploadData] = await Promise.all([
      listAdoptedVoices(),
      listSubtitleUploads().catch(() => ({ items: [] })),
    ])
    const uploads = (uploadData.items || []).map((item) => ({ ...item, source: 'upload' }))
    const voices = (voiceData.items || []).map((item) => ({ ...item, source: 'adopted' }))
    adopted.value = [...uploads, ...voices]
  }catch (e) {
    listError.value = /[\u4e00-\u9fff]/.test(e.message || '') ? `读语音库失败：${humanError(e)}` : '读语音库失败，本地服务未连接，重启软件试试'
    adopted.value = []
  }finally {
    listLoading.value = false
  }
}

function selectAudio(item) {
  if (audioPath.value === item.path) return
  audioPath.value = item.path
  resetResult()
}

// 上传外部音频：后端统一转 16kHz WAV；成功后直接塞进列表并选中。
async function uploadAudio(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || uploading.value) return
  if (file.size > 200 * 1024 * 1024) {
    ui.showToast('音频太大，200MB以内')
    return
  }
  uploading.value = true
  try {
    const item = await uploadSubtitleAudio(file)
    const row = { ...item, source: 'upload' }
    adopted.value = [row, ...adopted.value.filter((x) => x.path !== row.path)]
    audioPath.value = row.path
    resetResult()
    ui.showToast(`已上传${item.name}`)
  }catch (e) {
    ui.showToast(`上传失败：${humanError(e)}`)
  }finally {
    uploading.value = false
  }
}

// 切模式就清掉上一模式的结果，免得把跨文字对齐的 cue 当 ASR 结果继续改。
// 文字框保留：同一句中文在两个模式里都用得上，用户自己决定留不留。
function resetResult() {
  cues.value = []
  trimmedMs.value = 0
  headTrimMs.value = 0
  mediaUrl.value = ''
  analyzed.value = false
  progress.value = ''
  analyzeError.value = ''
  recognizeWarning.value = ''
  recognizeInfo.value = ''
  timingSource.value = ''
  earCheck.value = []
  editError.value = ''
  playheadMs.value = 0
  stopAtMs.value = null
  playingId.value = ''
  if (audioEl.value) audioEl.value.pause()
}

function setMode(next) {
  if (mode.value === next) return
  mode.value = next
  resetResult()
}

function formatSize(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)}KB`
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`
}

// 列表里试听：直接播已采用音频的 url（和语音合成页的已采用列表同款）。
function playUrl(url, playId) {
  if (!audioEl.value || !url) return
  if (playingId.value === playId && !audioEl.value.paused) {
    audioEl.value.pause()
    playingId.value = ''
    return
  }
  audioEl.value.src = url
  playingId.value = playId
  const p = audioEl.value.play()
  if (p && p.catch) p.catch(() => { playingId.value = '' })
}

async function recognizeChinese() {
  if (!audioPath.value || recognizing.value || mode.value !== 'zh') return
  recognizing.value = true
  analyzeError.value = ''
  recognizeWarning.value = ''
  recognizeInfo.value = ''
  progress.value = '正在识别中文…'
  timingSource.value = ''
  earCheck.value = []
  try {
    const result = await recognizeStandaloneSubtitles(audioPath.value, zhText.value.trim())
    if (!result.cues?.length) throw new Error('没识别到台词，可能没人声或音量太小')
    cues.value = (result.cues || []).map((c) => ({
      startMs: Math.round(c.start * 1000),
      endMs: Math.round(c.end * 1000),
      text: c.text || '',
      jp: '',
      conf: normalizeConf(c.conf),
    }))
    // 有原稿且对齐成功：保留原稿；没原稿或对齐失败：用识别草稿填回去。
    if (result.text) zhText.value = result.text
    trimmedMs.value = Math.round((result.duration ?? 0) * 1000)
    headTrimMs.value = result.trim?.headTrimMs || 0
    timingSource.value = result.timingSource || 'ASR'
    earCheck.value = result.earCheck || []
    mediaUrl.value = result.mediaUrl || ''
    analyzed.value = true
    recognizeWarning.value = result.warning || ''
    const model = [result.model, result.device, result.computeType].filter(Boolean).join(' · ')
    const match = result.match === null || result.match === undefined
      ? ''
      : ` · 原稿匹配${Math.round(result.match * 100)}%`
    recognizeInfo.value = model ? `识别模型：${model}${match}` : match.replace(/^ · /, '')
    progress.value = `已识别${cues.value.length}条字幕`
  }catch (e) {
    analyzeError.value = `识别失败：${humanError(e)}`
    progress.value = ''
  }finally {
    recognizing.value = false
  }
}

async function analyze() {
  if (!canCross.value || analyzing.value || mode.value !== 'cross') return
  analyzing.value = true
  analyzeError.value = ''
  progress.value = '正在跨文字对齐…'
  timingSource.value = ''
  earCheck.value = []
  try {
    const result = await analyzeStandaloneSubtitles(audioPath.value, jpText.value, zhText.value)
    if (result.timingSource) {
      // 第 3 阶段：新管线形状——cue 自带文字、时间、置信度，直接用，
      // 不再按日文分句重配中文（buildRowCues 的 pairCuesWithChinese 是旧路子）。
      cues.value = (result.cues || []).map((c) => ({
        startMs: Math.round(c.start * 1000),
        endMs: Math.round(c.end * 1000),
        text: c.text || '',
        jp: '',
        conf: normalizeConf(c.conf),
      }))
      if (!cues.value.length) throw new Error('没切出字幕，可能没人声或文字是空的')
      trimmedMs.value = Math.round((result.duration ?? 0) * 1000)
      headTrimMs.value = result.trim?.headTrimMs || 0
      timingSource.value = result.timingSource
      earCheck.value = result.earCheck || []
    }else {
      const built = buildRowCues(result, zhText.value)
      if (!built.cues.length) throw new Error('没切出字幕，可能没人声或文字是空的')
      cues.value = built.cues
      trimmedMs.value = built.trimmedMs
      headTrimMs.value = built.headTrimMs || 0
    }
    mediaUrl.value = result.mediaUrl || ''
    analyzed.value = true
    progress.value = `已对上${cues.value.length}条字幕`
  }catch (e) {
    analyzeError.value = `跨文字对齐失败：${humanError(e)}`
    progress.value = ''
  }finally {
    analyzing.value = false
  }
}

// 管线 cue 的 conf：ASR（中文识别）、MFA（强制对齐，最准）、
// SNAPPED（贴上真停顿）、EST（比例估计）、LINE_START（第一条起点就是修过音的 0 点）。
function normalizeConf(conf) {
  if (conf === 'ASR' || conf === 'ASR-ALIGN') return 'ASR'
  if (conf === 'MFA') return 'MFA'
  if (conf === 'TOKEN') return 'TOKEN'
  if (conf === 'SNAPPED' || conf === 'LINE_START') return 'SNAPPED'
  return 'EST'
}

function confClass(conf) {
  if (conf === 'ASR' || conf === 'MFA') return 'mfa'
  return conf === 'SNAPPED' || conf === 'TOKEN' ? 'snapped' : 'est'
}

const timingSourceText = computed(() => {
  if (timingSource.value === 'ASR') return '中文语音识别'
  if (timingSource.value === 'ASR-ALIGN') return '中文语音识别锚定原稿'
  if (timingSource.value === 'MFA') return 'MFA强制对齐'
  if (timingSource.value === 'TOKEN') return '生成日志计时，40ms/token'
  if (timingSource.value === 'EST') return '比例估计，没给MFA时间戳'
  return ''
})

const confCounts = computed(() => {
  const counts = { ASR: 0, MFA: 0, TOKEN: 0, SNAPPED: 0, EST: 0 }
  for (const c of cues.value) if (counts[c.conf] !== undefined) counts[c.conf]++
  return Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => `${k} ${n}条`)
    .join(' · ')
})

// 耳检原因翻成中文：用条目自己带的时间和文字算，不依赖 cue 列表
// （用户改了 cue 也不串；kind 是后端 ear_check_list 给的机器可读分类）。
function earReason(item) {
  const dur = (item.end ?? 0) - (item.start ?? 0)
  if (item.kind === 'semantic') return 'DP推测的，先听这条'
  if (item.kind === 'speed') {
    const rate = dur > 0 ? (item.text || '').length / dur : 0
    return `语速${rate.toFixed(1)}字/秒，听听是不是真这么快`
  }
  if (item.kind === 'est') return '边界是比例估计，没贴上真停顿'
  return `时长${dur.toFixed(2)}秒，不在2到4秒内`
}

onMounted(loadAdopted)

// ===== 试听（播修过音的音频，播放头对得上字幕时间；和字幕页 playRow 同款） =====
function playFrom(fromMs, stopAt, playId) {
  if (!audioEl.value || !mediaUrl.value) return
  playheadMs.value = fromMs
  stopAtMs.value = stopAt
  audioEl.value.src = mediaUrl.value
  audioEl.value.currentTime = fromMs / 1000
  const p = audioEl.value.play()
  if (p && p.catch) p.catch(() => { playingId.value = '' })
  playingId.value = playId
}

function playCue(cue) {
  if (playingId.value && audioEl.value && !audioEl.value.paused) {
    audioEl.value.pause()
    playingId.value = ''
    return
  }
  playFrom(cue.startMs, cue.endMs, `cue-${cue.startMs}`)
}

function playAll() {
  if (playingId.value === '__all__' && audioEl.value && !audioEl.value.paused) {
    audioEl.value.pause()
    playingId.value = ''
    return
  }
  playFrom(0, null, '__all__')
}

function onTimeUpdate() {
  if (!audioEl.value || !playingId.value) return
  playheadMs.value = Math.round(audioEl.value.currentTime * 1000)
  if (stopAtMs.value !== null && playheadMs.value >= stopAtMs.value) {
    audioEl.value.pause()
    playingId.value = ''
    stopAtMs.value = null
  }
}

function onAudioEnded() {
  playingId.value = ''
  stopAtMs.value = null
}

// ===== cue 编辑（照搬字幕页：改文字、改起止时间、删、合并） =====
function commitCueText(ci, value) {
  const cue = cues.value[ci]
  if (!cue || cue.text === value) return
  cues.value = cues.value.map((c, i) => (i === ci ? { ...c, text: value } : c))
}

function commitCueTime(ci, key, value) {
  const cue = cues.value[ci]
  if (!cue) return
  const ms = parseTimeToMs(value)
  if (ms === null) {
    editError.value = '时间格式不对，如0:01.2'
    return
  }
  editError.value = ''
  cues.value = clampCues(
    cues.value.map((c, i) => (i === ci ? { ...c, [key]: ms } : c)),
    trimmedMs.value,
  )
}

function mergeOneCue(ci) {
  const next = mergeCueWithNext(cues.value, ci)
  if (next) cues.value = next
}

function deleteOneCue(ci) {
  const next = deleteCue(cues.value, ci)
  if (next) cues.value = next
}

// ===== 导出 SRT（桌面壳走后端直写，WebView2下Blob下载静默无效） =====
const srtExporting = ref(false)
const srtExportDir = ref('')

async function openSrtDir() {
  if (!srtExportDir.value) return
  try {
    await openFolder(srtExportDir.value)
  }catch (e) {
    ui.showToast(`打开文件夹失败：${humanError(e)}`)
  }
}

async function exportSrt() {
  const srt = formatSrt(cues.value)
  if (!srt || srtExporting.value) return
  srtExporting.value = true
  try {
    const picked = adopted.value.find((item) => item.path === audioPath.value)
    const baseName = picked?.name ? picked.name.replace(/\.[^.]+$/, '') : '字幕识别'
    const res = await exportSrtFile(srt, baseName)
    srtExportDir.value = res?.dir || ''
    ui.showToast(`已导出${res?.name || 'SRT字幕'}`)
  }catch (e) {
    ui.showToast(`导出失败：${humanError(e)}`)
  }finally {
    srtExporting.value = false
  }
}
</script>

<style scoped>
.subtitle-align-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  /* R35：.main 是 overflow:hidden 的 flex 列，页面根必须自己 flex:1 + 滚；
     少了这两行，cue 列表超过一屏就被 .main 裁掉、整条链上没有滚动条。 */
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

.hint.warn {
  color: var(--gold);
}

.error-text {
  color: var(--danger);
  font-size: var(--fs-body-sm);
  margin: 2px 0;
  /* r25 T7：报错里可能带长路径，允许断词换行 */
  overflow-wrap: break-word;
}

.sec {
  font-size: var(--fs-caption);
  color: var(--muted);
  margin: 4px 0 6px;
}

.field-label {
  font-size: var(--fs-body-sm);
  color: var(--muted);
}

.step-box :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.step-box .sec {
  margin: 0;
  color: var(--text);
  font-size: var(--fs-body);
  font-weight: 600;
}

/* 两种模式是并列入口：做成两张可选卡片，不用下拉，一眼看清区别。 */
.mode-box :deep(.n-card__content) {
  gap: 8px;
}

.mode-switch {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.mode-card {
  flex: 1 1 200px;
  min-width: 0;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  background: rgba(255, 255, 255, 0.018);
  cursor: pointer;
}

.mode-card:hover {
  border-color: var(--border);
  background: rgba(255, 255, 255, 0.03);
}

.mode-card.active {
  border-color: rgba(105, 184, 239, 0.38);
  background: var(--accent-softer);
  /* 左侧的选中竖条改用边框画，不用 inset 阴影；内边距不动，文字位置和原来一样 */
  border-left: 3px solid var(--accent);
}

.mode-card :deep(.n-radio__label) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.mode-title {
  font-size: var(--fs-body-sm);
  font-weight: 600;
}

.mode-desc {
  color: var(--muted);
  font-size: var(--fs-caption);
  line-height: 1.5;
  overflow-wrap: break-word;
}

.step-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.path-text {
  word-break: break-all;
  font-size: var(--fs-body-sm);
  /* r25 T7：step-row 里的 flex 项，没 min-width: 0 长路径顶不下去 */
  min-width: 0;
}

.audio-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.audio-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  background: rgba(255, 255, 255, 0.018);
  cursor: pointer;
  flex-wrap: wrap;
}

.audio-row:hover {
  border-color: var(--border);
  background: rgba(255, 255, 255, 0.03);
}

.audio-row.selected {
  border-color: rgba(105, 184, 239, 0.38);
  background: var(--accent-softer);
}

.guide-warn {
  margin: 0;
  font-size: var(--fs-body-sm);
  color: #f59e0b;
}

.guide-ok {
  margin: 0;
  font-size: var(--fs-body-sm);
  color: var(--safe);
}

.audio-dot {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid var(--muted);
  flex-shrink: 0;
  box-sizing: border-box;
}

.audio-dot.on {
  border-color: var(--accent);
  background: var(--accent);
  box-shadow: inset 0 0 0 3px var(--bg-elevated);
}

.audio-name {
  flex: 1;
  min-width: 160px;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: break-word;
}

.source-chip {
  flex: none;
}

.audio-upload-row {
  gap: 8px;
}

.audio-upload-row .hint {
  flex: 1;
  min-width: 0;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.muted {
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.progress-text {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  /* r25 T7：进度/报错文案可能很长，不断行会顶出工具栏，允许换行 */
  min-width: 0;
  overflow-wrap: break-word;
}

.step-box :deep(.n-input__textarea-el) {
  /* R41：64px 只够看一行半，中文/日文都要加高；用户还能自己拉。 */
  min-height: 130px;
}

/* R41：标签 +「上传 txt」按钮排一行：标签在左，按钮靠右。 */
.field-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

/* 识别中文 + 上传 txt 两个动作靠右；窄屏会整体换行，不把标签挤扁。 */
.field-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

/* R41：真文件选择器藏起来，用上面的按钮代点。 */
.cue-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.cue-title-group {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.cue-title-group .sec {
  margin-bottom: 0;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.file-input {
  display: none;
}

/* R41：读入提示。 */
.file-note {
  margin: 2px 0 0;
  color: var(--faint);
  font-size: var(--fs-body-sm);
}

/* R41：第 1 步的空态只是「还没做前一步」，不该占掉半屏。
   全局 .empty-state 是 190px 高 + 48px 内边距、竖排居中，这里压成一行：
   文案在左、按钮在右，高度由内容决定。 */
.step-box .empty-state {
  min-height: 0;
  padding: 14px 16px;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  text-align: left;
  background: var(--accent-softer);
  border-radius: var(--radius-md);
}

.step-box .empty-state .muted {
  margin: 0;
}

.cue-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.cue-actions-top {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cue-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.cue-legend span {
  white-space: nowrap;
}

.conf-chip {
  font-weight: 600;
  white-space: nowrap;
}

/* 第 3 阶段：耳检清单——和 cue 列表同款的窄行，时间用等宽字体。 */
.ear-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.ear-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 4px 6px;
  border-radius: var(--radius-sm);
  font-size: var(--fs-body-sm);
  flex-wrap: wrap;
}

.ear-time {
  font-family: var(--font-mono);
  color: var(--muted);
  flex: none;
}

.ear-text {
  flex: 1;
  min-width: 0;
  overflow-wrap: break-word;
}

.cue-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border-radius: var(--radius-sm);
}

.cue-row.active {
  background: var(--bg-soft);
}

.time-input {
  width: 64px;
  flex: none;
}

.time-input :deep(.n-input__input-el) {
  text-align: center;
  font-family: var(--font-mono);
  font-size: var(--fs-body-sm);
}

.cue-text {
  flex: 1;
  min-width: 0;
}

.dash {
  color: var(--muted);
}

@media (max-width: 1180px) {
  .cue-row {
    flex-wrap: wrap;
  }

  .cue-text {
    flex: 1 1 100%;
  }
}
</style>
