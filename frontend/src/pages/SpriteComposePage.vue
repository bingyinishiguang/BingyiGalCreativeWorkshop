<!-- 立绘合成（R4 G4）：独立工具页，对标旧版 forge-tools.js 的单张 + 批量两个 tab。
     主链路：选部件（作品/角色/姿势/表情四级级联）→ 预览合成效果 → 导出 PNG；
     批量：当前姿势下勾表情 → 加入队列 → 开始批量合成（轮询进度）。
     后端只用现成接口（api/sprite.js）：/api/catalog、/api/preview、/api/export、
     /api/expression-preview、/api/custom-batch（POST 开始 + GET 轮询）。
     没接的东西（旧版有、本轮收敛没做）：合成配方/预设的保存与应用
     （后端 /api/composition/group-*|preset-* 已注册，前端零调用——等用户要了再接）；
     批量入库到立绘库（/api/library/batch-save 是另一条线，不在本页）。 -->
<template>
  <div class="sprite-pane page-pane">
    <div class="toolbar">
      <n-tabs class="tabs" v-model:value="tab">
        <n-tab name="single">单张合成</n-tab>
        <n-tab name="batch">批量合成</n-tab>
      </n-tabs>
    </div>
    <p v-if="catalogLoading" class="hint">正在读取素材目录…</p>
    <p v-else-if="catalogError" class="hint error">{{ catalogError }}</p>
    <n-empty v-else-if="!games.length" class="empty-state" description="还没有素材包">
      <template #icon><AppIcon name="image" /></template>
      <template #extra>
        <p class="empty-desc">去素材库“管理→素材包”导入作品ZIP</p>
        <n-button type="primary" @click="goImportPacks">去素材库导入素材包</n-button>
      </template>
    </n-empty>

    <!-- ===== 单张合成 ===== -->
    <template v-if="tab === 'single' && games.length">
      <n-card class="select-panel" :bordered="false" content-style="padding: 14px 16px 16px">
        <div class="select-row single-select-row">
          <label class="field inline"><span>作品</span>
            <n-select :value="single.game" :options="games.map((g) => ({ label: g, value: g }))" @update:value="(v) => onSingleChange('game', v)" />
          </label>
          <label class="field inline"><span>角色</span>
            <n-select :value="single.character" :options="singleCharacters.map((c) => ({ label: c, value: c }))" @update:value="(v) => onSingleChange('character', v)" />
          </label>
          <label class="field inline"><span>姿势</span>
            <n-select :value="single.body" :options="singleBodies.map((b) => ({ label: b, value: b }))" @update:value="(v) => onSingleChange('body', v)" />
          </label>
          <label class="field inline"><span>表情</span>
            <n-select :value="single.face" :options="singleFaces.map((f) => ({ label: f, value: f }))" @update:value="(v) => onSingleChange('face', v)" />
          </label>
          <n-button class="face-picker-btn" :disabled="!singleFaces.length" @click="openFacePicker">
            <template #icon><AppIcon name="grid" /></template>快速浏览表情
          </n-button>
        </div>
      </n-card>

      <div class="single-body">
        <div class="preview-box">
          <img v-if="singleComplete" :src="previewSrc" alt="合成预览" @error="previewFailed = true" @load="previewFailed = false" />
          <p v-else class="muted">这个组合没有表情</p>
          <p v-if="previewFailed" class="error">预览加载失败，换个组合再试</p>
        </div>
        <n-card class="preview-meta" :bordered="false" content-style="display: flex; flex-direction: column; gap: 14px; align-items: stretch; padding: 18px">
          <div class="meta-heading">
            <span class="section-label">已选</span>
            <n-tag class="ready-badge" size="small" round :type="singleComplete ? 'success' : 'default'">{{ singleComplete ? '可导出' : '待完善' }}</n-tag>
          </div>
          <div class="meta-title">{{ single.character }} · {{ single.body }}</div>
          <div class="meta-details">
            <div class="meta-row"><span class="eyebrow">表情</span><span class="meta-value" :title="single.face">{{ single.face }}</span></div>
            <div class="meta-row"><span class="eyebrow">作品</span><span class="meta-value" :title="single.game">{{ single.game }}</span></div>
          </div>
          <n-button type="primary" class="export-btn" :loading="singleExporting" :disabled="!singleComplete || singleExporting" @click="exportSingle">
            <template #icon><AppIcon name="download" /></template>{{ singleExporting ? '正在导出…' : '导出这张PNG' }}
          </n-button>
          <p class="export-help">PNG，保留透明通道</p>
          <div v-if="exportNote" class="export-result">
            <p class="hint" :title="exportPath">{{ exportNote }}</p>
            <n-button v-if="exportDir" size="small" secondary @click="openExportDir(exportDir)">打开所在文件夹</n-button>
          </div>
        </n-card>
      </div>
    </template>

    <!-- ===== 批量合成 ===== -->
    <template v-if="tab === 'batch' && games.length">
      <n-card class="select-panel" :bordered="false" content-style="padding: 14px 16px 16px">
        <div class="select-row batch-select-row">
          <label class="field inline"><span>作品</span>
            <n-select :value="batch.game" :options="games.map((g) => ({ label: g, value: g }))" @update:value="(v) => onBatchChange('game', v)" />
          </label>
          <label class="field inline"><span>角色</span>
            <n-select :value="batch.character" :options="batchCharacters.map((c) => ({ label: c, value: c }))" @update:value="(v) => onBatchChange('character', v)" />
          </label>
          <label class="field inline"><span>姿势</span>
            <n-select :value="batch.body" :options="batchBodies.map((b) => ({ label: b, value: b }))" @update:value="(v) => onBatchChange('body', v)" />
          </label>
          <span class="face-availability">{{ batchFaces.length ? `${batchFaces.length}个表情可选` : '这个姿势没有表情' }}</span>
        </div>
      </n-card>

      <n-card class="batch-tools" :bordered="false" content-style="display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 14px">
        <div class="selection-actions">
          <n-button size="small" :disabled="batchRunning || !batchFaces.length" @click="selectBatchFaces(true)">全选</n-button>
          <n-button size="small" :disabled="batchRunning || !pickedFaces.length" @click="selectBatchFaces(false)">清空本姿势</n-button>
        </div>
        <span class="selection-count" :class="{ active: pickedFaces.length }">本姿势已选<strong>{{ pickedFaces.length }}</strong>个</span>
        <n-button type="primary" size="small" class="batch-run-top-btn" :disabled="batchRunning || !queue.length" @click="startBatchRun">
          {{ batchRunning ? '正在合成…' : `开始批量合成（${queue.length}张）` }}
        </n-button>
      </n-card>

      <template v-if="batchFaces.length">
        <div class="face-grid">
          <div v-for="face in pagedBatchFaces" :key="face" class="face-card" :class="{ picked: pickedSet.has(face) }" @click="toggleFace(face, !pickedSet.has(face))">
            <span class="face-image">
              <img :src="expressionUrl({ ...batch, face }, 'picker')" :alt="face" loading="lazy" decoding="async" @error="onThumbError($event)" />
            </span>
            <n-checkbox class="face-check" :checked="pickedSet.has(face)" @click.stop @update:checked="(v) => toggleFace(face, v)" />
            <span class="face-name">{{ face }}</span>
          </div>
        </div>
        <div v-if="batchPageCount > 1" class="dialog-pager batch-pager">
          <n-button quaternary size="small" :disabled="batchPage <= 1" @click="batchPage--">上一页</n-button>
          <span>{{ batchPage }} / {{ batchPageCount }} · 共{{ batchFaces.length }}个</span>
          <n-button quaternary size="small" :disabled="batchPage >= batchPageCount" @click="batchPage++">下一页</n-button>
        </div>
      </template>
      <p v-else class="hint">这个姿势没有表情，换一个</p>

      <n-card class="queue-block" :bordered="false" content-style="padding: 16px">
        <div class="queue-heading">
          <h3>合成队列</h3>
          <span class="queue-count">{{ queue.length }}张</span>
        </div>
        <p v-if="!queue.length" class="muted queue-empty">勾选上方表情就会自动加入队列</p>
        <ul v-else class="queue-list">
          <li v-for="(item, i) in queue" :key="batchKey(item)" class="queue-row">
            <span class="queue-index" aria-hidden="true">{{ i + 1 }}</span>
            <span class="queue-text" :title="`${item.game} / ${item.character} / ${item.body} / ${item.face}`">{{ item.game }} / {{ item.character }} / {{ item.body }} / {{ item.face }}</span>
            <n-button quaternary size="small" class="queue-remove" :disabled="batchRunning" :aria-label="`移除第${i + 1}项`" title="移除" @click="removeFromQueue(i)"><AppIcon name="x" /></n-button>
          </li>
        </ul>
        <div class="queue-actions">
          <n-button type="primary" class="batch-run-btn" :disabled="batchRunning || !queue.length" @click="startBatchRun">
            {{ batchRunning ? '正在合成…' : `开始批量合成（${queue.length}张）` }}
          </n-button>
          <n-button class="clear-queue-btn" :disabled="batchRunning || !queue.length" @click="clearQueue">清空队列</n-button>
        </div>
        <div v-if="batchRunning || batchJob" class="progress-block">
          <n-progress type="line" :percentage="batchPercent" :show-indicator="false" />
          <p class="muted">{{ batchProgressText }}</p>
        </div>
        <div v-if="batchResult || batchOutput" class="export-result">
          <p v-if="batchResult" class="hint" :class="{ error: batchFailed }">{{ batchResult }}</p>
          <n-button v-if="batchOutput" size="small" secondary @click="openExportDir(batchOutput)">打开输出文件夹</n-button>
        </div>
        <p v-if="batchErrors.length" class="hint error">{{ batchErrors.join('，') }}</p>
      </n-card>
    </template>

    <!-- ===== 快速浏览表情弹窗 ===== -->
    <n-modal v-model:show="facePickerOpen" preset="card" class="face-dialog" title="选择表情" :closable="false" style="width: 720px; max-width: calc(100vw - 40px)">
      <template #header-extra>
        <n-button quaternary size="small" class="dialog-close" aria-label="关闭表情浏览" title="关闭" @click="facePickerOpen = false"><AppIcon name="x" /></n-button>
      </template>
      <p class="dialog-context">{{ single.character }} · {{ single.body }}</p>
      <n-input v-model:value="faceSearch" class="search" placeholder="搜索表情名…" autofocus @update:value="facePage = 1">
        <template #prefix><AppIcon name="search" /></template>
      </n-input>
      <div class="dialog-summary">
        <span>{{ filteredSingleFaces.length }} / {{ singleFaces.length }}个表情 · 每页{{ facePageSize }}个</span>
      </div>
      <div class="face-grid dialog-face-grid">
        <n-button
          v-for="face in pagedSingleFaces"
          :key="face"
          class="face-card"
          :class="{ picked: face === single.face }"
          :aria-pressed="face === single.face"
          @click="pickFace(face)"
        >
          <span class="face-image">
            <img :src="expressionUrl({ ...single, face }, 'picker')" :alt="face" loading="lazy" decoding="async" @error="onThumbError($event)" />
          </span>
          <span class="face-name" :title="face">{{ face }}</span>
        </n-button>
      </div>
      <div v-if="facePageCount > 1" class="dialog-pager">
        <n-button quaternary size="small" class="pager-prev" :disabled="facePage <= 1" @click="facePage--">上一页</n-button>
        <span>{{ facePage }} / {{ facePageCount }}</span>
        <n-button quaternary size="small" class="pager-next" :disabled="facePage >= facePageCount" @click="facePage++">下一页</n-button>
      </div>
      <p v-if="!filteredSingleFaces.length" class="muted">没有叫这个名字的表情</p>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref }from 'vue'
