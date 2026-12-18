<template>
  <div class="page settings-page">
    <div class="settings-shell">
    <p v-if="loading" class="muted">正在读取设置…</p>
    <p v-else-if="loadError" class="error">{{ loadError }}</p>
    <div v-else class="cards">
      <n-card title="单张保存">
        <n-radio-group v-model:value="form.singleMode" :disabled="resetting || Boolean(pickingDir)">
          <n-space>
            <n-radio value="folder">存到文件夹</n-radio>
            <n-radio value="browser">浏览器下载</n-radio>
          </n-space>
        </n-radio-group>
        <label class="field">单张保存目录
          <span class="dir-row">
            <n-input v-model:value="form.singlePath" placeholder="留空用默认位置" :disabled="resetting || Boolean(pickingDir)" />
            <n-button :disabled="Boolean(pickingDir) || saving || resetting" @click="pickDirectory('single')">{{ pickingDir === 'single' ? '等待选择…' : '选择文件夹' }}</n-button>
            <n-button v-if="pickingDir === 'single'" @click="cancelPick">取消</n-button>
          </span>
        </label>
        <p v-if="pickingDir === 'single'" class="hint">正在等文件夹框…没弹就取消，直接粘路径</p>
        <p v-if="dirError.single" class="error">{{ dirError.single }}</p>
        <p class="hint path-hint"><span class="path-label">生效位置：</span><span class="path-value" :title="form.singlePath || snapshot.defaultSinglePath">{{ form.singlePath || snapshot.defaultSinglePath }}</span></p>
      </n-card>
      <n-card title="批量保存">
        <label class="field">批量保存目录
          <span class="dir-row">
            <n-input v-model:value="form.batchPath" placeholder="留空用默认位置" :disabled="resetting || Boolean(pickingDir)" />
            <n-button :disabled="Boolean(pickingDir) || saving || resetting" @click="pickDirectory('batch')">{{ pickingDir === 'batch' ? '等待选择…' : '选择文件夹' }}</n-button>
            <n-button v-if="pickingDir === 'batch'" @click="cancelPick">取消</n-button>
          </span>
        </label>
        <p v-if="pickingDir === 'batch'" class="hint">正在等文件夹框…没弹就取消，直接粘路径</p>
        <p v-if="dirError.batch" class="error">{{ dirError.batch }}</p>
        <p class="hint path-hint"><span class="path-label">生效位置：</span><span class="path-value" :title="snapshot.effectiveBatchPath">{{ snapshot.effectiveBatchPath }}</span></p>
      </n-card>
      <n-card title="拖出文件夹">
        <label class="field">拖出文件夹
          <span class="dir-row">
            <n-input v-model:value="form.dragPath" placeholder="留空用默认位置" :disabled="resetting || Boolean(pickingDir)" />
            <n-button :disabled="Boolean(pickingDir) || saving || resetting" @click="pickDirectory('drag')">{{ pickingDir === 'drag' ? '等待选择…' : '选择文件夹' }}</n-button>
            <n-button v-if="pickingDir === 'drag'" @click="cancelPick">取消</n-button>
          </span>
        </label>
        <p v-if="pickingDir === 'drag'" class="hint">正在等文件夹框…没弹就取消，直接粘路径</p>
        <p v-if="dirError.drag" class="error">{{ dirError.drag }}</p>
        <p class="hint path-hint"><span class="path-label">生效位置：</span><span class="path-value" :title="snapshot.effectiveDragPath">{{ snapshot.effectiveDragPath }}</span></p>
      </n-card>
      <n-card title="素材目录">
        <p class="hint">换台电脑先把这三处选好，表情包库、素材库、立绘库都从这里读</p>
        <label v-for="row in mediaRows" :key="row.key" class="field">
          <span class="field-head">
            <span>{{ row.label }}</span>
            <span class="media-note" :class="{ bad: !row.exists, ok: row.exists }">{{ row.note }}</span>
          </span>
          <span class="dir-row">
            <n-input v-model:value="mediaForm[row.key]" :placeholder="row.placeholder" :disabled="Boolean(mediaBusy)" @change="saveMediaPaths()" />
            <n-button :disabled="Boolean(mediaBusy) || mediaSaving" @click="pickMedia(row.key)">{{ mediaBusy === row.key ? '等待选择…' : '选择文件夹' }}</n-button>
            <n-button v-if="mediaBusy === row.key" @click="cancelMediaPick">取消</n-button>
          </span>
        </label>
        <p v-if="mediaMessage" class="media-message" :class="{ ok: mediaMessageOk }" role="status" aria-live="polite">{{ mediaMessage }}</p>
      </n-card>
      <n-card title="AI模型">
        <p class="hint">需带识图能力，密钥只存在这台电脑</p>
        <label class="field">常用模型
          <n-select class="ai-preset-select" aria-label="常用模型" :options="aiPresetOptions" placeholder="选一个常用模型，自动填好地址与模型名" @update:value="applyAiPreset" />
        </label>
        <div class="ai-form-grid">
          <label class="field">名字<n-input v-model:value="aiForm.name" :maxlength="100" placeholder="如：豆包视觉" /></label>
          <label class="field">模型名<n-input v-model:value="aiForm.model" :maxlength="120" placeholder="服务商给的模型名" /></label>
        </div>
        <label class="field">接口地址<n-input v-model:value="aiForm.baseUrl" :maxlength="500" placeholder="如：https://服务商地址/v1" /></label>
        <label class="field">API Key<n-input v-model:value="aiForm.apiKey" type="password" autocomplete="off" :maxlength="1000" :placeholder="aiForm.hasKey ? '已保存，留空不改' : '服务商给的密钥'" /></label>
        <!-- 已存的模型是「载入来改」的入口，跟上面「填新模型」的流程分开（R44）：
             它不再夹在常用模型和表单中间打断新建流程，收在表单末尾、按钮上方。 -->
        <label v-if="aiModels.length" class="field ai-saved-row">已存模型
          <n-select :value="aiEditingId" class="ai-model-select" aria-label="已存模型" :options="aiModelOptions" placeholder="选一条载入修改" @update:value="selectAiModel" />
        </label>
        <div class="ai-actions">
          <n-button type="primary" :disabled="aiSaving || aiTesting" @click="saveAiModel">{{ aiSaving ? '保存中…' : '保存模型' }}</n-button>
          <n-button :disabled="aiSaving || aiTesting" @click="testAiModel">{{ aiTesting ? '正在连接…' : '测试连接' }}</n-button>
          <span v-if="aiMessage" class="ai-message" :class="{ ok: aiMessageOk }" role="status" aria-live="polite">{{ aiMessage }}</span>
        </div>
      </n-card>
    </div>
    <!-- 底部不再有“保存设置”（R45）：目录四项改完就自动落盘，这里只留恢复默认和一句状态。
         人的习惯是“设置里填完就是生效”，多一步保存只会让人填了白填。 -->
    <div class="actions">
      <span v-if="message" class="save-message" :class="messageOk ? 'ok' : 'error'" role="status" aria-live="polite">{{ message }}</span>
      <n-button class="reset-btn" :disabled="saving || resetting || Boolean(pickingDir)" @click="showResetConfirm = true">恢复默认</n-button>
    </div>
    </div>
  </div>

  <ConfirmDialog
    v-if="showResetConfirm"
    title="恢复默认设置？"
    message="保存位置恢复成默认（单张存文件夹，其余留空用默认位置）。"
    confirm-text="恢复默认"
    @confirm="doResetDefaults"
    @cancel="showResetConfirm = null"
  />
