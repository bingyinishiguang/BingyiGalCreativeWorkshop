<template>
  <div class="emoji-export page-pane">
    <audio ref="previewAudioEl" preload="auto" style="display: none" />
    <header class="export-head">
      <div class="export-headline">
        <div class="export-title">
          <div class="draft-type-row">
            <label class="draft-type-field">
              <span>草稿类型</span>
              <n-select v-model:value="draftType" class="draft-type-select" aria-label="草稿类型" :disabled="busy || exporting" :options="draftTypes.map((type) => ({ label: type.label, value: type.id }))" />
            </label>
            <span class="draft-type-note">{{ draftTypeConfig.note }}</span>
          </div>
        </div>
        <span class="export-state">
          {{ rows.length ? `${readyVoiceCount}/${rows.length}段配音 · ${readyImageCount}/${rows.length}段选图` : '等待故事' }}
        </span>
      </div>
      <div class="head-actions">
        <n-button type="primary" :disabled="busy || exporting || !rows.length || storyDirty || storyOverflow > 0" @click="exportDraft">
          <template #icon><AppIcon name="download" /></template>{{ exporting ? '正在生成…' : '生成剪映草稿' }}
        </n-button>
      </div>
    </header>

    <input ref="audioFileInput" type="file" data-role="row-audio" class="visually-hidden" accept=".wav,.mp3,.m4a,.aac,.flac,.ogg,.wma,.opus,.aiff,.aif,.mp4,.mov" @change="onAudioFile" />
    <input ref="batchAudioInput" type="file" data-role="batch-audio" multiple class="visually-hidden" accept=".wav,.mp3,.m4a,.aac,.flac,.ogg,.wma,.opus,.aiff,.aif,.mp4,.mov" @change="onBatchAudio" />
    <input ref="wholeAudioInput" type="file" data-role="whole-audio" class="visually-hidden" accept=".wav,.mp3,.m4a,.aac,.flac,.ogg,.wma,.opus,.aiff,.aif,.mp4,.mov" @change="onWholeAudioFile" />
    <input ref="storyFileInput" type="file" data-role="story-file" class="visually-hidden" accept=".txt,.docx" @change="onStoryFile" />

    <div class="work-grid">
      <aside class="content-column">
        <section class="story-card panel-section">
          <div class="section-head">
            <div class="section-title">
              <div>
                <h2>故事文本</h2>
                <span class="hint">每行一段</span>
              </div>
            </div>
            <n-button quaternary size="small" :disabled="busy || exporting" @click="pickStoryFile">上传稿子</n-button>
            <n-button size="small" :disabled="!storyText.trim() || busy || exporting" @click="splitStory">拆成段落</n-button>
            <n-button v-if="!rows.length" quaternary size="small" :disabled="busy || exporting" @click="pickWholeAudio('transcribe')">配音转稿</n-button>
          </div>
          <n-input v-model:value="storyText" type="textarea" :rows="7" :maxlength="30000" :disabled="busy || exporting" placeholder="粘故事进来，按句自动切段" />
          <div class="story-foot">
            <span>{{ storySplitCount }}段 · {{ storyText.length }}/30000字</span>
            <span v-if="storyOverflow > 0" class="dirty-hint">
              最多{{ MAX_STORY_ROWS }}段，按句会拆成{{ storyOverflow }}段，多出{{ storyOverflow - MAX_STORY_ROWS }}段要删掉
            </span>
            <span v-else-if="storyDirty" class="dirty-hint">文字改了，先点“拆成段落”</span>
            <span v-else>{{ rows.length ? `${rows.length}段已拆分` : '拆段后再配音配图' }}</span>
          </div>
        </section>

        <section v-if="rows.length" class="rows-card panel-section">
          <div class="section-head">
            <div class="section-title">
              <div>
                <h2>段落</h2>
                <span class="hint">先配音，再对齐字幕</span>
              </div>
            </div>
            <div class="section-actions">
              <n-tag size="small">{{ readyVoiceCount }}/{{ rows.length }}段已配音</n-tag>
              <n-button v-if="wholeStale" type="primary" size="small" :disabled="busy || exporting || storyDirty" @click="realignWhole">
                {{ busy ? progress : '重新对齐整篇配音' }}
              </n-button>
              <n-button v-else type="primary" size="small" :disabled="busy || exporting || storyDirty || Boolean(wholeAudioId)" @click="prepareAll">
                {{ wholeAudioId ? '整篇配音已就位' : busy ? progress : '生成配音并对齐' }}
              </n-button>
            </div>
          </div>
          <div class="voice-picker-bar">
            <label class="voice-picker-field">
              <span>音色</span>
              <n-select v-model:value="voiceEngine" size="small" :options="voiceEngineOptions" :disabled="busy || exporting" />
            </label>
            <label v-if="isEdgeVoice" class="voice-picker-field rate-field">
              <span>语速</span>
              <n-select v-model:value="edgeRate" size="small" :options="edgeRateOptions" :disabled="busy || exporting" />
            </label>
            <small v-if="isEdgeVoice" class="voice-picker-hint">需联网，文字会发往微软合成</small>
          </div>
          <div class="story-rows">
            <article v-for="(row, index) in rows" :key="row.id" class="story-row" :class="{ selected: selectedIndex === index }" @click="selectedIndex = index">
              <span class="row-number">{{ index + 1 }}</span>
              <n-input v-model:value="row.text" type="textarea" :rows="2" :bordered="false" class="row-text" :aria-label="`第${index + 1}段文字`" :disabled="busy || exporting" @focus="rememberRowText(index)" @change="onRowTextChange(index)" />
              <div class="row-status">
                <span :class="hasVoice(row) ? 'done' : 'todo'">{{ voiceLabel(row) }}</span>
                <span :class="row.cues.length ? 'done' : 'todo'">{{ row.cues.length ? `${row.cues.length}条字幕` : wholeStale ? '待对齐' : '未对齐' }}</span>
                <audio v-if="hasVoice(row) && !wholeAudioId" :src="voiceUrl(row)" controls preload="none" @click.stop></audio>
                <div v-if="rowToolsOpen" class="row-actions">
                  <n-button quaternary size="small" :disabled="busy || exporting || storyDirty" @click.stop="importAudioFor(index)">{{ hasVoice(row) ? '替换音频' : '导入音频' }}</n-button>
                  <n-button quaternary size="small" :disabled="busy || exporting || storyDirty" @click.stop="prepareOne(index)">{{ row.cues.length ? '重新对齐' : hasVoice(row) ? '对齐字幕' : '生成这段' }}</n-button>
                </div>
              </div>
            </article>
          </div>
        </section>

        <n-empty v-else class="panel-empty empty-guide" size="small" description="还没有段落" />
      </aside>

      <main class="stage-column">
        <section class="preview-card panel-section">
          <div class="preview-head">
            <div class="preview-title">
              <h2>画面预览</h2>
              <span class="hint">{{ previewHeadLabel }}</span>
            </div>
            <div class="preview-actions">
              <n-button size="small" :disabled="!playable" @click="stepSegment(-1)">上一段</n-button>
              <n-button type="primary" size="small" :disabled="!playable" @click="togglePlay">{{ playing ? '暂停' : '播放' }}</n-button>
              <n-button size="small" :disabled="!playable" @click="stepSegment(1)">下一段</n-button>
              <span class="play-clock">{{ playClockLabel }}</span>
            </div>
          </div>
          <div class="video-preview">
            <img v-if="previewImage" :src="previewImage.url" :alt="previewImage.name" />
            <div v-else class="preview-placeholder">
              <AppIcon name="image" />
              <span>拆段后显示画面</span>
            </div>
            <p v-if="showPlayCaption && playCueText" class="play-caption" :style="{ fontSize: `${14 + subtitleSize}px` }">{{ playCueText }}</p>
            <p v-else-if="!showPlayCaption && currentRow && !currentRow.cues.length" :style="{ fontSize: `${12 + subtitleSize}px` }">{{ currentRow.text }}</p>
            <div v-if="!showPlayCaption && currentRow?.cues?.length" class="cue-preview" data-role="cue-preview">
              <span v-for="(cue, index) in currentRow.cues" :key="index" class="cue-line">
                <i>{{ cue.start.toFixed(1) }}</i>{{ cue.text }}
              </span>
            </div>
          </div>
          <div class="play-bar" :class="{ ready: playable }" :title="playable ? '点进度条跳到那个位置' : '先把配音弄好才能播'" @click="seekAt">
            <span :style="{ width: `${playProgress}%` }"></span>
          </div>
          <div class="preview-meta">
            <span>1920×1080</span>
            <span>16:9</span>
            <span>{{ draftTypeConfig.label }}</span>
          </div>
        </section>

        <section class="timeline-card panel-section">
          <div class="timeline-head">
            <div>
              <h2>时间轴</h2>
              <span class="hint">各轨道独立，细剪去剪映里做</span>
            </div>
            <n-tag size="small">{{ rows.length ? `${totalDurationLabel} · ${rows.length}段` : '等待故事' }}</n-tag>
          </div>
          <div class="timeline-ruler">
            <span>00:00</span>
            <span>{{ totalDurationLabel }}</span>
          </div>
          <div class="draft-map">
            <div class="draft-track">
              <span class="track-name">背景</span>
              <div class="track-rail" :class="{ dense: rows.length > 60 }"><span class="track-block track-bg">黑底画面</span></div>
              <span class="track-meta">1080p</span>
            </div>
            <div class="draft-track">
              <span class="track-name">画面</span>
              <div ref="stripRef" class="track-rail filmstrip" :class="{ dense: stripCells.length > 40 }" aria-label="整篇画面缩略图" @wheel="onStripWheel">
                <button
                  v-for="cell in stripCells"
                  :key="cell.key"
                  class="film-cell"
                  :class="{ active: cell.rowIndex === (playing ? playRowIndex : selectedIndex), blank: !cell.image }"
                  :style="{ flexGrow: cell.span }"
                  :title="cell.label"
                  :aria-label="cell.label"
                  @click="focusCell(cell)"
                >
                  <img v-if="cell.image" :src="assetThumb(cell.image, 160)" :alt="cell.label" loading="lazy" decoding="async" />
                  <AppIcon v-else name="image" />
                </button>
              </div>
              <span class="track-meta">{{ stripCells.length }}张</span>
            </div>
            <div v-if="rows.length" class="draft-track">
              <span class="track-name">配音</span>
              <div class="track-rail" :class="{ dense: rows.length > 60 }">
                <span v-if="rows.length > TIMELINE_ROWS" class="track-block track-audio band" :class="{ empty: !readyVoiceCount }">{{ wholeAudioId ? '一条整篇配音' : `${readyVoiceCount}/${rows.length}段有配音` }}</span>
                <template v-else>
                  <span v-for="(row, index) in rows" :key="row.id" class="track-block track-audio" :class="{ empty: !hasVoice(row) }" :style="{ flexGrow: blockGrow(row) }">第{{ index + 1 }}段</span>
                </template>
              </div>
              <span class="track-meta">{{ wholeAudioId ? '一条整轨' : '逐段' }}</span>
            </div>
            <div class="draft-track">
              <span class="track-name">字幕</span>
              <div class="track-rail" :class="{ dense: rows.length > 60 }">
                <span v-if="!rows.length" class="track-block track-caption">逐句字幕</span>
                <span v-else-if="rows.length > TIMELINE_ROWS" class="track-block track-caption band">共{{ cueCount }}条字幕</span>
                <template v-else>
                  <span v-for="(row, index) in rows" :key="row.id" class="track-block track-caption" :style="{ flexGrow: blockGrow(row) }">第{{ index + 1 }}段</span>
                </template>
              </div>
              <span class="track-meta">y -788</span>
            </div>
          </div>
        </section>
      </main>

      <aside class="side-column">
        <section class="export-settings panel-section">
          <div class="settings-head">
            <h2>草稿设置</h2>
          </div>
          <label><span>草稿名字</span><n-input v-model:value="draftName" :maxlength="80" :disabled="busy || exporting" :placeholder="draftTypeConfig.label" /></label>
          <label><span>字幕字号</span><n-select v-model:value="subtitleSize" :disabled="busy || exporting" :options="[{ label: '5（小）', value: 5 }, { label: '6（默认）', value: 6 }, { label: '7（大）', value: 7 }]" /></label>
          <label><span>换图节奏</span><n-select :value="memeEvery" class="meme-every-select" aria-label="换图节奏" :disabled="busy || exporting" :options="[{ label: '整段一张', value: 0 }, { label: '每条字幕换', value: 1 }, { label: '每两条字幕换', value: 2 }]" @update:value="(v) => onMemeEveryChange({ target: { value: v } })" /></label>
          <p class="setting-note">每两条字幕换一张，可逐张改</p>
          <label><span>表情大小</span><n-select v-model:value="emojiScale" class="emoji-scale-select" aria-label="表情大小" :disabled="busy || exporting" :options="emojiScaleOptions" /></label>
          <p class="setting-note">默认92%，觉得小往大调</p>
          <label>
            <span>剪映草稿目录</span>
            <n-input v-model:value="destination" :disabled="busy || exporting" :placeholder="draftDirPlaceholder" @blur="verifyDraftDir">
              <template v-if="defaultDraftDir && destination.trim() !== defaultDraftDir" #suffix>
                <n-button text size="tiny" class="use-default-btn" :disabled="busy || exporting" @click="useDefaultDraftDir">用默认</n-button>
              </template>
            </n-input>
          </label>
          <p class="setting-note draft-dir-note" :class="{ warn: draftDirWarn }">{{ draftDirNote }}</p>
        </section>

        <section v-if="rows.length" class="assign-card panel-section">
          <div class="section-head">
            <div class="section-title">
              <div>
                <h2>每段配图</h2>
                <span class="hint">带字优先，按台词挑</span>
              </div>
            </div>
            <div class="section-actions">
              <n-tag size="small">{{ readyImageCount }}/{{ rows.length }}段</n-tag>
              <n-tag size="small" :type="filledSlotCount < totalMemeSlots ? 'warning' : 'success'">{{ filledSlotCount }}/{{ totalMemeSlots || rows.length }}张</n-tag>
              <n-button type="primary" size="small" :disabled="aiBusy || busy || exporting || !rows.length" @click="aiArrangeAll">{{ aiBusy ? aiProgress : 'AI排表情' }}</n-button>
            </div>
          </div>
          <p class="assign-note">{{ assignNote }}</p>
          <p v-if="aiLine" class="ai-line">{{ aiLine }}</p>
          <p v-if="aiNotice" class="ai-notice" :class="{ warn: aiNoticeWarn }">{{ aiNotice }}</p>
          <div class="assign-grid">
            <button v-for="cell in slotCells" :key="cell.key" class="assign-item" :class="{ selected: selectedIndex === cell.rowIndex }" :disabled="busy || exporting" @click="openSlot(cell)">
              <span class="assign-preview"><img v-if="cell.image" :src="assetThumb(cell.image)" :alt="`第${cell.rowIndex + 1}段${cell.count > 1 ? `第${cell.slotIndex + 1}张` : ''}表情包`" loading="lazy" decoding="async" /><AppIcon v-else name="image" /></span>
              <span class="assign-copy">
                <b>第{{ cell.rowIndex + 1 }}段<template v-if="cell.count > 1"> · {{ cell.slotIndex + 1 }}/{{ cell.count }}张</template></b>
                <small>{{ cell.image?.name || '选择表情包' }}<em> · {{ cell.time }}</em></small>
              </span>
            </button>
          </div>
          <div v-if="currentRow && slotCards.length" class="slot-editor">
            <div class="slot-head">
              <div>
                <h3>第{{ selectedIndex + 1 }}段换图顺序</h3>
                <span class="hint">{{ memeEveryLabel }}，长句先按4.5秒粗拆。AI排表情按内容重新分镜，点一张可单独换</span>
              </div>
              <div class="slot-actions">
                <n-button quaternary size="small" :disabled="!canAddMemeSlot || busy || exporting" :title="canAddMemeSlot ? '把最长的一段图再拆成两张' : '先有配音时长，才能加图'" @click="addMemeSlot(currentRow)">加一张</n-button>
                <n-button v-if="slotCards.length > 1" quaternary size="small" :disabled="busy || exporting" @click="removeMemeSlot(currentRow)">少一张</n-button>
                <n-tag size="small">{{ slotCards.length }}张</n-tag>
              </div>
            </div>
            <div class="slot-grid">
              <div v-for="slot in slotCards" :key="slot.index" class="slot-cell">
                <button
                  class="slot-card"
                  :class="{ active: pickerOpen && pickerRowIndex === selectedIndex && pickerSlotIndex === slot.index }"
                  :disabled="busy || exporting"
                  @click="openPicker(selectedIndex, slot.index)"
                >
                  <span class="slot-time">{{ formatSlot(slot) }}</span>
                  <img v-if="slot.image" :src="assetThumb(slot.image)" :alt="`第${slot.index + 1}张表情`" loading="lazy" decoding="async" />
                  <AppIcon v-else name="image" />
                  <small>{{ slot.image?.name || '选图' }}</small>
                </button>
                <small v-if="slot.aiReason && slot.aiPick === slot.imageId" class="slot-reason">{{ slot.aiReason }}</small>
                <button class="slot-swap" :disabled="aiBusy || busy || exporting" @click="aiSwap(selectedIndex, slot.index)">换一张</button>
              </div>
            </div>
          </div>
        </section>
      </aside>
    </div>

    <n-modal v-model:show="pickerOpen" preset="card" class="emoji-picker" :closable="false" :title="`给第${pickerRowIndex + 1}段${pickerSlotCount > 1 ? `第${pickerSlotIndex + 1}张` : ''}选图`" style="width: min(1120px, 95vw); height: min(850px, 90vh)">
      <template #header-extra>
        <n-button quaternary size="small" class="icon-button" aria-label="关闭" @click="pickerOpen = false"><AppIcon name="x" /></n-button>
      </template>
      <p class="picker-sub">{{ library.total || 0 }}张 · 收藏优先，再是Galgame</p>
      <div class="picker-tools">
        <n-input v-model:value="search" class="search-input" placeholder="搜索文件名" aria-label="搜索表情包" />
        <n-select v-model:value="category" class="picker-category" aria-label="表情包分类" :options="[{ label: '全部', value: 'all' }, { label: 'Galgame', value: 'galgame' }, { label: '其他角色', value: 'other' }, { label: '只看收藏', value: 'favorite' }]" />
      </div>
      <div class="emoji-grid">
        <div v-for="item in pageAssets" :key="item.id" class="emoji-item" :class="{ used: pickerImageId === item.id }">
          <button class="emoji-select" :disabled="busy || exporting" @click="chooseImage(item)"><img :src="assetThumb(item, 240)" :alt="item.name" loading="lazy" decoding="async" /></button>
          <div><span>{{ item.name }}</span><button class="favorite-button" :class="{ active: item.favorite }" :aria-label="item.favorite ? '取消收藏' : '收藏'" @click="toggleFavorite(item)"><AppIcon :name="item.favorite ? 'star-filled' : 'star'" /></button></div>
        </div>
      </div>
      <n-empty v-if="!pageAssets.length" class="empty-picker" size="small" description="没有匹配的表情包" />
      <n-pagination v-if="library.total" class="pagination pager" aria-label="表情包分页" :page="page" :page-count="pageCount" :disabled="assetsLoading" @update:page="goAssetPage" />
    </n-modal>

    <n-modal v-model:show="resultModalOpen" preset="card" class="result-modal" :closable="false" title="草稿已生成" style="width: min(460px, 92vw)">
      <template #header-extra>
        <n-button quaternary size="small" class="icon-button" aria-label="关闭" @click="result = null"><AppIcon name="x" /></n-button>
      </template>
      <div v-if="result" class="result-modal-body">
        <p class="result-summary">{{ result.name }} · {{ result.duration }}秒 · {{ result.tracks }}条轨道</p>
        <p v-if="result.warnings?.length" class="result-warn">{{ result.warnings[0] }}</p>
        <div class="result-modal-actions">
          <n-button size="small" @click="result = null">知道了</n-button>
          <n-button type="primary" size="small" @click="openResult">打开所在文件夹</n-button>
        </div>
      </div>
    </n-modal>

    <n-modal v-model:show="errorModalOpen" preset="card" class="result-modal" :closable="false" title="操作没成功" style="width: min(460px, 92vw)">
      <template #header-extra>
        <n-button quaternary size="small" class="icon-button" aria-label="关闭" @click="criticalError = ''"><AppIcon name="x" /></n-button>
      </template>
      <div class="result-modal-body">
        <p class="result-summary">{{ criticalError }}</p>
        <div class="result-modal-actions">
          <n-button size="small" @click="criticalError = ''; ui.openFeedback()">去反馈</n-button>
          <n-button type="primary" size="small" @click="criticalError = ''">知道了</n-button>
        </div>
      </div>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch }from 'vue'