import { NButton, NCard, NCheckbox, NEmpty, NInput, NModal, NProgress, NSelect, NTab, NTabs, NTag }from 'naive-ui'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import { useUiStore }from '../stores/ui.js'
import AppIcon from '../components/AppIcon.vue'
import { openFolder }from '../api/export.js'
import {
  exportFile,
  exportUrl,
  expressionPreviewUrl,
  getBatchJob,
  getCatalog,
  previewUrl,
  startBatch,
}from '../api/sprite.js'
import {
  BATCH_QUEUE_KEY,
  batchIsDone,
  batchKey,
  batchProgressPercent,
  batchQueueAdd,
  batchQueueFromStorage,
  batchQueueRemove,
  batchResultText,
  bodiesOf,
  cascadeSelection,
  charactersOf,
  exportFileName,
  facesOf,
  filterFaces,
  gamesOf,
  isSelectionComplete,
}from '../utils/sprite.js'

const router = useRouter()
const ui = useUiStore()
const tab = ref('single')

// R39：空态不再只是"没素材"的一段说明——素材包为空时给一条能走出去的路，
// 直接把用户送到素材库的「管理 → 素材包」，那边能导作品 ZIP。
// 用 path + query 而不是模板字符串拼 URL，路由表不动（本轮不许改 router）。
function goImportPacks() {
  router.push({ path: '/assets', query: { manage: 'packs' } })
}