</template>

<script setup>
import { computed, ref, reactive, onMounted, onBeforeUnmount, watch }from 'vue'
import { humanError }from '../utils/humanError.js'
import { getSettings, saveSettings, DEFAULT_SETTINGS, chooseFolder }from '../api/settings.js'
import { getAssistantSettings, saveAssistantSettings }from '../api/assistant.js'
import { getMediaPaths, saveMediaPaths as postMediaPaths, chooseMediaPath }from '../api/mediaPaths.js'
import { emojiAiTest }from '../api/emojiAi.js'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { NButton, NCard, NInput, NRadio, NRadioGroup, NSelect, NSpace }from 'naive-ui'

const loading = ref(true)
const loadError = ref('')
const saving = ref(false)
const message = ref('')
const messageOk = ref(true)
const snapshot = ref({})
const form = reactive({ singleMode: 'folder', singlePath: '', batchPath: '', dragPath: '' })

// 选文件夹（r27）：正在等系统文件夹框的目标（single | batch | drag），
// pickController 是等框时的取消控制器，pickCancelled 记是不是用户自己点的取消。
const pickingDir = ref('')
const pickController = ref(null)
const pickCancelled = ref(false)
// 选框里挑了新目录：等 pickingDir 清掉后立刻落盘一次。
let pendingImmediateSave = false
const dirError = reactive({ single: '', batch: '', drag: '' })