import { humanError }from '../utils/humanError.js'
import { useRouter }from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { getExportOptions, openFolder, checkDraftDirectory }from '../api/export.js'
import { takeMediaUrl }from '../api/voice.js'
import { useUiStore }from '../stores/ui.js'
import {
  analyzeEmojiStoryAudio,
  analyzeEmojiStoryLine,
  alignEmojiStoryWhole,
  buildEmojiStoryDraft,
  emojiStoryAudioUrl,
  favoriteEmojiStoryAsset,
  listEmojiStoryAssets,
  splitEmojiStoryAudio,
  synthesizeEdgeTts,
  transcribeEmojiStoryAudio,
  uploadEmojiStoryAudio,
  uploadEmojiStoryText,
}from '../api/emojiStory.js'
import { emojiAiArrange, emojiAiLearn, emojiAiPlan, emojiAiReject, emojiAiStatus }from '../api/emojiAi.js'
import { NAlert, NButton, NEmpty, NInput, NModal, NPagination, NSelect, NTag, useDialog }from 'naive-ui'
import { applyAiPicks, applyBeats, buildArrangeUnits, releaseAiPick, slotText, targetOf, unitKey }from '../utils/emojiArrange.js'
import { splitStory as splitStoryText }from '../utils/storySplit.js'
import { DEFAULT_DRAFT_TYPE, DRAFT_TYPES }from '../constants/draftTypes.js'

const router = useRouter()
const ui = useUiStore()
const STORAGE_KEY = 'bgcw.emoji-story.v1'
const draftTypes = DRAFT_TYPES
const draftType = ref(DEFAULT_DRAFT_TYPE)
const draftTypeConfig = computed(() => draftTypes.find((item) => item.id === draftType.value) || draftTypes[0])
const storyText = ref('')
const rows = ref([])
const selectedIndex = ref(0)
const assets = ref([])
const assetCache = ref(new Map())
const assetsLoading = ref(false)
const assetsLoaded = ref(false)
let assetsLoadSeq = 0
let selectedAssetsPromise = null
const library = ref({})
const destination = ref('')
// 剪映自己的草稿目录（后端按：设置里改过的位置 → 草稿索引 → 常规目录 探测）
const defaultDraftDir = ref('')
const draftDirMissing = ref(false)
const draftDirNotice = ref('')
const draftDirPlaceholder = computed(() => (defaultDraftDir.value ? '留空就用默认目录' : '填剪映的草稿目录'))
const draftDirWarn = computed(() => draftDirMissing.value || (!destination.value.trim() && !defaultDraftDir.value))
const draftDirNote = computed(() => {
  if (draftDirNotice.value) return draftDirNotice.value
  if (draftDirMissing.value) return '这个目录在本机找不到，点右边“用默认”换回来'
  if (!destination.value.trim()) {
    return defaultDraftDir.value ? `留空就导出到：${defaultDraftDir.value}` : '没找到剪映的草稿目录，导出前先在这里填一个'
  }
  if (destination.value.trim() === defaultDraftDir.value) {
    return '已自动识别剪映默认目录'
  }
  return defaultDraftDir.value ? `默认目录：${defaultDraftDir.value}` : '没探测到剪映的草稿目录，填的这个会直接用来导出'
})
const draftName = ref('表情包讲故事')
const subtitleSize = ref(6)
const memeEvery = ref(2)
const memeEveryApplied = ref(2)
// 表情大小：93% 那份「表情素材区核对-紧裁」的草稿里量出来的观感，默认就是它，想调再调
const EMOJI_SCALE_DEFAULT = 0.92
// 旧版默认 0.41118 在用户机器上已经存进 localStorage，恢复时按新默认顶掉
const EMOJI_SCALE_LEGACY = 0.41118
const emojiScale = ref(EMOJI_SCALE_DEFAULT)
const voiceEngine = ref('edge:zh-CN-YunxiNeural')
const edgeRate = ref('+0%')
const isEdgeVoice = computed(() => voiceEngine.value.startsWith('edge:'))
const voiceEngineOptions = [
  { label: '云希（Edge男声，推荐）', value: 'edge:zh-CN-YunxiNeural' },
  { label: '晓晓（Edge女声）', value: 'edge:zh-CN-XiaoxiaoNeural' },
  { label: '云扬（Edge播音男）', value: 'edge:zh-CN-YunyangNeural' },
  { label: '云健（Edge沉稳男）', value: 'edge:zh-CN-YunjianNeural' },
  { label: '晓伊（Edge轻快女）', value: 'edge:zh-CN-XiaoyiNeural' },
]
const edgeRateOptions = [
  { label: '0.9x', value: '-10%' },
  { label: '1.0x', value: '+0%' },
  { label: '1.1x', value: '+10%' },
  { label: '1.2x', value: '+20%' },
  { label: '1.3x', value: '+30%' },
]
const emojiScaleOptions = [
  { label: '70%', value: 0.7 },
  { label: '82%', value: 0.82 },
  { label: '92%（默认）', value: EMOJI_SCALE_DEFAULT },
  { label: '100%', value: 1.0 },
  { label: '110%', value: 1.1 },
]
const busy = ref(false)
const exporting = ref(false)
const progress = ref('')
const error = ref('')
const result = ref(null)
const criticalError = ref('')
const errorModalOpen = computed({
  get: () => Boolean(criticalError.value),
  set: (value) => { if (!value) criticalError.value = '' },
})
const resultModalOpen = computed({
  get: () => Boolean(result.value),
  set: (value) => { if (!value) result.value = null },
})
//去掉顶部占位横条,完成与报错改为浮动Toast提示
watch(error, (msg) => { if (msg) ui.showToast(msg) })
watch(progress, (msg) => { if (msg && !busy.value) ui.showToast(msg) })
const pickerOpen = ref(false)
const pickerRowIndex = ref(0)
const pickerSlotIndex = ref(0)
const audioFileInput = ref(null)
const batchAudioInput = ref(null)
const wholeAudioInput = ref(null)
const storyFileInput = ref(null)
// 整篇配音入口有三种用法：给已有段落对时间（不切音频）、按停顿切段、认出文字再拆。
const audioMode = ref('align')
// 整篇配音的另两种用法（按停顿切、听出文字）收在这个里，平时只露主入口
const audioMoreOpen = ref(false)
// 逐段的“导入音频/生成这段”默认收起来：正常流程是导入一整条连续音频
const rowToolsOpen = ref(false)
// 整篇对时间时记住这条配音：导出只铺这一条音频，段只带字幕和表情
const wholeAudioId = ref('')
const wholeDuration = ref(0)
// 稿子改过、段落重排以后，整篇配音还在，但每段的时间要重算
const wholeStale = ref(false)
const audioTargetIndex = ref(0)
const search = ref('')
const category = ref('all')
const page = ref(1)
const PAGE_SIZE = 32
const MAX_STORY_ROWS = 200
// 时间轴最多逐段画这么多块，再多就并成一条，免得数字挤成一团
const TIMELINE_ROWS = 12
const MEME_LONG_SLOT_SECONDS = 4.5
const MEME_MIN_SLOT_SECONDS = 0.6
const PICKER_FILTER_ERROR = '没有匹配的表情包，清空搜索或换分类'
let idCounter = 0