const catalog = ref(null)
const catalogLoading = ref(true)
const catalogError = ref('')

const games = computed(() => gamesOf(catalog.value))

// ---- 单张 ----
const single = ref({ game: '', character: '', body: '', face: '' })
const singleCharacters = computed(() => charactersOf(catalog.value, single.value.game))
const singleBodies = computed(() => bodiesOf(catalog.value, single.value.game, single.value.character))
const singleFaces = computed(() => facesOf(catalog.value, single.value.game, single.value.character, single.value.body))
const singleComplete = computed(() => isSelectionComplete(single.value))
const previewNonce = ref(Date.now())
const previewSrc = computed(() => singleComplete.value ? previewUrl(single.value, previewNonce.value) : '')
const previewFailed = ref(false)
const exportHref = computed(() => singleComplete.value ? exportUrl(single.value) : '')
const exportName = computed(() => exportFileName(single.value.character, single.value.face))
const exportNote = ref('')
const exportDir = ref('')
const exportPath = ref('')
const singleExporting = ref(false)

async function openExportDir(dir) {
  if (!dir) return
  try {
    await openFolder(dir)
  }catch (e) {
    ui.showToast(`打开文件夹失败：${humanError(e)}`)
  }
}

async function exportSingle() {
  if (!singleComplete.value || singleExporting.value) return
  singleExporting.value = true
  exportNote.value = ''
  exportDir.value = ''
  exportPath.value = ''
  try {
    //WebView2下<a download>无响应,走/api/export-file直写目录
    const res = await exportFile(single.value)
    exportDir.value = res?.dir || ''
    exportPath.value = res?.path || ''
    exportNote.value = res?.name ? `已导出：${res.name}` : '导出成功'
    ui.showToast(`已导出${res?.name || exportName.value}`)
  }catch (e) {
    const msg = `导出失败：${humanError(e)}`
    exportNote.value = msg
    ui.showToast(msg)
  }finally {
    singleExporting.value = false
  }
}

