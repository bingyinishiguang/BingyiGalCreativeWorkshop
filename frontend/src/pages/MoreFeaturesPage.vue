<!-- 更多功能：语音合成 / 字幕识别 / 表情下载 / 取用精灵，四个独立小工具。 -->
<template>
  <div class="more-features-pane page-pane">
    <div class="tools-head page-head">
      <n-button quaternary size="small" class="back-btn" @click="router.push('/export')"><AppIcon name="chevron-left" />返回创作工坊</n-button>
    </div>
    <div class="tools-grid">
      <n-card class="tool-card" role="button" tabindex="0"
           @click="router.push('/voice-synth')"
           @keydown.enter.prevent="router.push('/voice-synth')"
           @keydown.space.prevent="router.push('/voice-synth')">
        <div class="tool-heading"><span class="tool-icon"><AppIcon name="mic" /></span><h3>语音合成</h3></div>
        <p>按句合成配音，生成后进语音库</p>
        <p class="tool-note" :class="voiceNote.tone">{{ voiceNote.text }}</p>
      </n-card>
      <n-card class="tool-card" role="button" tabindex="0"
           @click="router.push('/subtitle-recognize')"
           @keydown.enter.prevent="router.push('/subtitle-recognize')"
           @keydown.space.prevent="router.push('/subtitle-recognize')">
        <div class="tool-heading"><span class="tool-icon"><AppIcon name="captions" /></span><h3>字幕识别</h3></div>
        <p>识别配音的中文字幕，改完导出SRT</p>
        <p class="tool-note">本地识别，不上传</p>
      </n-card>
      <n-card class="tool-card" role="button" tabindex="0"
           @click="router.push('/douyin-emoji')"
           @keydown.enter.prevent="router.push('/douyin-emoji')"
           @keydown.space.prevent="router.push('/douyin-emoji')">
        <div class="tool-heading"><span class="tool-icon"><AppIcon name="download" /></span><h3>表情下载</h3></div>
        <p>登录抖音，下载收藏的自定义表情</p>
        <p class="tool-note" :class="douyinNote.tone">{{ douyinNote.text }}</p>
      </n-card>
      <n-card class="tool-card" role="button" :tabindex="opening ? -1 : 0" :aria-disabled="opening"
           @click="openPickerCard"
           @keydown.enter.prevent="openPickerCard"
           @keydown.space.prevent="openPickerCard">
        <div class="tool-heading"><span class="tool-icon"><AppIcon name="image" /></span><h3>取用精灵</h3></div>
        <p>打开冰翼取用精灵，挑选立绘素材</p>
        <p class="tool-note" :class="pickerNote.tone">{{ opening ? '正在打开…' : pickerNote.text }}</p>
        <p v-if="pickerError" class="error-text">{{ pickerError }}</p>
      </n-card>
    </div>

  </div>
</template>

<script setup>
import { onMounted, reactive, ref }from 'vue'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import { useUiStore }from '../stores/ui.js'
import AppIcon from '../components/AppIcon.vue'
import { getPickerStatus, openPicker }from '../api/sprite.js'
import { getComponentStatus, getVoices }from '../api/voice.js'
import { getDouyinStatus }from '../api/douyin.js'
import { NButton, NCard }from 'naive-ui'

const router = useRouter()
const ui = useUiStore()

const opening = ref(false)
const pickerError = ref('')

// 卡片最后一行写实时状态，查到什么写什么；没查到（接口失败）就留一句静态说明，不弹错。
const voiceNote = reactive({ text: '本地生成', tone: '' })
const douyinNote = reactive({ text: '只存本机', tone: '' })
const pickerNote = reactive({ text: '独立窗口', tone: '' })

async function showNote(note, fallback, load) {
  try {
    Object.assign(note, await load())
  }catch {
    note.text = fallback
    note.tone = ''
  }
}

onMounted(() => {
  void Promise.allSettled([
    showNote(voiceNote, '本地生成', async () => {
      const [component, catalog] = await Promise.all([getComponentStatus(), getVoices()])
      const count = ((catalog && catalog.items) || []).filter((v) => v.ready).length
      if (!component?.connected) return { text: '组件未连接', tone: 'warn' }
      return count ? { text: `组件已连接 · ${count}个音色`, tone: 'ok' } : { text: '还没有音色', tone: 'warn' }
    }),
    showNote(douyinNote, '只存本机', async () => {
      const status = await getDouyinStatus()
      if (!status?.capability?.ok) return { text: '下载组件不可用', tone: 'warn' }
      if (status.loggedIn) return { text: `已登录：${status.nickname || '抖音账号'}`, tone: 'ok' }
      return { text: '还没登录', tone: 'warn' }
    }),
    showNote(pickerNote, '独立窗口', async () => {
      const status = await getPickerStatus()
      // 后端给的原因带“怎么办”的后半句，卡片上只留前半句，点卡片失败时再看全文。
      return status?.available
        ? { text: '可用', tone: 'ok' }
        : { text: (status?.detail || '').split('。')[0] || '独立窗口', tone: 'warn' }
    }),
  ])
})

async function openPickerCard() {
  if (opening.value) return
  opening.value = true
  pickerError.value = ''
  try {
    await openPicker()
    ui.showToast('冰翼取用精灵已打开')
  }catch (e) {
    // 失败：行内报错，文案就是后端给的中文错（如仅支持 Windows、没装 PySide6）。
    pickerError.value = `打开失败：${humanError(e)}`
  }finally {
    opening.value = false
  }
}
</script>

<style scoped>
/* R35：留白交给共用 .page-pane，这里只管行宽上限 + 居中。 */
.more-features-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  width: 100%;
  max-width: var(--page-max);
  margin: 0 auto;
}

.tools-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.tools-head .page-sub {
  flex: 1;
  min-width: 0;
  margin: 0;
}

.tools-head .back-btn {
  margin-left: auto;
  color: var(--muted);
}

.tools-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 16px;
}

/* 工具卡：整卡可点，高度跟着内容走，同排四张由网格拉齐。 */
.tool-card {
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease), background-color var(--dur-fast) var(--ease);
}

.tool-card :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.tool-card:hover {
  border-color: rgba(105, 184, 239, 0.28);
}

.tool-card:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
  border-color: var(--accent);
}

.tool-card[aria-disabled="true"] {
  cursor: progress;
  opacity: 0.78;
}

.tool-card p {
  text-wrap: pretty;
}

.tool-card h3 {
  font-size: var(--fs-title);
  margin: 0;
}

.tool-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 4px;
}

.tool-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  color: var(--accent-bright);
}

.tool-icon :deep(.app-icon) {
  width: 18px;
  height: 18px;
}

.tool-card p {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  line-height: 1.7;
  margin: 0;
}

/* 状态行固定留出一行半的高度：状态回来前后卡片不跳 */
.tool-card .tool-note {
  color: var(--muted);
  font-size: var(--fs-caption);
  min-height: calc(var(--fs-caption) * 1.5);
}

.tool-card .tool-note.ok {
  color: var(--safe);
}

.tool-card .tool-note.warn {
  color: var(--gold);
}

.error-text {
  color: var(--danger);
  font-size: var(--fs-body-sm);
  margin: 10px 0 0;
  overflow-wrap: break-word;
}
</style>