// AI 排表情：模型配置、认图进度、结果提示。
const NOT_CONFIGURED = '还没接AI模型'
// 模型看不了图，或者接口回了 400：都指去换模型。
const NO_VISION = ['看不了图', 'HTTP 400']
const aiBusy = ref(false)
const aiProgress = ref('')
const aiStatus = ref(null)
const aiLine = computed(() => {
  const status = aiStatus.value
  if (!status?.total) return status && !status.configured ? '还没接AI模型' : ''
  if (!status.configured || status.named >= status.known) {
    // 文件名自带情绪和字面，没接模型也能直接排。
    return status.named ? `文件名能排，${status.named}张可直接用` : '还没接AI模型'
  }
  return status.remaining
    ? `AI认过${status.known}/${status.total}张表情`
    : `AI认完全库，${status.textCount}张带字`
})
// 排表情跑完或出错时给一句实在话，显示在“每段配图”标题下面。
const aiNotice = ref('')
const aiNoticeWarn = ref(false)
const swapBans = new Map()

function rememberAssets(items = []) {
  const next = new Map(assetCache.value)
  for (const item of items) if (item?.id) next.set(item.id, item)
  assetCache.value = next
}
function assetFor(id) {
  return id ? assetCache.value.get(id) || null : null
}
function selectedAssetIds() {
  const ids = []
  for (const row of rows.value) {
    if (row?.imageId) ids.push(row.imageId)
    for (const slot of row?.memeSlots || []) if (slot?.imageId) ids.push(slot.imageId)
  }
  return [...new Set(ids)]
}

const currentRow = computed(() => rows.value[selectedIndex.value] || null)
// 拆段时记下当时的原文：之后只要主文本一动就算脏。
// 按句拆段会把一段拆成好几行，拿行数跟原文比永远对不上。
const splitSource = ref('')
// 上一次拆段共切出多少段（含被 200 段上限截掉的部分），用来卡住超限导出
const storySplitTotal = ref(0)
const storyPreviewRows = computed(() => splitStoryText(storyText.value))
const storySplitCount = computed(() => (storyDirty.value ? storyPreviewRows.value.length : Math.max(rows.value.length, storySplitTotal.value)))
const storyOverflow = computed(() => (storySplitCount.value > MAX_STORY_ROWS ? storySplitCount.value : 0))
const storyDirty = computed(() => {
  if (!rows.value.length) return false
  return storyText.value.trim() !== splitSource.value.trim()
})
const readyVoiceCount = computed(() => rows.value.filter((row) => hasVoice(row) && row.cues.length).length)
const readyImageCount = computed(() => rows.value.filter((row) => {
  const slots = rowSlots(row)
  return slots.length > 0 && slots.every(slotReady)
}).length)
const cueCount = computed(() => rows.value.reduce((sum, row) => sum + (row.cues?.length || 0), 0))
// 配图区按槽位平铺：草稿里一段可能换好几张图，一格就是草稿里的一段画面。
// 还没配音时没有槽位，退回每段一格，先让人把图挑好。
const totalMemeSlots = computed(() => rows.value.reduce((sum, row) => sum + rowSlots(row).length, 0))
const slotCells = computed(() => {
  const cells = []
  rows.value.forEach((row, rowIndex) => {
    const slots = rowSlots(row)
    if (!slots.length) {
      cells.push({ key: `${row.id}-single`, rowIndex, slotIndex: -1, count: 1, time: '待配音', image: assetFor(row.imageId) })
      return
    }
    slots.forEach((slot, slotIndex) => {
      cells.push({ key: `${row.id}-${slotIndex}`, rowIndex, slotIndex, count: slots.length, time: formatSlot(slot), image: assetFor(slot.imageId) })
    })
  })
  return cells
})
const filledSlotCount = computed(() => slotCells.value.filter((cell) => cell.image).length)
const assignNote = computed(() => {
  if (!rows.value.length) return ''
  if (!totalMemeSlots.value) return '配音后按换图节奏分槽，一个格子就是剪映里的一段画面'
  const gaps = slotCells.value.filter((cell) => !cell.image).length
  return gaps
    ? `共${totalMemeSlots.value}张，还差${gaps}张。一个格子就是剪映里的一段画面`
    : `共${totalMemeSlots.value}张都配好了，和剪映里的画面段一一对应。点带图的一格，下面能换这一张`
})
// 预览看哪一张：默认用这一段的第一张，点时间轴某一格就换到那一张
const previewSlotIndex = ref(-1)
const selectedImage = computed(() => {
  const row = currentRow.value
  if (!row) return null
  const slots = rowSlots(row)
  const slot = slots[previewSlotIndex.value]
  return assetFor(slot?.imageId || row.imageId)
})
const slotCards = computed(() => {
  if (!currentRow.value) return []
  return rowSlots(currentRow.value).map((slot, index) => ({
    ...slot,
    index,
    image: assetFor(slot.imageId),
  }))
})
const pickerSlotCount = computed(() => rowSlots(rows.value[pickerRowIndex.value]).length)
const canAddMemeSlot = computed(() => {
  if (!currentRow.value) return false
  return rowSlots(currentRow.value).some((slot) => (
    Number(slot.end) - Number(slot.start) >= MEME_MIN_SLOT_SECONDS
  ))
})
const pickerImageId = computed(() => {
  const slots = rows.value[pickerRowIndex.value]?.memeSlots || []
  return slots[pickerSlotIndex.value]?.imageId || rows.value[pickerRowIndex.value]?.imageId || ''
})
const memeEveryLabel = computed(() => ({ 0: '整段一张', 1: '每条字幕换', 2: '每两条字幕换' }[memeEvery.value] || '每两条字幕换'))
const totalDuration = computed(() => rows.value.reduce((sum, row) => sum + (Number(row.duration) || 0), 0))
const totalDurationLabel = computed(() => {
  const total = Math.max(0, Math.round(totalDuration.value))
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
})

// ---------- 整篇预览（12-04）：按真实时长把图和时间轴走一遍，不用先导出草稿 ----------
// 每段在整篇里的起止，按时长累加。整篇对齐以后 row.start/end 本来就是这条时间线，
// 累加和它们等价，逐段配音也能用同一套。
const PLAY_NO_VOICE_SPAN = 0.3
const playRows = computed(() => {
  let cursor = 0
  return rows.value.map((row, rowIndex) => {
    const duration = Math.max(0, Number(row.duration) || 0)
    const span = { rowIndex, row, start: cursor, end: cursor + duration }
    cursor += duration
    return span
  })
})
const playable = computed(() => rows.value.length > 0 && totalDuration.value > 0)
const playing = ref(false)
const playTime = ref(0)
// 预览跟着播放位置走：播放、跳段、点进度条为真，点具体某段/某张为假
const atPlayhead = ref(false)
let playFrame = 0
let playLast = 0
const playRowIndex = computed(() => {
  if (!playRows.value.length) return -1
  const time = Math.min(playTime.value, Math.max(0, totalDuration.value - 0.001))
  const hit = playRows.value.find((span) => span.end > span.start && time >= span.start && time < span.end)
  if (hit) return hit.rowIndex
  const next = playRows.value.find((span) => span.end > span.start && span.start > time)
  return next ? next.rowIndex : playRows.value.length - 1
})
const playRow = computed(() => playRows.value[playRowIndex.value] || null)
const playRelative = computed(() => (playRow.value ? Math.max(0, playTime.value - playRow.value.start) : 0))
const playSlot = computed(() => {
  const row = playRow.value?.row
  if (!row) return null
  const slots = rowSlots(row)
  if (!slots.length) return { imageId: row.imageId, start: 0, end: Number(row.duration) || 0 }
  const rel = playRelative.value
  return slots.find((slot) => rel >= Number(slot.start) && rel < Number(slot.end)) || slots[slots.length - 1]
})
const playImage = computed(() => assetFor(playSlot.value?.imageId))
const playCueText = computed(() => {
  const row = playRow.value?.row
  if (!row?.cues?.length) return ''
  const rel = playRelative.value
  const hit = row.cues.find((cue) => Number(cue.start) <= rel && rel < Number(cue.end))
  return hit?.text || ''
})
const previewImage = computed(() => {
  if (playing.value) return playImage.value
  if (previewSlotIndex.value >= 0) return selectedImage.value
  // 暂停后停在哪儿就看哪儿，别一下跳回选中的那段
  return atPlayhead.value ? playImage.value : selectedImage.value
})
// 跟着播放位置走时，字幕也用大字；点段或点具体那张就回到 cue 列表
const showPlayCaption = computed(() => previewSlotIndex.value < 0 && (playing.value || atPlayhead.value))
const previewHeadLabel = computed(() => {
  if (playing.value) return `播放中 · 第${playRowIndex.value + 1}段`
  if (showPlayCaption.value && playRow.value) return `停在第${playRowIndex.value + 1}段`
  return currentRow.value ? `第${selectedIndex.value + 1}段` : '等待拆段'
})
const playProgress = computed(() => {
  const total = totalDuration.value
  return total > 0 ? Math.min(100, (Math.min(playTime.value, total) / total) * 100) : 0
})
// 时间轴画面轨：一格一张，宽度按时长，整篇换图节奏一眼看全
const stripCells = computed(() => {
  const cells = []
  playRows.value.forEach((span) => {
    const row = span.row
    const slots = rowSlots(row)
    if (!slots.length) {
      cells.push({
        key: `${row.id}-none`,
        rowIndex: span.rowIndex,
        slotIndex: -1,
        span: Math.max(PLAY_NO_VOICE_SPAN, span.end - span.start),
        image: assetFor(row.imageId),
        label: `第${span.rowIndex + 1}段`,
      })
      return
    }
    slots.forEach((slot, slotIndex) => {
      cells.push({
        key: `${row.id}-${slotIndex}`,
        rowIndex: span.rowIndex,
        slotIndex,
        span: Math.max(0.08, Number(slot.end) - Number(slot.start)),
        image: assetFor(slot.imageId),
        label: `第${span.rowIndex + 1}段${slots.length > 1 ? ` 第${slotIndex + 1}张` : ''}`,
      })
    })
  })
  return cells
})
// 画面带比轨道长时会横向滚，播放或点选时把它带到当前那格
const stripRef = ref(null)
const activeCellIndex = computed(() =>
  stripCells.value.findIndex((cell) => cell.rowIndex === (playing.value ? playRowIndex.value : selectedIndex.value)),
)
watch(activeCellIndex, (index) => {
  const strip = stripRef.value
  const cell = strip?.children?.[index]
  if (!strip || !cell || !cell.getBoundingClientRect) return
  const cellBox = cell.getBoundingClientRect()
  const stripBox = strip.getBoundingClientRect()
  if (cellBox.left < stripBox.left) strip.scrollLeft += cellBox.left - stripBox.left - 2
  else if (cellBox.right > stripBox.right) strip.scrollLeft += cellBox.right - stripBox.right + 2
})
//播放切换段落时,把左栏当前段落轻轻滚进视野
watch(playRowIndex, (idx) => {
  if (!playing.value || idx < 0) return
  const el = document.querySelectorAll('.story-row')[idx]
  if (el && typeof el.scrollIntoView === 'function') {
    el.scrollIntoView({ block: 'nearest' })
  }
})
function clockLabel(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0))
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}
const playClockLabel = computed(() => `${clockLabel(playTime.value)} / ${clockLabel(totalDuration.value)}`)
const previewAudioEl = ref(null)
let previewAudioUrl = ''
function pausePreviewAudio() {
  const el = previewAudioEl.value
  if (el && typeof el.pause === 'function') el.pause()
}
function syncPreviewAudio(forceSeek = false) {
  //预览播放时同步播当前段音频或整篇音频,让画面和声音一起走
  const el = previewAudioEl.value
  if (!el) return
  if (!playing.value) {
    pausePreviewAudio()
    return
  }
  let url = ''
  let targetTime = 0
  if (wholeAudioId.value && !wholeStale.value) {
    url = emojiStoryAudioUrl(wholeAudioId.value)
    targetTime = Math.max(0, playTime.value)
  }else {
    const idx = playRowIndex.value
    const span = playRows.value[idx]
    const row = rows.value[idx]
    url = row ? voiceUrl(row) : ''
    targetTime = span ? Math.max(0, playTime.value - span.start) : 0
  }
  if (!url) {
    previewAudioUrl = ''
    pausePreviewAudio()
    return
  }
  const switched = previewAudioUrl !== url
  if (switched) {
    previewAudioUrl = url
    el.src = url
  }
  if (switched || forceSeek || Math.abs((el.currentTime || 0) - targetTime) > 0.35) {
    try { el.currentTime = targetTime }catch { /* 音频未就绪时不拦播放 */ }
  }
  if (el.paused && typeof el.play === 'function') {
    const p = el.play()
    if (p && p.catch) p.catch(() => {})
  }
}
function tickPlay(now) {
  if (!playing.value) return
  const delta = Math.min(0.3, Math.max(0, (now - playLast) / 1000))
  playLast = now
  const next = playTime.value + delta
  if (next >= totalDuration.value) {
    playTime.value = totalDuration.value
    stopPlay()
    return
  }
  playTime.value = next
  syncPreviewAudio(false)
  playFrame = requestAnimationFrame(tickPlay)
}
function stopPlay() {
  playing.value = false
  if (playFrame) cancelAnimationFrame(playFrame)
  playFrame = 0
  pausePreviewAudio()
}
function togglePlay() {
  if (!playable.value) return
  if (playing.value) { stopPlay(); return }
  // 停在结尾再按播放就从头来
  if (playTime.value >= totalDuration.value - 0.05) playTime.value = 0
  playing.value = true
  atPlayhead.value = true
  playLast = performance.now()
  syncPreviewAudio(true)
  playFrame = requestAnimationFrame(tickPlay)
}
function stepSegment(delta) {
  if (!playable.value) return
  const base = playing.value ? playRowIndex.value : selectedIndex.value
  const target = Math.min(rows.value.length - 1, Math.max(0, base + delta))
  selectedIndex.value = target
  previewSlotIndex.value = -1
  atPlayhead.value = true
  playTime.value = playRows.value[target]?.start || 0
  playLast = performance.now()
  if (playing.value) syncPreviewAudio(true)
}
function seekAt(event) {
  if (!playable.value) return
  const rect = event.currentTarget.getBoundingClientRect()
  if (!rect.width) return
  const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
  playTime.value = ratio * totalDuration.value
  selectedIndex.value = Math.max(0, playRowIndex.value)
  previewSlotIndex.value = -1
  atPlayhead.value = true
  playLast = performance.now()
  if (playing.value) syncPreviewAudio(true)
}
// 点时间轴一格：选中那一段，顺便把预览挪到那张图上
function focusCell(cell) {
  if (busy.value || exporting.value) return
  stopPlay()
  selectedIndex.value = cell.rowIndex
  previewSlotIndex.value = cell.slotIndex
  playTime.value = playRows.value[cell.rowIndex]?.start || 0
}
// 画面带比轨道宽时，滚轮竖着滚也能横向翻，省得去找细滚动条
function onStripWheel(event) {
  const el = event.currentTarget
  if (!el || typeof el.scrollLeft !== 'number') return
  if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return
  if (el.scrollWidth <= el.clientWidth) return
  event.preventDefault()
  el.scrollLeft += event.deltaY
}
const pageAssets = computed(() => assets.value)
const pageCount = computed(() => Math.max(1, Math.ceil(Number(library.value.total || 0) / PAGE_SIZE)))
const assetPageItems = computed(() => {
  const total = pageCount.value
  if (total <= 7) return Array.from({ length: total }, (_, index) => ({ key: `page-${index + 1}`, page: index + 1 }))
  const current = Math.min(Math.max(page.value, 1), total)
  const start = Math.max(2, current - 2)
  const end = Math.min(total - 1, current + 2)
  const items = [{ key: 'page-1', page: 1 }]
  if (start > 2) items.push({ key: 'left-ellipsis', ellipsis: true })
  for (let number = start; number <= end; number += 1) items.push({ key: `page-${number}`, page: number })
  if (end < total - 1) items.push({ key: 'right-ellipsis', ellipsis: true })
  items.push({ key: `page-${total}`, page: total })
  return items
})