const facePickerOpen = ref(false)
const faceSearch = ref('')
const facePage = ref(1)
const facePageSize = 18
const filteredSingleFaces = computed(() => filterFaces(singleFaces.value, faceSearch.value))
const facePageCount = computed(() => Math.max(1, Math.ceil(filteredSingleFaces.value.length / facePageSize)))
const pagedSingleFaces = computed(() => {
  const start = (facePage.value - 1) * facePageSize
  return filteredSingleFaces.value.slice(start, start + facePageSize)
})

function openFacePicker() {
  facePage.value = 1
  facePickerOpen.value = true
}

function onSingleChange(key, value) {
  single.value = cascadeSelection(catalog.value, { ...single.value, [key]: value })
  if (key !== 'face') {
    faceSearch.value = ''
    facePage.value = 1
    schedulePreload(single.value, singleFaces.value)
  }
  previewNonce.value = Date.now()
  previewFailed.value = false
}

function pickFace(face) {
  onSingleChange('face', face)
  facePickerOpen.value = false
  faceSearch.value = ''
  facePage.value = 1
}

// ---- 批量 ----
const batch = ref({ game: '', character: '', body: '' })
const batchCharacters = computed(() => charactersOf(catalog.value, batch.value.game))
const batchBodies = computed(() => bodiesOf(catalog.value, batch.value.game, batch.value.character))
const batchFaces = computed(() => facesOf(catalog.value, batch.value.game, batch.value.character, batch.value.body))
const batchPage = ref(1)
const batchPageSize = 42
const batchPageCount = computed(() => Math.max(1, Math.ceil(batchFaces.value.length / batchPageSize)))
const pagedBatchFaces = computed(() => {
  const start = (batchPage.value - 1) * batchPageSize
  return batchFaces.value.slice(start, start + batchPageSize)
})