// 恢复默认（B3，r11）：先弹确认再存，不静默清空；只存保存位置四项。
const showResetConfirm = ref(false)
const resetting = ref(false)

// 改完就生效（R45）：目录四项不再等底部「保存设置」那一按。
// 打字停手 400ms 落盘，输入框失焦、选完文件夹、切单选都立刻存；
// 程序自己回填（首次读取、恢复默认）时用 hydrating 挡住，免得白存一遍。
const hydrating = ref(true)
let autoSaveTimer = null
// 上次落盘的快照，内容没变就不重复写盘（也让测试里残留的定时器不会乱发请求）。
let lastSaved = ''

// ---------- 素材目录（12-04：三处写死在开发机上的路径改成能设） ----------
// 存后端 工作数据/素材目录.json；没设时后端仍用原位置，换电脑才会失效。
const MEDIA_META = {
  emojiLibrary: { label: '表情包库', placeholder: '放表情包的目录（比如emoji-download）' },
  assets: { label: '素材库', placeholder: '背景、道具、音乐、音效的根目录' },
  cast: { label: '立绘库', placeholder: '放人物立绘的根目录' },
}
const mediaForm = reactive({ emojiLibrary: '', assets: '', cast: '' })
const mediaSnapshot = ref({ paths: {} })
const mediaSaving = ref(false)
const mediaMessage = ref('')
const mediaMessageOk = ref(true)
// 正在等目录框的那一项（emojiLibrary | assets | cast），空串表示没在等。
const mediaBusy = ref('')
const mediaController = ref(null)
const mediaCancelled = ref(false)

const mediaRows = computed(() => Object.keys(MEDIA_META).map((key) => {
  const state = mediaSnapshot.value?.paths?.[key] || {}
  return {
    key,
    label: MEDIA_META[key].label,
    placeholder: MEDIA_META[key].placeholder,
    exists: Boolean(state.exists),
    note: !state.exists
      ? '这个目录不在了，重选一下'
      : state.value
        ? '已设好'
        : `现在用原位置：${state.effective}`,
  }
}))

async function loadMediaPaths() {
  try {
    const data = await getMediaPaths()
    mediaSnapshot.value = data
    for (const key of Object.keys(MEDIA_META)) mediaForm[key] = data?.paths?.[key]?.value || ''
  }catch (error) {
    mediaMessageOk.value = false
    mediaMessage.value = `素材目录读取失败：${humanError(error)}`
  }
}

// 三项一起存：后端只校验非空的那些，空串就是回到原位置。
async function saveMediaPaths() {
  if (mediaSaving.value || mediaBusy.value) return
  mediaSaving.value = true
  try {
    const data = await postMediaPaths({ ...mediaForm })
    mediaSnapshot.value = data
    for (const key of Object.keys(MEDIA_META)) mediaForm[key] = data?.paths?.[key]?.value || ''
    mediaMessageOk.value = true
    mediaMessage.value = '已保存'
  }catch (error) {
    mediaMessageOk.value = false
    mediaMessage.value = humanError(error)
  }finally {
    mediaSaving.value = false
  }
}

async function pickMedia(key) {
  if (mediaBusy.value || mediaSaving.value || resetting.value) return
  mediaMessage.value = ''
  mediaCancelled.value = false
  mediaBusy.value = key
  const controller = new AbortController()
  mediaController.value = controller
  const timer = setTimeout(() => controller.abort(), 120000)
  try {
    const state = mediaSnapshot.value?.paths?.[key] || {}
    const initial = state.exists ? state.effective : ''
    const data = await chooseMediaPath(key, `选择${MEDIA_META[key].label}目录`, initial, controller.signal)
    if (data?.path) {
      mediaForm[key] = data.path
      mediaBusy.value = ''
      await saveMediaPaths()
    }
  }catch (error) {
    if (mediaCancelled.value) {
      // 用户自己点的取消，不报错。
    }else if (error?.name === 'AbortError') {
      mediaMessageOk.value = false
      mediaMessage.value = '文件夹框没弹出来，直接把路径粘到输入框'
    }else {
      mediaMessageOk.value = false
      mediaMessage.value = humanError(error)
    }
  }finally {
    clearTimeout(timer)
    mediaController.value = null
    mediaBusy.value = ''
  }
}