watch([search, category], () => {
  page.value = 1
  if (!pickerOpen.value) return
  // 关闭选图器会把搜索/分类复位；这时不要清掉刚由“自动补齐”留下的空筛选提示。
  if (error.value === PICKER_FILTER_ERROR) error.value = ''
  loadAssetPage(1)
})
watch(pageCount, (value) => { if (page.value > value) page.value = value })
watch(pickerOpen, (open) => {
  if (open) return
  search.value = ''
  category.value = 'all'
  page.value = 1
})
watch([storyText, rows, draftName, destination, subtitleSize, draftType, memeEvery, emojiScale, voiceEngine, edgeRate, wholeAudioId, wholeDuration, wholeStale], () => {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify({ storyText: storyText.value, rows: rows.value, draftName: draftName.value, destination: destination.value, subtitleSize: subtitleSize.value, draftType: draftType.value, memeEvery: memeEvery.value, emojiScale: emojiScale.value, voiceEngine: voiceEngine.value, edgeRate: edgeRate.value, wholeAudioId: wholeAudioId.value, wholeDuration: wholeDuration.value, wholeStale: wholeStale.value })) }catch { /* 本地草稿不可写不影响导出 */ }
}, { deep: true })

function newRow(text) { return { id: `line-${Date.now().toString(36)}-${++idCounter}`, text, takeId: '', audioId: '', audioName: '', duration: 0, cues: [], imageId: '', aiPick: '', aiReason: '', memeSlots: [], start: 0, end: 0 } }
function normalizeSlot(slot) {
  if (!slot || typeof slot !== 'object' || Array.isArray(slot)) return null
  const start = Number(slot.start)
  const end = Number(slot.end)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null
  return {
    imageId: typeof slot.imageId === 'string' ? slot.imageId : '',
    aiPick: typeof slot.aiPick === 'string' ? slot.aiPick : '',
    aiReason: typeof slot.aiReason === 'string' ? slot.aiReason : '',
    start,
    end,
  }
}
function normalizeCue(cue) {
  if (!cue || typeof cue !== 'object' || Array.isArray(cue)) return null
  const start = Number(cue.start)
  const end = Number(cue.end)
  return {
    ...cue,
    start: Number.isFinite(start) ? start : 0,
    end: Number.isFinite(end) ? end : 0,
    text: typeof cue.text === 'string' ? cue.text : String(cue.text ?? ''),
  }
}
function hasVoice(row) { return Boolean(row?.takeId || row?.audioId || (wholeAudioId.value && !wholeStale.value && row?.cues?.length)) }
function rowSlots(row) {
  if (!row) return []
  if (Array.isArray(row.memeSlots) && row.memeSlots.length) return row.memeSlots
  // 图挂在段落上的那种，AI 标记和理由也带进这一格，选中段落才看得到。
  return row.imageId ? [{ imageId: row.imageId, aiPick: row.aiPick || '', aiReason: row.aiReason || '', start: 0, end: Number(row.duration) || 0 }] : []
}
function formatSlot(slot) {
  const start = Number(slot.start || 0)
  const end = Number(slot.end || 0)
  if (end <= start) return '待配音'
  return `${start.toFixed(1)}–${end.toFixed(1)}s`
}
function rebuildMemeSlots(row) {
  if (!row) return
  const duration = Number(row.duration) || 0
  const previous = Array.isArray(row.memeSlots) ? row.memeSlots : []
  if (memeEvery.value === 0 || !duration || !row.cues.length) {
    row.memeSlots = []
    return
  }
  const step = Math.max(1, Number(memeEvery.value) || 2)
  const starts = []
  for (let index = 0; index < row.cues.length; index += step) {
    starts.push(Math.max(0, Math.min(duration, Number(row.cues[index].start) || 0)))
  }
  const slots = []
  for (let index = 0; index < starts.length; index++) {
    const start = index === 0 ? 0 : starts[index]
    const end = index === starts.length - 1 ? duration : starts[index + 1]
    if (end - start < 0.15) continue
    slots.push({
      imageId: previous[index]?.imageId || '',
      aiPick: typeof previous[index]?.aiPick === 'string' ? previous[index].aiPick : '',
      aiReason: typeof previous[index]?.aiReason === 'string' ? previous[index].aiReason : '',
      start: Number(start.toFixed(3)),
      end: Number(end.toFixed(3)),
    })
  }
  // 一条长字幕只有一根 cue 时，按字幕条数切不出第二张；给草稿一个按 4.5 秒
  // 粗拆的起点，精剪时再在剪映里改切点。没有取消自动判断，只是不假装精准。
  if (row.cues.length === 1 && slots.length === 1 && slots[0].end - slots[0].start > MEME_LONG_SLOT_SECONDS) {
    const slot = slots[0]
    const span = slot.end - slot.start
    const count = Math.ceil(span / MEME_LONG_SLOT_SECONDS)
    slots.length = 0
    for (let index = 0; index < count; index++) {
      slots.push({
        imageId: index === 0 ? slot.imageId : '',
        start: Number((slot.start + (span * index) / count).toFixed(3)),
        end: Number((slot.start + (span * (index + 1)) / count).toFixed(3)),
      })
    }
  }
  if (slots[0] && !slots[0].imageId && row.imageId) {
    // 拆出多张之前这一段是 AI 排的，第一张接着算 AI 排的，这样能重排、也能讲出理由。
    slots[0].imageId = row.imageId
    if (row.aiPick === row.imageId) {
      slots[0].aiPick = row.imageId
      slots[0].aiReason = row.aiReason || ''
    }
  }
  row.memeSlots = slots
  if (slots[0]?.imageId) row.imageId = slots[0].imageId
}
function rebuildAllSlots() {
  if (busy.value || exporting.value) return
  for (const row of rows.value) rebuildMemeSlots(row)
  autoFill()
  result.value = null
}
function onMemeEveryChange(event) {
  const next = Number(event?.target?.value ?? memeEvery.value)
  const previous = memeEveryApplied.value
  memeEvery.value = next
  if (next === previous) return
  if (busy.value || exporting.value) {
    memeEvery.value = previous
    return
  }
  const hasMultiSlots = rows.value.some((row) => (row.memeSlots?.length || 0) > 1)
  if (hasMultiSlots && !window.confirm('换节奏会重排表情，手动选的图会重置，继续？')) {
    memeEvery.value = previous
    return
  }
  memeEveryApplied.value = next
  rebuildAllSlots()
}
function addMemeSlot(row) {
  if (busy.value || exporting.value) return
  if (!row) return
  swapBans.clear()
  const slots = rowSlots(row).map((slot) => ({ ...slot }))
  if (!slots.length) return
  const target = slots.reduce((longest, slot) => (
    Number(slot.end) - Number(slot.start) > Number(longest.end) - Number(longest.start) ? slot : longest
  ))
  const start = Number(target.start) || 0
  const end = Number(target.end) || 0
  const middle = start + (end - start) / 2
  if (end - start < MEME_MIN_SLOT_SECONDS) return
  target.end = Number(middle.toFixed(3))
  slots.push({
    imageId: '',
    start: Number(middle.toFixed(3)),
    end: Number(end.toFixed(3)),
  })
  row.memeSlots = slots.slice().sort((a, b) => Number(a.start) - Number(b.start))
  row.imageId = row.memeSlots[0]?.imageId || row.imageId
  autoFill()
}
function removeMemeSlot(row) {
  if (busy.value || exporting.value) return
  if (!row) return
  swapBans.clear()
  const slots = rowSlots(row).map((slot) => ({ ...slot }))
  if (slots.length <= 1) return
  const last = slots.pop()
  const previous = slots[slots.length - 1]
  if (previous) {
    previous.end = Number(last.end)
    if (!previous.imageId) previous.imageId = last.imageId
  }
  row.memeSlots = slots
  row.imageId = row.memeSlots[0]?.imageId || ''
  autoFill()
}
function voiceUrl(row) {
  if (!row) return ''
  if (row.takeId) return takeMediaUrl(row.takeId)
  return row.audioId ? emojiStoryAudioUrl(row.audioId) : ''
}
function voiceLabel(row) {
  if (row.audioId) return `导入音频${Number(row.duration || 0).toFixed(2)}秒`
  if (row.takeId) return `${Number(row.duration || 0).toFixed(2)}秒配音`
  if (wholeAudioId.value && wholeStale.value) return '待重新对齐'
  if (wholeAudioId.value && row.cues.length) {
    return `${Number(row.start || 0).toFixed(1)}–${Number(row.end || 0).toFixed(1)}秒`
  }
  return '未配音'
}
function blockGrow(row) { return Math.max(0.25, Number(row?.duration) || 0) }
function splitStory() {
  if (busy.value || exporting.value) return
  const prepared = rows.value.some((row) => hasVoice(row) || row.cues.length || row.imageId || row.memeSlots?.length)
  if (prepared && storyDirty.value && !window.confirm('重新拆段会清掉每段的时间、字幕和换图，整篇配音留着，拆完再点一次对齐。继续？')) return
  const texts = splitStoryText(storyText.value)
  const lines = texts.slice(0, MAX_STORY_ROWS)
  swapBans.clear()
  rows.value = lines.map((text, index) => {
    const current = rows.value[index]
    if (current && String(current.text || '').trim() === text) {
      // 文字没变的段留住（图和 AI 理由还在），时间字幕作废，等重新对齐
      current.start = 0
      current.end = 0
      current.duration = 0
      current.cues = []
      current.memeSlots = []
      return current
    }
    return newRow(text)
  })
  splitSource.value = storyText.value
  // 整篇配音不丢：音频还是那一条，只是每段的时间要按新段落重算
  wholeStale.value = Boolean(wholeAudioId.value)
  selectedIndex.value = 0
  result.value = null
  storySplitTotal.value = texts.length
  if (texts.length > MAX_STORY_ROWS) error.value = `最多${MAX_STORY_ROWS}段，按句会拆成${texts.length}段，多出${texts.length - MAX_STORY_ROWS}段要删掉`
  else error.value = lines.length ? '' : '先写一段故事'
}
function invalidateLine(index) {
  const row = rows.value[index]
  row.takeId = ''; row.audioId = ''; row.audioName = ''; row.duration = 0; row.cues = []
  row.memeSlots = []
  row.imageId = ''
  row.aiPick = ''
  row.aiReason = ''
  swapBans.clear()
  storyText.value = rows.value.map((item) => item.text).join('\n')
  splitSource.value = storyText.value
  if (wholeAudioId.value) wholeStale.value = true
  result.value = null
  if (error.value) error.value = ''
}
const rowEditSnapshots = new Map()
function rememberRowText(index) {
  const row = rows.value[index]
  if (row) rowEditSnapshots.set(row.id, row.text)
}
function onRowTextChange(index) {
  const row = rows.value[index]
  if (!row) return
  const before = rowEditSnapshots.get(row.id)
  if (before === undefined || before === row.text) return
  const prepared = hasVoice(row) || row.cues.length || row.imageId || row.memeSlots?.length
  if (prepared && !window.confirm('这段改了，配音、字幕和配图会清掉，重新生成？')) {
    row.text = before
    return
  }
  invalidateLine(index)
  // 确认后的文字就是下一次修改的回退点；不然第二次取消会退回到最早那版。
  rowEditSnapshots.set(row.id, row.text)
}
function imageFor(row) { return assetFor(row?.imageId) }
function assetThumb(item, size = 160) {
  if (!item) return ''
  const thumb = item.thumbUrl || ''
  if (!thumb) return item.url || ''
  return `${thumb}${thumb.includes('?') ? '&' : '?'}size=${size}`
}
function assetExists(imageId) { return Boolean(imageId) && Boolean(assetFor(imageId)) }
function slotReady(slot) {
  return Number(slot?.end) > Number(slot?.start) && assetExists(slot?.imageId)
}
async function generateLine(row, { forceAlign = false } = {}) {
  if (!hasVoice(row)) {
    const voice = voiceEngine.value.slice('edge:'.length)
    let audio = null
    let lastErr = null
    //Edge免费接口偶发网络抖动,单段自动重试1次
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        audio = await synthesizeEdgeTts({ text: row.text.trim(), voice, rate: edgeRate.value })
        lastErr = null
        break
      }catch (err) {
        lastErr = err
      }
    }
    if (lastErr) throw lastErr
    if (!audio?.id || !Number(audio.duration)) throw new Error('没有拿到Edge配音时长')
    row.takeId = ''
    row.audioId = audio.id
    row.duration = Number(audio.duration)
  }
  if (forceAlign || !row.cues.length) {
    const analyzed = row.audioId
      ? await analyzeEmojiStoryAudio(row.audioId, row.text.trim())
      : await analyzeEmojiStoryLine(row.takeId, row.text.trim())
    const head = Number(analyzed.trim?.headTrimMs || 0) / 1000
    row.cues = (analyzed.cues || []).map((cue) => ({ start: Number(cue.start) + head, end: Number(cue.end) + head, text: cue.text })).filter((cue) => cue.text && cue.end > cue.start)
    if (!row.cues.length) throw new Error('没切出字幕，检查这段配音和文字')
    rebuildMemeSlots(row)
  }
}
async function prepareOne(index) {
  if (busy.value || exporting.value) return
  busy.value = true; error.value = ''; result.value = null; progress.value = `正在处理第${index + 1}段…`
  try { await generateLine(rows.value[index], { forceAlign: true }); progress.value = `第${index + 1}段已完成` }
  catch (e) { error.value = `第${index + 1}段失败：${humanError(e)}`; progress.value = '' }
  finally { busy.value = false }
}
async function prepareAll() {
  if (busy.value || exporting.value) return
  busy.value = true; error.value = ''; result.value = null
  try {
    const anyVoiced = rows.value.some((row) => hasVoice(row))
    const texts = rows.value.map((row) => row.text.trim())
    const fullText = texts.filter(Boolean).join('\n')
    //整篇还没配音时一次喂给EdgeTTS,语气连贯再对齐字幕(和导入整篇配音同链路)
    if (!anyVoiced && fullText && fullText.length <= 6000) {
      const voice = voiceEngine.value.slice('edge:'.length)
      progress.value = '正在整篇合成Edge配音…'
      let audio = null
      let lastErr = null
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          audio = await synthesizeEdgeTts({ text: fullText, voice, rate: edgeRate.value })
          lastErr = null
          break
        }catch (err) {
          lastErr = err
        }
      }
      if (lastErr) throw lastErr
      if (!audio?.id || !Number(audio.duration)) throw new Error('没有拿到Edge配音时长')
      progress.value = '正在对齐整篇字幕…'
      const aligned = await alignEmojiStoryWhole(audio.id, texts)
      applyWholeRows(aligned.rows || [], audio.id, aligned.duration || audio.duration)
      progress.value = `${readyVoiceCount.value}段配音和字幕已就绪`
      return
    }
    for (let index = 0; index < rows.value.length; index++) {
      if (hasVoice(rows.value[index]) && rows.value[index].cues.length) continue
      progress.value = `正在处理${index + 1}/${rows.value.length}段…`
      await generateLine(rows.value[index])
    }
    progress.value = `${readyVoiceCount.value}段配音和字幕已就绪`
  }catch (e) {
    const msg = humanError(e)
    error.value = msg
    criticalError.value = msg
    progress.value = ''
  }
  finally { busy.value = false }
}