const queue = ref([])
//勾选状态直接映射queue,省去"加入队列"步骤且切姿势不丢已选
const pickedSet = computed(() => {
  const { game, character, body } = batch.value
  return new Set(
    queue.value
      .filter((item) => item.game === game && item.character === character && item.body === body)
      .map((item) => item.face),
  )
})
const pickedFaces = computed(() => batchFaces.value.filter((face) => pickedSet.value.has(face)))
const batchRunning = ref(false)
const batchJob = ref(null)
const batchResult = ref('')
const batchFailed = ref(false)
const batchOutput = ref('')
const batchErrors = ref([])
let pollTimer = null

const batchPercent = computed(() => batchProgressPercent(batchJob.value))
const batchProgressText = computed(() => {
  const job = batchJob.value
  if (!job) return ''
  const total = job.total || 0
  return `${job.completed || 0}/${total}张 · ${batchPercent.value}%${job.current ? ` · ${job.current}` : ''}`
})

let preloadToken = 0

function stopPreload() {
  preloadToken += 1
}

function onThumbError(event) {
  const img = event?.target
  if (!img) return
  const tried = Number(img.dataset.retry || '0')
  if (tried >= 2) {
    img.style.display = 'none'
    return
  }
  img.dataset.retry = String(tried + 1)
  const raw = img.getAttribute('src') || ''
  if (!raw) return
  //高并发偶发失败时自动退避重试2次(350ms/900ms)
  setTimeout(() => {
    if (!img.isConnected) return
    const clean = raw.replace(/([?&])retry=\d+/, '')
    const sep = clean.includes('?') ? '&' : '?'
    img.src = `${clean}${sep}retry=${tried + 1}`
  }, tried === 0 ? 350 : 900)
}

function schedulePreload(selection, faces) {
  //单测jsdom环境跳过,避免泄漏定时器
  if (import.meta.env.MODE === 'test' || typeof Image === 'undefined') return
  if (!selection?.game || !selection?.character || !selection?.body || !faces?.length) return
  const token = ++preloadToken
  const list = faces.slice(0, 120)
  let cursor = 0
  //并发=3预热前120张picker小图,避免占满同域6连接池
  const workers = Math.min(3, list.length)
  const pump = () => {
    if (token !== preloadToken || cursor >= list.length) return
    const face = list[cursor++]
    const probe = new Image()
    probe.decoding = 'async'
    probe.onload = probe.onerror = () => {
      if (token === preloadToken) pump()
    }
    probe.src = expressionUrl({ game: selection.game, character: selection.character, body: selection.body, face }, 'picker')
  }
  for (let i = 0; i < workers; i++) pump()
}