function cancelMediaPick() {
  mediaCancelled.value = true
  mediaController.value?.abort()
}

// ---------- AI 接口（r43：从导出页弹窗整块搬进设置页） ----------
// 模型列表、表单、保存和测试连接都在这张卡里自己闭环，
// 只碰 SubtitleAssistant/settings.json，跟上面的保存位置四项互不干扰。
const aiModels = ref([])
const aiEditingId = ref('')
const aiForm = ref({ name: '', baseUrl: '', model: '', apiKey: '', hasKey: false })
const aiSaving = ref(false)
const aiTesting = ref(false)
const aiMessage = ref('')
const aiMessageOk = ref(false)
const aiModelOptions = computed(() => [
  ...aiModels.value.map((model) => ({ label: model.name, value: model.id })),
  { label: '新模型', value: '' },
])

// 常用视觉模型预设：接口地址和模型名都填好，用户只需要拿自己的API Key。
const AI_PRESETS = [
  { label: 'Kimi K3.1 Pro（月之暗面）', name: 'Kimi K3.1 Pro', baseUrl: 'https://api.moonshot.cn/v1', model: 'kimi-k3.1-pro' },
  { label: 'Kimi K3（月之暗面）', name: 'Kimi K3', baseUrl: 'https://api.moonshot.cn/v1', model: 'kimi-k3' },
  { label: 'GLM-4.6V（智谱）', name: 'GLM-4.6V', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4.6v' },
  { label: 'GLM-4V-Plus（智谱）', name: 'GLM-4V-Plus', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4v-plus' },
  { label: 'DeepSeek V4 Flash', name: 'DeepSeek V4 Flash', baseUrl: 'https://api.deepseek.com/v1', model: 'deepseek-v4-flash' },
]
const aiPresetOptions = AI_PRESETS.map((preset) => ({ label: preset.label, value: preset.label }))

function applyAiPreset(label) {
  const preset = AI_PRESETS.find((item) => item.label === label)
  if (!preset) return
  // 带着旧密钥切到别家服务商没意义，当成新模型填，密钥让用户重新给。
  if (aiForm.value.hasKey) {
    aiEditingId.value = ''
    aiForm.value.hasKey = false
    aiForm.value.apiKey = ''
  }
  aiForm.value.name = preset.name
  aiForm.value.baseUrl = preset.baseUrl
  aiForm.value.model = preset.model
  aiMessage.value = ''
}

async function loadAiModels() {
  try {
    const settings = await getAssistantSettings()
    aiModels.value = Array.isArray(settings?.models) ? settings.models : []
    selectAiModel(settings?.activeModelId || aiModels.value[0]?.id || '')
  }catch (e) {
    aiModels.value = []
    selectAiModel('')
    aiMessageOk.value = false
    aiMessage.value = `模型配置读取失败：${humanError(e)}`
  }
}

function selectAiModel(id) {
  aiEditingId.value = id
  const model = aiModels.value.find((item) => item.id === id) || null
  aiForm.value = {
    name: model?.name || '',
    baseUrl: model?.baseUrl || '',
    model: model?.model || '',
    apiKey: '',
    hasKey: Boolean(model?.hasApiKey),
  }
  aiMessage.value = ''
}

async function saveAiModel() {
  const form = aiForm.value
  const baseUrl = form.baseUrl.trim()
  const model = form.model.trim()
  if (!baseUrl || !model) {
    aiMessageOk.value = false
    aiMessage.value = '填上接口地址和模型名'
    return false
  }
  if (!/^https?:\/\/[^\s/$.?#].[^\s]*$/i.test(baseUrl)) {
    aiMessageOk.value = false
    aiMessage.value = '接口地址要以http://或https://开头'
    return false
  }
  aiSaving.value = true
  try {
    const id = aiEditingId.value || `m${Date.now().toString(36)}`
    const entry = { id, name: form.name.trim() || model, baseUrl, model, apiKey: form.apiKey.trim() }
    const saved = await saveAssistantSettings({ models: [...aiModels.value.filter((item) => item.id !== id), entry], activeModelId: id })
    aiModels.value = Array.isArray(saved?.models) ? saved.models : [entry]
    selectAiModel(id)
    aiMessageOk.value = true
    aiMessage.value = '模型已保存'
    return true
  }catch (e) {
    aiMessageOk.value = false
    aiMessage.value = humanError(e)
    return false
  }finally {
    aiSaving.value = false
  }
}

async function testAiModel() {
  if (!(await saveAiModel())) return
  aiTesting.value = true
  aiMessage.value = '正在连接…'
  try {
    const probe = await emojiAiTest()
    aiMessageOk.value = probe.vision
    aiMessage.value = probe.message
  }catch (e) {
    aiMessageOk.value = false
    aiMessage.value = humanError(e)
  }finally {
    aiTesting.value = false
  }
}

onMounted(async () => {
  try {
    const data = await getSettings()
    snapshot.value = data
    applySnapshotToForm(data)
  }catch (error) {
    loadError.value = humanError(error)
  }finally {
    loading.value = false
    // 读回来的值就是基线：从这里开始，任何改动都算用户的，改完自己存。
    lastSaved = formKey()
    hydrating.value = false
  }
  await loadAiModels()
  await loadMediaPaths()
})

// 目录四项的指纹：内容没变就不写盘。
function formKey() {
  return JSON.stringify([form.singleMode, form.singlePath, form.batchPath, form.dragPath])
}

// 打字中途不要每敲一个字就写一次盘，停手 400ms 再存。
function scheduleSave(delay = 400) {
  if (hydrating.value || resetting.value || pickingDir.value) return
  if (autoSaveTimer) clearTimeout(autoSaveTimer)
  autoSaveTimer = setTimeout(() => {
    autoSaveTimer = null
    flushSave()
  }, delay)
}

// 立刻存（选完文件夹、输入框失焦、离开页面时用）。
async function flushSave() {
  if (hydrating.value || resetting.value || pickingDir.value) return
  if (formKey() === lastSaved) return
  if (autoSaveTimer) {
    clearTimeout(autoSaveTimer)
    autoSaveTimer = null
  }
  saving.value = true
  try {
    const data = await saveSettings({ ...form })
    snapshot.value = data
    lastSaved = formKey()
    messageOk.value = true
    message.value = data.movedDragFiles && data.movedDragFiles !== '0'
      ? `已保存，移动了${data.movedDragFiles}个拖出文件`
      : '已保存'
  }catch (error) {
    messageOk.value = false
    message.value = humanError(error)
  }finally {
    saving.value = false
  }
}

watch(() => [form.singleMode, form.singlePath, form.batchPath, form.dragPath], () => scheduleSave())

onBeforeUnmount(() => {
  // 页面切走了就别让改动跟着一起走：没落盘的当场补存一次（不等结果）。
  if (autoSaveTimer) {
    clearTimeout(autoSaveTimer)
    autoSaveTimer = null
  }
  flushSave()
})

// 选文件夹（r27）：调后端 /api/settings/choose-folder 弹系统原生目录框。
// 框在服务端弹——服务是脱机起的就弹不出来，前端等 120 秒就停下来给提示，
// 中途也能点“取消”不等了；两种情况都不要静默挂起。选了就填进输入框并当场存
//（R45：改完就生效，不再等底部那个按钮）。框里点了取消（path 为空）就当没这回事。
async function pickDirectory(target) {
  if (pickingDir.value || saving.value || resetting.value) return
  dirError[target] = ''
  pickCancelled.value = false
  pickingDir.value = target
  const controller = new AbortController()
  pickController.value = controller
  const timer = setTimeout(() => controller.abort(), 120000)
  try {
    const initial = target === 'single'
      ? (form.singlePath || snapshot.value.defaultSinglePath || '')
      : target === 'batch'
        ? (form.batchPath || snapshot.value.effectiveBatchPath || '')
        : (form.dragPath || snapshot.value.effectiveDragPath || '')
    const data = await chooseFolder(target, initial, controller.signal)
    if (data?.path) {
      if (target === 'single') form.singlePath = data.path
      else if (target === 'batch') form.batchPath = data.path
      else form.dragPath = data.path
      // 挑完就生效：帧末再存，等 pickingDir 清掉（否则 flushSave 会被自己挡掉）。
      pendingImmediateSave = true
    }
  }catch (error) {
    if (pickCancelled.value) {
      // 用户自己点的取消，不报错。
    }else if (error?.name === 'AbortError') {
      dirError[target] = '文件夹框没弹出来。直接把路径粘到输入框'
    }else {
      dirError[target] = humanError(error)
    }
  }finally {
    clearTimeout(timer)
    pickController.value = null
    pickingDir.value = ''
    if (pendingImmediateSave) {
      pendingImmediateSave = false
      flushSave()
    }
  }
}

function cancelPick() {
  pickCancelled.value = true
  pickController.value?.abort()
}

function applySnapshotToForm(data) {
  form.singleMode = data.singleMode || 'folder'
  form.singlePath = data.singlePath || ''
  form.batchPath = data.batchPath || ''
  form.dragPath = data.dragPath || ''
}

async function doResetDefaults() {
  if (saving.value || resetting.value || pickingDir.value) return
  showResetConfirm.value = false
  resetting.value = true
  message.value = ''
  try {
    const data = await saveSettings({ ...DEFAULT_SETTINGS })
    snapshot.value = data
    applySnapshotToForm(data)
    // 默认值就是新基线，别再让自动保存把同一份内容重写一遍。
    lastSaved = formKey()
    messageOk.value = true
    message.value = '已恢复默认'
  }catch (error) {
    messageOk.value = false
    message.value = humanError(error)
  }finally {
    resetting.value = false
  }
}
</script>

<style scoped>
.settings-shell {
  width: 100%;
  max-width: 820px;
}

.sub {
  color: var(--muted);
  font-size: var(--fs-body);
  margin: 0 0 16px;
}

.muted {
  color: var(--muted);
}

.error {
  color: var(--danger);
}

.ok {
  color: var(--safe);
}

.cards {
  display: grid;
  /* 一行一个（R39）：单列上下读，宽度吃满内容区。 */
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

/* 网格子项默认 min-width:auto 会顶出卡片；长路径、长说明都要在卡内换行（r24 教训）。 */
.cards :deep(.n-card) {
  min-width: 0;
}

.cards :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.field-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

/* 目录输入框 + 选择文件夹按钮同一行（r27）：输入框占满剩余宽度，长路径不顶出卡片。 */
.dir-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.dir-row :deep(.n-input) {
  flex: 1;
  min-width: 0;
}

.hint {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  margin: 0;
  /* 长路径（生效位置那行）要在卡内断行，不能顶出卡片（r24 教训）。 */
  overflow-wrap: break-word;
}

.path-hint {
  display: flex;
  align-items: baseline;
  gap: 2px;
  min-width: 0;
  font-size: var(--fs-body-sm);
}

.path-label {
  flex-shrink: 0;
  color: var(--faint);
}

.path-value {
  min-width: 0;
  overflow-wrap: anywhere;
}

/* 素材目录卡（12-04）：状态收进标签行右侧，不占输入框下方独立一行。 */
.media-note {
  color: var(--muted);
  font-size: var(--fs-caption);
  overflow-wrap: anywhere;
}

.media-note.ok {
  color: var(--safe);
}

.media-note.bad {
  color: var(--danger);
}

.media-message {
  margin: 0;
  font-size: var(--fs-body-sm);
  color: var(--danger);
}

.media-message.ok {
  color: var(--safe);
}

/* AI接口卡（r43，从导出页弹窗搬来）：名字/模型名两列，其余一行一个。 */
.ai-form-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}

.ai-form-grid .field,
.ai-model-select {
  min-width: 0;
}

/* 已存的模型行（R44）：跟上面「填新模型」的表单隔开一条发丝线，别再混成一坨。 */
.ai-saved-row {
  border-top: 1px solid var(--border-soft);
  padding-top: 10px;
  margin-top: 2px;
}

.ai-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.ai-message {
  color: var(--danger);
  font-size: var(--fs-caption);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.ai-message.ok {
  color: var(--safe);
}

.actions {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  margin-top: 12px;
  padding: 4px 0;
}

.save-message {
  min-width: 0;
  margin-right: auto;
  font-size: var(--fs-body-sm);
  overflow-wrap: anywhere;
}

@media (max-width: 520px) {
  .dir-row :deep(.n-input) {
    flex-basis: 100%;
  }

  .ai-form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .dir-row :deep(.n-button) {
    margin-left: auto;
  }
}
</style>