function importAudioFor(index) {
  if (busy.value || exporting.value) return
  audioTargetIndex.value = index
  selectedIndex.value = index
  audioFileInput.value?.click()
}
async function onAudioFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (busy.value || exporting.value) return
  const index = audioTargetIndex.value
  const row = rows.value[index]
  if (!row) return
  busy.value = true; error.value = ''; result.value = null; progress.value = `正在导入第${index + 1}段音频…`
  try {
    const audio = await uploadEmojiStoryAudio(file)
    row.takeId = ''
    row.audioId = audio.id
    row.audioName = audio.name
    row.duration = Number(audio.duration || 0)
    row.cues = []
    result.value = null
    progress.value = `第${index + 1}段音频已导入，正在对齐字幕…`
    await generateLine(row)
    progress.value = `第${index + 1}段导入并完成对齐`
  }catch (e) {
    error.value = `第${index + 1}段导入失败：${humanError(e)}`
    progress.value = ''
  }finally { busy.value = false }
}

// 自己的配音：一段一个文件，按文件名顺序配到每段；整篇一条就按停顿切。
function naturalSort(files) {
  return files.slice().sort((a, b) => String(a.name).localeCompare(String(b.name), 'zh-CN', { numeric: true, sensitivity: 'base' }))
}
function pickBatchAudio() {
  if (busy.value || exporting.value) return
  if (!rows.value.length) { error.value = '先写故事，再点“拆成段落”'; return }
  rowToolsOpen.value = true
  batchAudioInput.value?.click()
}
function pickWholeAudio(mode) {
  if (busy.value || exporting.value) return
  audioMode.value = mode
  audioMoreOpen.value = false
  wholeAudioInput.value?.click()
}
function pickStoryFile() {
  if (busy.value || exporting.value) return
  storyFileInput.value?.click()
}
async function onStoryFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (busy.value || exporting.value) return
  // 已经有段落或配音时先说清楚会被替换，免得手一滑稿子和配音全没了
  if (rows.value.length && !window.confirm('导入稿子会换掉现在的分段和配音，继续吗？')) return
  busy.value = true
  error.value = ''
  progress.value = `正在读稿子${file.name}…`
  try {
    const payload = await uploadEmojiStoryText(file)
    const text = String(payload?.text || '').trim()
    if (!text) throw new Error('这份稿子里没有字')
    storyText.value = text
    rows.value = []
    selectedIndex.value = 0
    // 换稿子只是换文字，已经导入的整篇配音留着，拆完段再点一次对齐
    wholeStale.value = Boolean(wholeAudioId.value)
    splitSource.value = ''
    storySplitTotal.value = 0
    result.value = null
    progress.value = `稿子导入好了，${text.length}字，点“拆成段落”`
  } catch (err) {
    error.value = err?.message || '稿子读取失败，重试一次'
    progress.value = ''
  } finally {
    busy.value = false
  }
}
function applyVoiceRows(prepared) {
  // 换成逐段配音以后，之前那条整篇配音不再参与导出
  wholeAudioId.value = ''
  wholeDuration.value = 0
  wholeStale.value = false
  const sameShape = prepared.length === rows.value.length
    && prepared.every((item, index) => String(item.text || '').trim() === rows.value[index].text.trim())
  if (!sameShape) {
    rows.value = prepared.map((item) => newRow(String(item.text || '').trim()))
    storyText.value = prepared.map((item) => String(item.text || '').trim()).join('\n')
  }
  prepared.forEach((item, index) => {
    const row = rows.value[index]
    row.takeId = ''
    row.audioId = item.audioId
    row.audioName = item.audioName || '导入音频'
    row.duration = Number(item.duration) || 0
    row.cues = (item.cues || []).map((cue) => ({ start: Number(cue.start), end: Number(cue.end), text: cue.text }))
    rebuildMemeSlots(row)
  })
  selectedIndex.value = 0
  result.value = null
}
async function onBatchAudio(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length) return
  if (busy.value || exporting.value) return
  if (files.length !== rows.value.length) {
    error.value = `选了${files.length}个文件，段落${rows.value.length}段，两边数量要一样`
    return
  }
  if (rows.value.some((row) => hasVoice(row)) && !window.confirm('会换掉现有配音和字幕，继续？')) return
  const ordered = naturalSort(files)
  busy.value = true; error.value = ''; result.value = null
  let failed = ''
  try {
    for (let index = 0; index < ordered.length; index++) {
      progress.value = `正在导入第${index + 1}/${ordered.length}个配音…`
      try {
        const audio = await uploadEmojiStoryAudio(ordered[index])
        const row = rows.value[index]
        row.takeId = ''
        row.audioId = audio.id
        row.audioName = audio.name
        row.duration = Number(audio.duration || 0)
        row.cues = []
      }catch (e) {
        failed = failed || `第${index + 1}个没导进来：${humanError(e)}`
      }
    }
    for (let index = 0; index < rows.value.length; index++) {
      const row = rows.value[index]
      if (!row.audioId || row.cues.length) continue
      progress.value = `正在对齐第${index + 1}/${rows.value.length}段字幕…`
      try { await generateLine(row) }catch (e) { failed = failed || `第${index + 1}段没对上字幕：${humanError(e)}` }
    }
    progress.value = `${readyVoiceCount.value}/${rows.value.length}段配音和字幕就绪`
  }finally { busy.value = false; if (failed) error.value = failed }
}
function applyWholeRows(prepared, audioId, duration) {
  if (!prepared.length) throw new Error('这段配音没对出段落')
  if (prepared.length !== rows.value.length) {
    rows.value = prepared.map((item) => newRow(String(item.text || '').trim()))
    storyText.value = prepared.map((item) => String(item.text || '').trim()).join('\n')
    splitSource.value = storyText.value
    storySplitTotal.value = prepared.length
  }
  prepared.forEach((item, index) => {
    const row = rows.value[index]
    row.takeId = ''
    row.audioId = ''
    row.audioName = '整篇配音'
    row.start = Number(item.start) || 0
    row.end = Number(item.end) || row.start
    row.duration = Math.max(0.05, (Number(item.end) || 0) - (Number(item.start) || 0))
    row.cues = (item.cues || []).map((cue) => ({
      start: Number(cue.start) || 0, end: Number(cue.end) || 0, text: cue.text,
    }))
    rebuildMemeSlots(row)
  })
  wholeAudioId.value = audioId
  wholeDuration.value = Number(duration) || rows.value[rows.value.length - 1].end || 0
  wholeStale.value = false
  selectedIndex.value = 0
  result.value = null
}
async function onWholeAudioFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value || exporting.value) return
  const mode = audioMode.value
  const transcribe = mode === 'transcribe'
  if (transcribe && storyText.value.trim() && !window.confirm('会换掉现有故事文字，继续？')) return
  busy.value = true; error.value = ''; result.value = null
  try {
    progress.value = '正在收下整篇配音…'
    const audio = await uploadEmojiStoryAudio(file)
    if (transcribe) {
      progress.value = '正在听写整篇配音…'
      const data = await transcribeEmojiStoryAudio(audio.id)
      const text = String(data.text || '').trim()
      if (!text) throw new Error('没认出中文台词，检查这条配音')
      // 听写出来的稿子跟手写稿走同一套按句切，段数和字数才对得上；
      // 再用这次识别的句时间对齐，识别只花一遍时间，音频也只要一条。
      const texts = splitStoryText(text).slice(0, MAX_STORY_ROWS)
      if (!texts.length) throw new Error('没认出中文台词，检查这条配音')
      swapBans.clear()
      storyText.value = text
      rows.value = texts.map((item) => newRow(item))
      splitSource.value = text
      storySplitTotal.value = texts.length
      progress.value = `听出${texts.length}段，正在对时间…`
      const aligned = await alignEmojiStoryWhole(audio.id, texts, data.segments || [])
      applyWholeRows(aligned.rows || [], audio.id, aligned.duration || data.duration)
      progress.value = `听出${rows.value.length}段，整篇配音一条轨对好了${missingHint(aligned.issues)}`
    } else if (mode === 'align') {
      if (!rows.value.length) throw new Error('先点“拆成段落”，再对整篇配音')
      if (rows.value.some((row) => hasVoice(row) || row.cues.length) && !window.confirm('会换掉现有配音和字幕，继续？')) {
        busy.value = false
        return
      }
      progress.value = '正在听配音、给每段对时间…'
      const data = await alignEmojiStoryWhole(audio.id, rows.value.map((row) => row.text))
      applyWholeRows(data.rows || [], audio.id, data.duration)
      progress.value = `整篇${Math.round(Number(data.duration) || 0)}秒对好了，${rows.value.length}段字幕就绪${missingHint(data.issues)}`
    } else {
      if (!rows.value.length) throw new Error('先点“拆成段落”，再切整篇配音')
      progress.value = '正在按停顿切段…'
      const data = await splitEmojiStoryAudio(audio.id, rows.value.map((row) => row.text))
      applyVoiceRows(data.rows || [])
      progress.value = `${rows.value.length}段配音和字幕就绪`
    }
  }catch (e) {
    error.value = `整篇配音没处理成：${humanError(e)}`
    progress.value = ''
  }finally { busy.value = false }
}
// 稿子里有配音没念的句子时，后端会报 missing，接在提示后面让用户知道该删哪段
function missingHint(issues) {
  const item = (issues || []).find((row) => row && row.code === 'missing')
  return item && item.message ? `，${item.message}` : ''
}
// 稿子改过、段落重排以后，整篇配音还在，只要按新段落重新算一遍每段的时间
async function realignWhole() {
  if (!wholeAudioId.value || busy.value || exporting.value) return
  busy.value = true; error.value = ''
  try {
    progress.value = '正在按新段落对时间…'
    const texts = rows.value.map((row) => row.text)
    const data = await alignEmojiStoryWhole(wholeAudioId.value, texts)
    applyWholeRows(data.rows || [], wholeAudioId.value, data.duration || wholeDuration.value)
    progress.value = `整篇${Math.round(Number(data.duration) || 0)}秒重新对好了，${rows.value.length}段${missingHint(data.issues)}`
  } catch (e) {
    error.value = `重新对齐没成：${humanError(e)}`
    progress.value = ''
  } finally { busy.value = false }
}