function expressionUrl(selection, size = '') {
  return expressionPreviewUrl(selection, size)
}

function onBatchChange(key, value) {
  const next = cascadeSelection(catalog.value, { ...batch.value, [key]: value, face: '' })
  batch.value = { game: next.game, character: next.character, body: next.body }
  batchPage.value = 1
  schedulePreload(batch.value, facesOf(catalog.value, batch.value.game, batch.value.character, batch.value.body))
}

function toggleFace(face, checked) {
  if (batchRunning.value) return
  if (checked) {
    const { queue: next } = batchQueueAdd(queue.value, { ...batch.value }, [face])
    queue.value = next
  }else {
    const { game, character, body } = batch.value
    queue.value = queue.value.filter(
      (item) => !(item.game === game && item.character === character && item.body === body && item.face === face),
    )
  }
  saveQueue()
}

function selectBatchFaces(checked) {
  if (batchRunning.value) return
  if (checked) {
    const { queue: next } = batchQueueAdd(queue.value, { ...batch.value }, batchFaces.value)
    queue.value = next
  }else {
    const { game, character, body } = batch.value
    queue.value = queue.value.filter(
      (item) => !(item.game === game && item.character === character && item.body === body),
    )
  }
  saveQueue()
}

function saveQueue() {
  try {
    sessionStorage.setItem(BATCH_QUEUE_KEY, JSON.stringify(queue.value))
  }catch {
    // 隐私模式等写不进去也不影响合成
  }
}

function removeFromQueue(index) {
  queue.value = batchQueueRemove(queue.value, index)
  saveQueue()
}

function clearQueue() {
  queue.value = []
  saveQueue()
  batchResult.value = '清单已清空'
  batchFailed.value = false
}

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

async function pollBatchJob(id) {
  pollTimer = setTimeout(async () => {
    try {
      const job = await getBatchJob(id)
      batchJob.value = job
      if (batchIsDone(job)) {
        batchRunning.value = false
        batchResult.value = batchResultText(job)
        batchFailed.value = job.state === 'failed'
        batchOutput.value = job.state === 'finished' ? (job.output || '') : ''
        batchErrors.value = job.errors || []
        if (job.state === 'finished') {
          queue.value = []
          saveQueue()
        }
        return
      }
      pollBatchJob(id)
    }catch (error) {
      batchRunning.value = false
      batchResult.value = `查询进度失败：${humanError(error)}`
      batchFailed.value = true
    }
  }, 1500)
}

async function startBatchRun() {
  if (!queue.value.length || batchRunning.value) return
  batchRunning.value = true
  batchResult.value = '正在提交…'
  batchFailed.value = false
  batchOutput.value = ''
  batchErrors.value = []
  batchJob.value = { state: 'running', total: queue.value.length, completed: 0, succeeded: 0, current: '' }
  try {
    const data = await startBatch(queue.value)
    batchResult.value = '批量合成已开始…'
    pollBatchJob(data.id)
  }catch (error) {
    batchRunning.value = false
    batchJob.value = null
    batchResult.value = `启动失败：${humanError(error)}`
    batchFailed.value = true
  }
}

async function loadCatalog() {
  catalogLoading.value = true
  catalogError.value = ''
  try {
    catalog.value = await getCatalog()
    single.value = cascadeSelection(catalog.value, single.value)
    const batchNext = cascadeSelection(catalog.value, { ...batch.value, face: '' })
    batch.value = { game: batchNext.game, character: batchNext.character, body: batchNext.body }
    schedulePreload(single.value, singleFaces.value)
  }catch (error) {
    catalogError.value = `读素材目录失败：${humanError(error)}`
  }finally {
    catalogLoading.value = false
  }
}