function assetPageParams(offset = 0) {
  const params = { offset, limit: PAGE_SIZE }
  const query = search.value.trim()
  if (query) params.search = query
  if (category.value === 'favorite') params.favorite = true
  else if (category.value === 'galgame' || category.value === 'other') params.category = category.value
  return params
}
async function loadAssetPage(targetPage) {
  const seq = ++assetsLoadSeq
  assetsLoading.value = true
  error.value = ''
  try {
    const data = await listEmojiStoryAssets({
      ...assetPageParams((Math.max(1, targetPage) - 1) * PAGE_SIZE),
    })
    if (seq !== assetsLoadSeq) return false
    assets.value = data.items || []
    rememberAssets(assets.value)
    library.value = data
    assetsLoaded.value = true
    page.value = Math.max(1, targetPage)
    return true
  }catch (e) {
    if (seq === assetsLoadSeq) error.value = `表情包读取失败：${humanError(e)}`
    return false
  }finally {
    if (seq === assetsLoadSeq) assetsLoading.value = false
  }
}
function goAssetPage(targetPage) {
  const next = Math.max(1, Math.min(pageCount.value, targetPage))
  if (next === page.value || assetsLoading.value) return
  loadAssetPage(next)
}
async function ensureSelectedAssets() {
  const missing = selectedAssetIds().filter((id) => !assetFor(id))
  if (!missing.length) return true
  if (selectedAssetsPromise) return selectedAssetsPromise
  selectedAssetsPromise = (async () => {
    try {
      // 长草稿可能有几百个已选图，按200个一批取元数据，避免GET查询串过长。
      for (let index = 0; index < missing.length; index += 200) {
        const data = await listEmojiStoryAssets({ ids: missing.slice(index, index + 200) })
        rememberAssets(data.items || [])
      }
      return true
    }catch (e) {
      error.value = `已选表情信息读取失败：${humanError(e)}`
      return false
    }
  })().finally(() => { selectedAssetsPromise = null })
  return selectedAssetsPromise
}
async function openPicker(index, slotIndex = 0) {
  if (busy.value || exporting.value) return
  pickerRowIndex.value = index
  pickerSlotIndex.value = slotIndex
  selectedIndex.value = index
  previewSlotIndex.value = -1
  atPlayhead.value = false
  if (error.value === PICKER_FILTER_ERROR) error.value = ''
  pickerOpen.value = true
  await Promise.all([ensureSelectedAssets(), loadAssetPage(1)])
}
// 已经有图的段：点卡片只是选中，露出下面的理由和“换一张”，不弹取用窗挡着。
function selectRow(index) {
  if (busy.value || exporting.value) return
  stopPlay()
  selectedIndex.value = index
  previewSlotIndex.value = -1
  atPlayhead.value = false
}
// 配图区的一格：有图就选中这一段，露出下面的换图和理由，没图才开窗挑第一张。
function openSlot(cell) {
  if (busy.value || exporting.value) return
  if (cell.image) {
    selectRow(cell.rowIndex)
    return
  }
  openPicker(cell.rowIndex, Math.max(0, cell.slotIndex))
}
function chooseImage(item) {
  if (busy.value || exporting.value) return
  const row = rows.value[pickerRowIndex.value]
  if (!row) return
  if (error.value) error.value = ''
  rememberAssets([item])
  // 手动选图后这一格归人管；换掉的是 AI 排的那张，就告诉后端下次少选它。
  const multi = Array.isArray(row.memeSlots) && row.memeSlots.length
  const replaced = releaseAiPick(rows.value, unitKey(pickerRowIndex.value, multi ? pickerSlotIndex.value : -1))
  if (replaced) emojiAiReject(replaced)
  if (multi) {
    const slot = row.memeSlots[pickerSlotIndex.value]
    if (slot) slot.imageId = item.id
    if (pickerSlotIndex.value === 0) row.imageId = item.id
  } else {
    row.imageId = item.id
  }
  pickerOpen.value = false
  result.value = null
}
async function autoFill({ defaultFilter = false } = {}) {
  if (busy.value || exporting.value) return
  // 先固定当前筛选；选图器会在这之后关闭并把搜索/分类复位，不能等复位后再取图。
  const filterParams = defaultFilter ? { offset: 0 } : assetPageParams(0)
  await ensureSelectedAssets()
  for (const row of rows.value) {
    if (memeEvery.value > 0 && !row.memeSlots?.length && row.cues.length && row.duration) rebuildMemeSlots(row)
    const slots = rowSlots(row)
    if (!slots.length) {
      if (row.imageId && !assetExists(row.imageId)) row.imageId = ''
    } else {
      for (const slot of slots) if (slot.imageId && !assetExists(slot.imageId)) slot.imageId = ''
    }
  }
  const used = new Set()
  let need = 0
  for (const row of rows.value) {
    const slots = rowSlots(row)
    if (!slots.length) {
      if (!row.imageId) need++
      else used.add(row.imageId)
      continue
    }
    for (const slot of slots) {
      if (slot.imageId) used.add(slot.imageId)
      else need++
    }
  }
  if (!need) { result.value = null; return }
  // 只按当前筛选往后取到够用的张数，不再一次读整库。
  const pool = []
  let offset = 0
  while (true) {
    const data = await listEmojiStoryAssets({
      ...filterParams,
      offset,
    })
    const items = data.items || []
    if (!items.length) break
    rememberAssets(items)
    pool.push(...items)
    offset += items.length
    if (!data.hasMore) break
    if (pool.filter((item) => !used.has(item.id)).length >= need) break
  }
  if (!pool.length) {
    error.value = PICKER_FILTER_ERROR
    return
  }
  if (error.value === PICKER_FILTER_ERROR) error.value = ''
  let cursor = 0
  function pickImage() {
    for (let step = 0; step < pool.length; step++) {
      const candidate = pool[(cursor + step) % pool.length]
      if (!used.has(candidate.id)) {
        cursor = (cursor + step + 1) % pool.length
        used.add(candidate.id)
        return candidate.id
      }
    }
    const fallback = pool[cursor % pool.length]
    cursor = (cursor + 1) % pool.length
    return fallback.id
  }
  for (const row of rows.value) {
    const slots = rowSlots(row)
    if (!slots.length) {
      if (!row.imageId) row.imageId = pickImage()
      continue
    }
    for (const slot of slots) if (!slot.imageId) slot.imageId = pickImage()
    if (slots[0]?.imageId) row.imageId = slots[0].imageId
  }
  result.value = null
}
async function toggleFavorite(item) {
  try {
    const updated = await favoriteEmojiStoryAsset(item.id, !item.favorite)
    item.favorite = updated.favorite
    const next = new Map(assetCache.value)
    const cached = next.get(item.id)
    if (cached) next.set(item.id, { ...cached, favorite: updated.favorite })
    else next.set(item.id, { ...item, favorite: updated.favorite })
    assetCache.value = next
    assets.value.sort((a, b) => Number(b.favorite) - Number(a.favorite) || (a.category === 'galgame' ? -1 : 1) - (b.category === 'galgame' ? -1 : 1) || a.id.localeCompare(b.id))
  }catch (e) { error.value = `收藏失败：${humanError(e)}` }
}

async function exportDraft() {
  if (exporting.value || busy.value || aiBusy.value) return
  if (storyDirty.value) { error.value = '文字改了，先点“拆成段落”'; return }
  if (wholeStale.value) { error.value = '段落在稿子改过后重排了，先点“重新对齐整篇配音”'; return }
  if (storyOverflow.value) { error.value = `最多${MAX_STORY_ROWS}段，按句会拆成${storyOverflow.value}段，多出${storyOverflow.value - MAX_STORY_ROWS}段要删掉`; return }
  error.value = ''; result.value = null
  for (const row of rows.value) if (memeEvery.value > 0 && !row.memeSlots?.length && row.cues.length && row.duration) rebuildMemeSlots(row)
  const missingIndex = () => rows.value.findIndex((row) => {
    const slots = rowSlots(row)
    return !hasVoice(row) || !row.cues.length || !slots.length || slots.some((slot) => !slotReady(slot)) || !row.text.trim()
  })
  let missing = missingIndex()
  // 语音和字幕齐了只缺图：先按整库补一遍，导出这一步不用再点“自动补齐空段”。
  const lackingImage = rows.value.some((row) => {
    const slots = rowSlots(row)
    return !slots.length || slots.some((slot) => !slotReady(slot))
  })
  const lackingVoice = rows.value.some((row) => !hasVoice(row) || !row.cues.length || !row.text.trim())
  if (missing >= 0 && lackingImage && !lackingVoice) {
    progress.value = '缺图，先自动补齐…'
    const before = readyImageCount.value
    try { await autoFill({ defaultFilter: true }) }catch (e) { error.value = `自动补图失败：${humanError(e)}` }
    for (const row of rows.value) rebuildMemeSlots(row)
    const filled = readyImageCount.value - before
    progress.value = filled > 0 ? `补了${filled}段图` : ''
    missing = missingIndex()
  }
  if (missing >= 0) { error.value = `第${missing + 1}段还缺配音、字幕或表情包`; selectedIndex.value = missing; return }
  exporting.value = true
  try {
    result.value = await buildEmojiStoryDraft({
      draftType: draftType.value,
      name: draftName.value.trim() || draftTypeConfig.value.label,
      destination: destination.value.trim(),
      subtitleSize: subtitleSize.value,
      emojiScale: emojiScale.value,
      rows: rows.value,
      whole: Boolean(wholeAudioId.value),
      audioId: wholeAudioId.value || '',
    })
  }catch (e) {
    const msg = `导出失败：${humanError(e)}`
    error.value = msg
    criticalError.value = msg
  }
  finally { exporting.value = false }
}
async function openResult() { if (result.value?.path) await openFolder(result.value.path) }

// ---------- AI 排表情 ----------
function note(message, warn = false) {
  aiNotice.value = message
  aiNoticeWarn.value = warn
}
async function refreshAiStatus() {
  try {
    aiStatus.value = await emojiAiStatus()
  }catch (e) {
    aiStatus.value = null
    throw e
  }
}
// 没认过的表情先认一遍：每次请求最多认一批，进度写在“AI排表情”按钮上。
// 新库文件名自带情绪和字面，没接模型也能排，不用先认图。
async function ensureLearned() {
  if (!aiStatus.value) await refreshAiStatus()
  if (!aiStatus.value.configured) { aiProgress.value = '正在排表情…'; return }
  for (let round = 0; aiStatus.value.remaining > 0 && round < 60; round++) {
    const { known, total } = aiStatus.value
    aiProgress.value = `正在认表情${known}/${total}`
    const learned = await emojiAiLearn()
    await refreshAiStatus()
    // 这一轮一张都没认出来：多半是模型看不了图，拿着已认的先排，别卡死。
    if (!learned.learned) break
  }
  aiProgress.value = '正在排表情…'
}
function summarize(outcome, applied, extra = '') {
  const withText = Number(outcome.withText) || 0
  // 没接模型或模型不通时，后端按文件名里的情绪排，别把成绩说成 AI 挑的。
  if (outcome.engine === 'local') {
    const head = outcome.modelError
      ? `模型那边出错（${outcome.modelError}）。先按文件名里的情绪排了。`
      : '按文件名里的情绪排好了。'
    return `${head}${applied}格配上了，其中${withText}格是带字的。${extra}哪张不合适，点那格的“换一张”。`
  }
  const parts = [`排好了。${applied}格里${withText}格是带字的。`]
  if (outcome.fallback) parts.push(`${outcome.fallback}格没挑到贴的，按情绪配了。`)
  if (extra) parts.push(extra)
  parts.push('哪张不合适，点那格的“换一张”。')
  return parts.join('')
}
function showAiError(e) {
  if (e?.message === NOT_CONFIGURED) {
    note('还没接AI。到设置页的“AI接口”里填上API Key再来排。', true)
    return
  }
  if (NO_VISION.some((mark) => String(e?.message || '').includes(mark))) {
    note('这个模型看不了图。到设置页换一个能看图的模型再排。', true)
    return
  }
  note(e?.message || 'AI排表情失败', true)
}
async function aiArrangeAll() {
  if (aiBusy.value || busy.value || exporting.value) return
  try { await refreshAiStatus() }catch { aiStatus.value = null }
  if (aiStatus.value && !aiStatus.value.configured) {
    //没接AI模型时自动降级为按默认规则补齐空段,并用非阻断提示告知用户
    await autoFill()
    const msg = '没接AI模型，已自动补齐空段（可在设置里配AI）'
    note(msg, true)
    ui.showToast(msg)
    return
  }
  doArrange()
}
async function doArrange() {
  await ensureSelectedAssets()
  if (!buildArrangeUnits(rows.value, rowSlots).length) {
    note('每段都有图了。想换哪张，点那格的“换一张”。')
    return
  }
  aiBusy.value = true; error.value = ''; result.value = null; aiNotice.value = ''
  try {
    await ensureLearned()
    let extra = ''
    // 接了模型就先让它按台词内容分镜，换图节奏不按句数写死。
    if (aiStatus.value?.configured) {
      try {
        const out = await emojiAiPlan(rows.value.map((row) => ({
          id: row.id, cues: (row.cues || []).map((cue) => ({ text: cue.text })),
        })))
        const beaten = applyBeats(rows.value, out?.cuts || [])
        if (beaten.slots) extra = `按内容分了${beaten.slots}张图。`
      }catch {
        extra = '分镜没算出来，按默认节奏排了。'
      }
    }
    const units = buildArrangeUnits(rows.value, rowSlots)
    const outcome = await emojiAiArrange(units.map((unit) => ({ ...unit, exclude: swapBans.get(unit.id) || [] })))
    const excluded = Object.fromEntries(units.map((unit) => [unit.id, swapBans.get(unit.id) || []]))
    const applied = applyAiPicks(rows.value, outcome.picks || [], excluded)
    await ensureSelectedAssets()
    note(summarize(outcome, applied, extra), Boolean(outcome.modelError))
  }catch (e) {
    showAiError(e)
  }finally {
    aiBusy.value = false; aiProgress.value = ''
  }
}
async function aiSwap(rowIndex, slotIndex) {
  if (aiBusy.value || busy.value || exporting.value) return
  // 没配音的段只有一格，图挂在段落上；有配音的段每格的图挂在格子上。
  const row = rows.value[rowIndex]
  const multi = Boolean(row?.memeSlots?.length)
  const id = unitKey(rowIndex, multi ? slotIndex : -1)
  const target = targetOf(rows.value, id)
  if (!target) return
  const holder = target.slot || target.row
  const text = slotText(target.row, target.slot || { start: 0, end: 0 })
  if (!text) return
  const previous = holder.imageId
  const bans = [...(swapBans.get(id) || [])]
  if (previous && !bans.includes(previous)) bans.push(previous)
  swapBans.set(id, bans.slice(-40))
  if (previous) emojiAiReject(previous)
  aiBusy.value = true; error.value = ''; aiNotice.value = ''
  try {
    await ensureLearned()
    const outcome = await emojiAiArrange([{ id, text, exclude: bans }])
    const applied = applyAiPicks(rows.value, outcome.picks || [], { [id]: bans })
    if (!applied) throw new Error('没挑到别的表情。能用的都被换过了')
    await ensureSelectedAssets()
    selectedIndex.value = rowIndex
    result.value = null
    note(`换好了。${outcome.picks[0].reason || ''}`)
  }catch (e) {
    showAiError(e)
  }finally {
    aiBusy.value = false; aiProgress.value = ''
  }
}