onMounted(() => {
  queue.value = batchQueueFromStorage(sessionStorage.getItem(BATCH_QUEUE_KEY))
  loadCatalog()
})

onUnmounted(() => {
  stopPolling()
  stopPreload()
})
</script>

<style scoped>
/* R35：页面留白交给共用 .page-pane（原来这里 padding: 0，文字直接贴在侧边栏上）；
   这里只管行宽上限 + 居中。 */
.sprite-pane {
  width: 100%;
  max-width: var(--page-max);
  margin: 0 auto;
  gap: 16px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
}

.hint {
  color: var(--muted);
  margin: 0;
  /* r25 T7：批量输出目录是整条 Windows 路径，一个长词不断行会画出框 */
  overflow-wrap: break-word;
}

.export-result {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.hint.error,
.error {
  color: var(--danger);
}

.muted {
  color: var(--muted);
}

.empty-state .n-button {
  margin-top: 2px;
}

/* 选择器行：一块轻面板里放四级级联下拉 + 快速浏览按钮。 */
.select-panel {
  margin: 0;
}

.select-row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
}

.single-select-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr)) auto;
  align-items: end;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  font-size: var(--fs-body-sm);
  color: var(--muted);
}

.field > span {
  padding-left: 2px;
  line-height: 18px;
}

.field .n-select {
  width: 100%;
  min-width: 140px;
  max-width: 240px;
}

.single-select-row .field .n-select {
  min-width: 0;
  max-width: none;
}

.face-picker-btn {
  /* 换组件后的高度跟n-select（32px）对齐，别再用36px顶出一截 */
  height: var(--btn-md);
  color: var(--accent-bright);
}

/* 单张区：左预览 + 右信息卡（<1100px 单列）。 */
.single-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}

.preview-box {
  min-height: 420px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: var(--bg-soft);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-lg);
}

.preview-box img {
  max-width: 100%;
  max-height: 62vh;
  object-fit: contain;
}

.meta-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.section-label {
  color: var(--muted);
  font-size: var(--fs-caption);
  letter-spacing: 0.08em;
}

.meta-title {
  min-width: 0;
  font-size: var(--fs-title);
  font-weight: 600;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.meta-details {
  display: flex;
  flex-direction: column;
}

.meta-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
  min-width: 0;
  padding: 10px 0;
  border-top: 1px solid var(--hairline);
  font-size: var(--fs-body-sm);
  color: var(--muted);
}

.meta-value {
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.export-btn {
  width: 100%;
  height: 32px;
  margin-top: 2px;
}

.export-help {
  margin: -6px 0 0;
  color: var(--faint);
  font-size: var(--fs-caption);
  text-align: center;
}

/* 批量工具条：选择操作、已选数量、入队操作分组。 */
.batch-tools {
  margin: 0;
}

.selection-actions {
  display: flex;
  gap: 6px;
}

.selection-count {
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.selection-count strong {
  color: var(--text);
  font-weight: 600;
}

.selection-count.active strong {
  color: var(--accent-bright);
}

.batch-tools {
  position: sticky;
  top: 0;
  z-index: 10;
  backdrop-filter: blur(10px);
}

.batch-run-top-btn {
  margin-left: auto;
}

.batch-pager {
  margin-top: 4px;
}

.face-availability {
  margin: 0 0 2px auto;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.face-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 12px;
  margin: 0;
}

.face-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;
  padding: 10px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  color: var(--text);
  cursor: pointer;
  transition: transform var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease),
    box-shadow var(--dur-fast) var(--ease);
}

.face-card.n-button {
  height: auto;
}

.face-card .n-button__content {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;
  width: 100%;
}

.face-card:hover {
  transform: translateY(-2px);
  border-color: var(--border);
  box-shadow: var(--shadow-1);
}