// AI 接口的配置整块搬去设置页了（r43）；这里只留排表情的流程。
// 用户点上面的“AI接口”按钮就跳设置页填模型。

function useDefaultDraftDir() {
  if (!defaultDraftDir.value) return
  destination.value = defaultDraftDir.value
  draftDirMissing.value = false
  draftDirNotice.value = ''
}

/** 失焦时问一句后端：这个目录在本机到底在不在。浏览器看不到文件系统，只能这么核。 */
async function verifyDraftDir() {
  const typed = destination.value.trim()
  draftDirNotice.value = ''
  if (!typed) { draftDirMissing.value = false; return }
  try {
    const info = await checkDraftDirectory(typed)
    draftDirMissing.value = info?.exists === false
    if (!defaultDraftDir.value && info?.defaultDirectory) defaultDraftDir.value = info.defaultDirectory
  } catch { draftDirMissing.value = false }
}

/** 打开页面时对一次账：同一个人在别的电脑上打开，旧路径多半是不存在的。 */
async function syncDraftDir() {
  const typed = destination.value.trim()
  if (!defaultDraftDir.value) {
    await verifyDraftDir()
    return
  }
  if (!typed) { destination.value = defaultDraftDir.value; return }
  if (typed === defaultDraftDir.value) { draftDirMissing.value = false; return }
  try {
    const info = await checkDraftDirectory(typed)
    if (info?.exists === false) {
      destination.value = defaultDraftDir.value
      draftDirMissing.value = false
      draftDirNotice.value = '上次填的目录在这台电脑上找不到，已改回默认目录'
    }
  } catch { /* 核不了就按填的原样走，导出时后端还会拦一次 */ }
}

// 页面切走就别让预览时钟继续跑
onBeforeUnmount(() => { stopPlay() })
onMounted(async () => {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
    if (typeof saved?.storyText === 'string') storyText.value = saved.storyText
    if (Array.isArray(saved?.rows)) {
      rows.value = saved.rows.map((row) => {
        const safeRow = row && typeof row === 'object' && !Array.isArray(row) ? row : {}
        const text = typeof safeRow.text === 'string' ? safeRow.text : String(safeRow.text ?? '')
        const base = newRow(text)
        const duration = Number(safeRow.duration)
        return {
          ...base,
          id: typeof safeRow.id === 'string' && safeRow.id ? safeRow.id : base.id,
          takeId: typeof safeRow.takeId === 'string' ? safeRow.takeId : '',
          audioId: typeof safeRow.audioId === 'string' ? safeRow.audioId : '',
          audioName: typeof safeRow.audioName === 'string' ? safeRow.audioName : '',
          duration: Number.isFinite(duration) && duration > 0 ? duration : 0,
          cues: Array.isArray(safeRow.cues) ? safeRow.cues.map(normalizeCue).filter(Boolean) : [],
          imageId: typeof safeRow.imageId === 'string' ? safeRow.imageId : '',
          aiPick: typeof safeRow.aiPick === 'string' ? safeRow.aiPick : '',
          aiReason: typeof safeRow.aiReason === 'string' ? safeRow.aiReason : '',
          memeSlots: Array.isArray(safeRow.memeSlots) ? safeRow.memeSlots.map(normalizeSlot).filter(Boolean) : [],
          start: Number.isFinite(Number(safeRow.start)) ? Number(safeRow.start) : 0,
          end: Number.isFinite(Number(safeRow.end)) ? Number(safeRow.end) : 0,
        }
      })
      if (typeof saved?.wholeAudioId === 'string') wholeAudioId.value = saved.wholeAudioId
      if (Number.isFinite(Number(saved?.wholeDuration))) wholeDuration.value = Number(saved.wholeDuration)
      if (typeof saved?.wholeStale === 'boolean') wholeStale.value = saved.wholeStale
      // 旧草稿万一只留下 rows、没有 storyText，主文本框会空着，storyDirty 永远为真；
      // 用段落文字把主文本补回来，避免“看得见段落却导不出去”。
      if (!storyText.value.trim() && rows.value.length) storyText.value = rows.value.map((row) => row.text).join('\n')
      if (rows.value.length) splitSource.value = storyText.value
      storySplitTotal.value = rows.value.length
    }
    if (typeof saved?.draftName === 'string') draftName.value = saved.draftName
    if (typeof saved?.destination === 'string') destination.value = saved.destination
    if (voiceEngineOptions.some((item) => item.value === saved?.voiceEngine)) voiceEngine.value = saved.voiceEngine
    if (edgeRateOptions.some((item) => item.value === saved?.edgeRate)) edgeRate.value = saved.edgeRate
    if (draftTypes.some((item) => item.id === saved?.draftType)) draftType.value = saved.draftType
    if ([5, 6, 7].includes(saved?.subtitleSize)) subtitleSize.value = saved.subtitleSize
    if ([0, 1, 2].includes(saved?.memeEvery)) memeEvery.value = saved.memeEvery
    if (Number.isFinite(saved?.emojiScale) && saved.emojiScale >= 0.1 && saved.emojiScale <= 1.2
        && Math.abs(saved.emojiScale - EMOJI_SCALE_LEGACY) > 0.001) emojiScale.value = saved.emojiScale
    memeEveryApplied.value = memeEvery.value
    for (const row of rows.value) if (row.cues?.length && !row.memeSlots?.length) rebuildMemeSlots(row)
  }catch { /* 损坏的本地草稿不阻断空白页 */ }
  //冷启动时后端可能刚起好,非单测环境重试最多3次再报未连接
  const maxTries = import.meta.env.MODE === 'test' ? 1 : 4
  for (let i = 0; i < maxTries; i++) {
    try {
      const options = await getExportOptions()
      defaultDraftDir.value = options.draftDirectory || ''
      if (!destination.value) destination.value = defaultDraftDir.value
      await syncDraftDir()
      break
    }catch {
      if (i === maxTries - 1) error.value = '本地服务未连接，重启软件试试'
      else await new Promise((r) => setTimeout(r, 400 * (i + 1)))
    }
  }
  // 空白草稿不读表情库；旧草稿只按已选图片ID补元数据，不拉整库。
  if (rows.value.length) await ensureSelectedAssets()
  try { await refreshAiStatus() }catch { /* 没接模型或后端没起来都不挡页面 */ }
})
</script>

<style scoped>
.emoji-export {
  --export-surface: #102239;
  --export-well: #081423;
  --export-deep: #050b13;
  --export-panel: #0b1a2b;
  --export-map: #030810;
  --export-line: #142a41;
  --export-thumb: #102235;
  --export-thumb-ink: #3d566e;
  --export-audio-ink: #cfeaff;
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 100%;
  max-width: 1680px;
  margin: 0 auto;
}

.export-head {
  display: flex;
  align-items: center;
  gap: 12px;
  /* 窄窗口下页头会折成两行。min-height 写死后 flex 列允许它被压到 40px，
     第二行的按钮就溢出压到下面的面板标题上，所以这里不许压缩。 */
  flex-shrink: 0;
  min-height: 40px;
  flex-wrap: wrap;
}
.export-headline {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}
.export-title {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.draft-type-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.draft-type-field {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}
.draft-type-field .n-select {
  width: 168px;
}
.draft-type-note {
  color: var(--faint);
  font-size: 13px;
  line-height: 1.5;
}
.page-sub {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}
.export-state {
  /* 和草稿类型那一行的下拉框齐平（下拉框 32px 高），不再吊在副标题旁边 */
  align-self: flex-end;
  padding-left: 12px;
  border-left: 1px solid var(--border-soft);
  color: var(--faint);
  font-size: 13px;
  line-height: 32px;
  white-space: nowrap;
}
.head-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
}