/* 选中：主色描边 + 淡底 + 右上角一颗勾，不用 outline（那个硬边框压住缩略图太生硬）。 */
.face-card.picked {
  border-color: var(--accent);
  background: var(--accent-softer);
  box-shadow: 0 0 0 1px var(--accent), 0 6px 18px -10px rgba(105, 184, 239, 0.9);
}

.face-card.picked::after {
  content: '✓';
  position: absolute;
  top: 4px;
  right: 4px;
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--accent);
  color: var(--on-accent);
  font-size: var(--fs-caption);
  font-weight: 600;
  line-height: 1;
}

/* checkbox 只留语义和键盘焦点，选中状态统一由右上角勾表示，避免两个勾叠在一张卡上。 */
.face-check {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: 0;
  opacity: 0;
  pointer-events: none;
  overflow: hidden;
}

.face-card:has(.face-check:focus-visible) {
  outline: 2px dashed var(--accent);
  outline-offset: 2px;
}

.face-image {
  width: 100%;
  aspect-ratio: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.face-image img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}

.face-name {
  max-width: 100%;
  overflow: hidden;
  font-size: var(--fs-caption);
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-block {
  margin-top: 0;
}

.queue-heading {
  display: flex;
  align-items: center;
  gap: 10px;
}

.queue-block h3 {
  margin: 0;
}

.queue-count {
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  color: var(--muted);
  background: rgba(255, 255, 255, 0.035);
  font-size: var(--fs-caption);
}

.queue-empty {
  margin: 14px 0 0;
  padding: 16px;
  border: 1px dashed var(--border-soft);
  border-radius: var(--radius-md);
  text-align: center;
  font-size: var(--fs-body-sm);
}

.queue-list {
  list-style: none;
  margin: 8px 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.queue-row {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr) 28px;
  align-items: center;
  gap: 10px;
  padding: 7px 8px 7px 10px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  font-size: var(--fs-body-sm);
}

.queue-index {
  color: var(--faint);
  font-size: var(--fs-caption);
  text-align: center;
}

.queue-remove {
  width: 28px;
  padding: 0;
  color: var(--faint);
}

.queue-remove:hover:not(:disabled) {
  color: var(--danger);
}

/* 长路径 / 长组合名截断，别把「移除」按钮挤出面板。 */
.queue-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin: 14px 0 4px;
}

.batch-run-btn {
  min-width: 220px;
}

.clear-queue-btn {
  margin-left: auto;
  color: var(--muted);
}

.progress-block {
  margin: 10px 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.dialog-context {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.dialog-close {
  width: var(--btn-md);
  height: var(--btn-md);
  flex-shrink: 0;
  padding: 0;
  color: var(--muted);
}

.face-dialog .search {
  width: 100%;
}

.dialog-summary {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin: 10px 2px 4px;
  color: var(--faint);
  font-size: var(--fs-caption);
}

.dialog-face-grid {
  flex: 1 1 auto;
  min-height: 0;
  max-height: 52vh;
  margin: 4px -4px -4px;
  padding: 4px;
  overflow-y: auto;
  align-content: start;
}

.dialog-pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  flex-shrink: 0;
  padding-top: 10px;
  color: var(--muted);
  font-size: var(--fs-caption);
  font-variant-numeric: tabular-nums;
}

.actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 16px;
}

/* <1100px：单张区改单列，预览在上、信息卡在下。 */
@media (max-width: 1100px) {
  .single-body {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 900px) {
  .single-select-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .face-picker-btn {
    grid-column: 1 / -1;
    justify-self: start;
  }
}

@media (max-width: 560px) {
  .single-select-row {
    grid-template-columns: minmax(0, 1fr);
  }

  .face-picker-btn {
    grid-column: auto;
    width: 100%;
  }

  .face-availability {
    width: 100%;
    margin-left: 0;
  }

  .add-queue-btn,
  .batch-run-btn {
    width: 100%;
    margin-left: 0;
  }

  .clear-queue-btn {
    margin-left: 0;
  }

  .dialog-summary span:last-child {
    display: none;
  }
}
</style>