.panel-section {
  min-width: 0;
}
.export-card {
  background: var(--export-surface);
  border: 0;
  border-radius: 12px;
  padding: 20px;
}
.panel-section h2,
.export-card h2 {
  margin: 0;
  font-size: 16px;
  line-height: 1.3;
}
.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}
/* 窄栏里标题和按钮挤一行会把标题压成竖排，改上下排 */
.content-column .section-head {
  flex-direction: column;
  gap: 10px;
}
.content-column .section-head h2 {
  white-space: nowrap;
}
.section-title {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.section-title > div {
  min-width: 0;
}
.hint {
  display: block;
  margin-top: 3px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}
.section-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
/* 左栏窄：标题说明单独占一行，状态和批量操作放到第二行，避免说明被挤成竖排。 */
.rows-card .section-head {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
}
.rows-card .section-actions {
  justify-content: space-between;
}
.rows-card .section-actions .n-button {
  flex: 1 1 auto;
}
.voice-picker-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.voice-picker-field {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 180px;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}
.voice-picker-field.rate-field {
  flex: 0 0 112px;
}
.voice-picker-field :deep(.n-select) {
  min-width: 0;
  flex: 1 1 auto;
}
.voice-picker-hint {
  color: var(--faint);
  font-size: 12px;
  white-space: nowrap;
}
.result-modal-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.result-summary {
  margin: 0;
  font-size: 14px;
}
.result-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

/* 右栏更窄：配图标题和说明先占满一行，数量与按钮放第二行，避免说明被按钮挤成竖排。 */
.side-column .assign-card .section-head,
.side-column .assign-card .slot-head {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
}
.side-column .assign-card .section-actions,
.side-column .assign-card .slot-actions {
  justify-content: space-between;
}

.story-card .n-input,
.export-settings .n-input,
.export-settings .n-select {
  width: 100%;
}
.story-card .n-input textarea {
  min-height: 160px;
  font-size: 14px;
  line-height: 1.65;
}
.story-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 4px 12px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid rgba(105, 184, 239, 0.1);
  color: var(--faint);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
/* 自己的配音：入口贴着段落列表，窄栏里说明在上、主按钮独占一行。 */
.voice-entry {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  margin: 0 0 12px;
  padding: 10px 12px;
  border: 1px dashed rgba(105, 184, 239, 0.22);
  border-radius: 8px;
  background: rgba(105, 184, 239, 0.05);
}
.voice-entry-copy {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 3px;
}
.voice-entry-copy span {
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
}
.voice-entry-copy small {
  color: var(--faint);
  font-size: 12px;
  line-height: 1.4;
}
.voice-entry .n-button {
  width: 100%;
}
/* 收起/展开、逐段改动这类次要开关居中放一行字，不跟主按钮抢宽度 */
.voice-entry .voice-more,
.voice-entry .row-tools-toggle {
  align-self: center;
  width: auto;
  color: var(--muted);
}
/* 整篇配音的另两种用法：点了“更多方式”才展开，说明在左、选音频在右 */
.voice-extra {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid rgba(105, 184, 239, 0.14);
}
.voice-extra-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.voice-extra-copy {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}
.voice-extra-copy span {
  color: var(--text);
  font-size: 13px;
}
.voice-extra-copy small {
  color: var(--faint);
  font-size: 12px;
  line-height: 1.4;
}
.voice-extra .n-button {
  flex: none;
  width: auto;
}
.dirty-hint {
  color: var(--gold);
  font-weight: 600;
}

.work-grid {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr) 360px;
  gap: 0;
  align-items: stretch;
  width: 100%;
  height: clamp(560px, calc(100vh - 190px), 860px);
  margin-top: 2px;
  flex-shrink: 0;
  overflow: hidden;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--export-deep);
  box-sizing: border-box;
}
.content-column,
.stage-column,
.side-column {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
  min-height: 0;
  padding: 18px;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.content-column,
.side-column {
  background: var(--export-panel);
}
.content-column {
  border-right: 1px solid var(--border-strong);
}
.side-column {
  border-left: 1px solid var(--border-strong);
}
.stage-column {
  background: var(--export-deep);
}
.content-column > .panel-section + .panel-section,
.side-column > .panel-section + .panel-section {
  padding-top: 18px;
  border-top: 1px solid rgba(105, 184, 239, 0.1);
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
  border: 0;
}

.panel-empty {
  padding: 16px;
  border: 1px dashed var(--border-strong);
  border-radius: 8px;
  color: var(--faint);
  font-size: 13px;
  line-height: 1.7;
}
.empty-guide {
  flex: 1;
  display: grid;
  place-content: center;
  min-height: 180px;
  text-align: center;
}

.timeline-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.timeline-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.timeline-head h2 {
  margin: 0;
  font-size: 16px;
}
.timeline-ruler {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 0 0 0 58px;
  color: var(--faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.timeline-ruler span:first-child::before,
.timeline-ruler span:last-child::before {
  content: "";
  display: inline-block;
  width: 1px;
  height: 7px;
  margin-right: 6px;
  background: var(--border-soft);
  vertical-align: middle;
}

.draft-map {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: var(--export-map);
  border: 1px solid var(--export-line);
  border-radius: 8px;
}
.draft-track {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr) 64px;
  gap: 10px;
  align-items: center;
}
.track-name {
  color: var(--text);
  font-size: 13px;
}
.track-rail {
  display: flex;
  align-items: center;
  gap: 3px;
  height: 30px;
  padding: 3px;
  border-radius: 5px;
  background: var(--export-panel);
  overflow: hidden;
}
.track-block {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1 1 0;
  height: 24px;
  min-width: 0;
  border-radius: 3px;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
/* 段太多时整条并成一块，别把“第几段”挤成一串数字 */
.track-block.band {
  flex: 1;
  justify-content: flex-start;
  padding: 0 10px;
  font-size: 12px;
}
.track-rail.dense {
  gap: 1px;
}
.track-rail.dense .track-block {
  font-size: 0;
  border-radius: 1px;
}
.track-rail.dense .track-block.band {
  font-size: 12px;
}
.track-bg {
  flex: 1;
  background: rgba(255, 255, 255, 0.06);
  color: var(--text);
}
.track-media {
  background: rgba(105, 184, 239, 0.1);
  color: var(--accent-bright);
}
.track-audio {
  background: rgba(105, 184, 239, 0.16);
  color: var(--export-audio-ink);
}
.track-audio.empty {
  background: rgba(255, 255, 255, 0.04);
  color: var(--faint);
}
.track-caption {
  background: rgba(224, 176, 84, 0.12);
  color: var(--gold);
}
.track-meta {
  color: var(--faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-align: right;
  white-space: nowrap;
}
.draft-map-note {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.story-rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.story-row {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 8px;
  padding: 10px 12px;
  border-left: 2px solid transparent;
  border-radius: 6px;
  background: var(--export-well);
  content-visibility: auto;
  contain-intrinsic-size: auto 92px;
}
.story-row.selected {
  border-left-color: var(--accent);
  background: rgba(105, 184, 239, 0.07);
}
.story-row .n-input textarea {
  min-height: 44px;
  font-size: 14px;
  line-height: 1.55;
  resize: none;
}
.row-number {
  padding-top: 1px;
  color: var(--faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-align: center;
}
.row-status {
  grid-column: 2;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
}
.row-status .done {
  color: var(--safe);
}
.row-status .todo {
  color: var(--muted);
}
.row-status audio {
  height: 30px;
  width: 100%;
  max-width: 100%;
  flex: 1 1 100%;
}
.row-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}

.assign-note {
  margin: 0 0 8px;
  color: var(--muted);
  font-size: 12px;
}
.assign-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.assign-item {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 6px;
  text-align: left;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: var(--export-well);
  color: var(--text);
  cursor: pointer;
  content-visibility: auto;
  contain-intrinsic-size: auto 54px;
}
.assign-item:hover {
  border-color: var(--border);
}
.assign-item.selected {
  border-color: var(--accent);
}
.assign-preview {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex: none;
  background: var(--mat-dark);
  border-radius: 4px;
  overflow: hidden;
  color: var(--faint);
}
.assign-preview img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.assign-copy {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.assign-copy b {
  font-size: 13px;
  font-weight: 500;
}
.assign-copy small {
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.assign-copy em {
  color: var(--accent-bright);
  font-style: normal;
  font-variant-numeric: tabular-nums;
}
.slot-editor {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid rgba(105, 184, 239, 0.1);
}
.slot-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.slot-head h3 {
  margin: 0 0 4px;
  font-size: 13px;
  font-weight: 600;
}
.slot-actions {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}
.slot-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(92px, 1fr));
  gap: 8px;
  margin-top: 9px;
}
.slot-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 5px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--export-well);
  color: var(--text);
  cursor: pointer;
  min-width: 0;
  transition: border-color var(--dur-fast) var(--ease), background-color var(--dur-fast) var(--ease);
}
.slot-card:hover:not(:disabled),
.slot-card.active {
  border-color: var(--accent);
}
.slot-card:disabled {
  opacity: 0.45;
  cursor: default;
}
.slot-time {
  color: var(--muted);
  font-size: var(--fs-caption);
  font-variant-numeric: tabular-nums;
}
.slot-card img,
.slot-card :deep(.app-icon) {
  width: 100%;
  height: 52px;
  object-fit: contain;
  color: var(--faint);
  background: var(--mat-dark);
  border-radius: 4px;
}
.slot-card small {
  color: var(--muted);
  font-size: var(--fs-caption);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.slot-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.slot-cell .slot-card {
  flex: 1;
}
.slot-reason {
  color: var(--accent-bright);
  font-size: var(--fs-caption);
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.slot-swap {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: var(--btn-xs);
  padding: 3px 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: var(--fs-caption);
  line-height: 1.4;
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease), background-color var(--dur-fast) var(--ease);
}
.slot-swap:hover:not(:disabled) {
  border-color: var(--accent);
  background: var(--accent-faint);
  color: var(--text);
}
.slot-swap:disabled {
  opacity: 0.4;
  cursor: default;
}
.ai-line {
  margin: 8px 0 0;
  color: var(--faint);
  font-size: 12px;
  line-height: 1.5;
}

.ai-notice {
  margin: 8px 0 0;
  color: var(--accent-bright);
  font-size: 12px;
  line-height: 1.5;
}

.ai-notice.warn {
  color: var(--danger);
}

/* 预览头部：标题和那三个播放按钮。窄了就把按钮换行，别把标题挤成竖排。 */
.preview-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}
.preview-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.play-clock {
  color: var(--faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.play-bar {
  position: relative;
  height: 4px;
  margin-top: 10px;
  border-radius: 2px;
  background: var(--export-panel);
  overflow: hidden;
}
.play-bar.ready {
  cursor: pointer;
}
.play-bar span {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  border-radius: 2px;
  background: var(--accent-bright);
  transition: width 0.1s linear;
}
/* 播放时字幕在底部大字，和成片里那一条对应 */
.play-caption {
  max-width: 90%;
  letter-spacing: 0.5px;
}
/* 时间轴画面轨：一格一张缩略图，宽度按这一段时长 */
.filmstrip {
  gap: 2px;
  overflow-x: auto;
  scrollbar-width: thin;
}
.film-cell {
  flex: 1 0 34px;
  min-width: 34px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 2px;
  overflow: hidden;
  background: var(--export-thumb);
  color: var(--export-thumb-ink);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}
.film-cell img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.film-cell.blank :deep(.app-icon) {
  width: 12px;
  height: 12px;
}
.film-cell.active {
  box-shadow: 0 0 0 1px var(--accent-bright);
}
.filmstrip.dense .film-cell {
  flex: 1 1 0;
  min-width: 0;
  border-radius: 1px;
}
.preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.video-preview {
  position: relative;
  aspect-ratio: 16 / 9;
  margin-top: 12px;
  background: var(--mat-dark);
  border-radius: 7px;
  overflow: hidden;
  display: grid;
  place-items: center;
}
.video-preview img {
  position: absolute;
  left: 50%;
  top: 9.72%;
  width: 100%;
  height: 55.56%;
  transform: translateX(-50%);
  object-fit: contain;
  padding: 0;
  box-sizing: border-box;
}
.video-preview p {
  position: absolute;
  left: 5%;
  right: 5%;
  bottom: 4%;
  margin: 0;
  color: var(--text);
  font-weight: 600;
  line-height: 1.35;
  text-align: center;
  -webkit-text-stroke: 1px var(--mat-dark);
  paint-order: stroke fill;
}
.cue-preview {
  position: absolute;
  left: 4%;
  right: 4%;
  bottom: 3%;
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 46%;
  overflow: hidden;
  pointer-events: none;
}
.cue-preview .cue-line {
  display: flex;
  gap: 6px;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.42);
  color: rgba(255, 255, 255, 0.82);
  font-size: var(--fs-caption);
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cue-preview .cue-line i {
  flex: none;
  color: var(--accent-bright);
  font-style: normal;
  font-variant-numeric: tabular-nums;
}
.preview-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  color: var(--faint);
  font-size: 13px;
  text-align: center;}
.preview-placeholder :deep(.app-icon) {
  width: 24px;
  height: 24px;
  color: var(--muted);
}
.preview-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 10px;
  color: var(--faint);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.export-settings {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.settings-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}
.settings-head .hint {
  margin: 0;
}
.export-settings label {
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}
.setting-note {
  margin: -2px 0 0;
  padding: 0 0 12px;
  border-bottom: 1px solid rgba(105, 184, 239, 0.1);
  color: var(--muted);
  font-size: 13px;
  line-height: 1.65;
  text-wrap: pretty;
}
.export-settings > .hint {
  margin: -2px 0 0;
}
/* 草稿目录那行说明是整个设置卡的最后一行，不要下边框，字再小一号 */
.setting-note.draft-dir-note {
  margin-top: 6px;
  padding-bottom: 0;
  border-bottom: none;
  color: var(--faint);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.setting-note.draft-dir-note.warn {
  color: var(--gold);
}
.use-default-btn {
  flex: none;
  color: var(--accent);
  font-size: 12px;
}

.result-box {
  font-size: 13px;
}
.result-box .n-alert-body__content {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.result-warn {
  color: var(--gold);
  font-size: 12px;
  line-height: 1.45;
}
.progress-line,
.error-banner {
  margin: 0;
  font-size: 13px;
}

.emoji-picker :deep(.n-card__content) {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}
.picker-tools,
.pagination {
  display: flex;
  align-items: center;
  gap: 10px;
}
.picker-sub {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}
.pager {
  justify-content: center;
  flex-wrap: wrap;
  gap: 6px;
}
.picker-tools .search-input {
  flex: 1;
}
.picker-tools .picker-category {
  width: 150px;
}
.emoji-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(125px, 1fr));
  gap: 10px;
  min-height: 0;
  overflow: auto;
  padding: 2px;
}
.emoji-item {
  min-width: 0;
}
.emoji-select {
  width: 100%;
  aspect-ratio: 1;
  padding: 5px;
  border: 2px solid transparent;
  border-radius: 9px;
  background: var(--bg-soft);
  cursor: pointer;
}
.emoji-item.used .emoji-select {
  border-color: var(--accent);
}
.emoji-select img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.emoji-item > div {
  display: flex;
  align-items: center;
  gap: 4px;
}
.emoji-item span {
  flex: 1;
  min-width: 0;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.favorite-button,
.icon-button {
  border: 0;
  background: none;
  color: var(--muted);
  cursor: pointer;
}
.favorite-button {
  display: grid;
  place-items: center;
  width: var(--btn-xs);
  height: var(--btn-xs);
  padding: 0;
}
.favorite-button :deep(.app-icon) {
  width: 15px;
  height: 15px;
}
.favorite-button.active {
  color: var(--gold);
}
.pagination {
  justify-content: center;
}
.empty-picker {
  margin: 0;
  padding: 24px;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

@media (max-width: 1450px) {
  .work-grid {
    grid-template-columns: 280px minmax(0, 1fr) 300px;
  }
}
@media (max-width: 1320px) {
  .work-grid {
    grid-template-columns: 250px minmax(0, 1fr) 280px;
  }
}
@media (max-width: 1240px) {
  .work-grid {
    grid-template-columns: 240px minmax(0, 1fr) 270px;
  }
}
@media (max-width: 1050px) {
  .work-grid {
    grid-template-columns: 1fr;
    min-height: 0;
    height: auto;
    overflow: visible;
  }
  .content-column,
  .stage-column,
  .side-column {
    overflow: visible;
  }
  .content-column,
  .side-column {
    border: 0;
    border-top: 1px solid var(--border-strong);
  }
  .content-column {
    border-top: 0;
  }
  .side-column {
    display: flex;
  }
}
@media (max-width: 650px) {
  .side-column {
    display: flex;
  }
  .export-head {
    align-items: flex-start;
  }
  .head-actions {
    width: 100%;
    margin-left: 0;
  }
  .head-actions .n-button {
    flex: 1;
  }
  .export-state {
    display: none;
  }
  .section-head {
    flex-direction: column;
    align-items: stretch;
  }
  .section-actions {
    justify-content: space-between;
  }
  .draft-track {
    grid-template-columns: 42px minmax(0, 1fr);
  }
  .track-meta {
    display: none;
  }
  .story-foot {
    flex-direction: column;
    gap: 3px;
  }
  .story-foot span:last-child {
    text-align: left;
  }
  .picker-tools {
    flex-wrap: wrap;
  }
  .emoji-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .assign-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .row-status audio {
    min-width: 150px;
  }
}
</style>

