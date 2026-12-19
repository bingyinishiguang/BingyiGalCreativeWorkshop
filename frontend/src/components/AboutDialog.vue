<!-- 关于弹窗：顶栏右上角信息按钮点开，展示应用版本、版权与检查更新。 -->
<template>
  <n-modal
    :show="show"
    preset="card"
    class="about-dialog"
    title="关于"
    :bordered="false"
    style="width: 440px; max-width: calc(100vw - 40px)"
    aria-label="关于"
    @update:show="(v) => emit('update:show', v)"
  >
    <p v-if="brandLoading" class="muted">正在读取版本…</p>
    <p v-else-if="brandError" class="error">{{ brandError }}</p>
    <div v-else-if="brand" class="about-hero">
      <img :src="appIcon" alt="" class="about-icon" />
      <div class="about-lines">
        <p class="about-name-row">
          <b>{{ brand.appName }}</b>
          <n-tag v-if="brand.version" size="small" round>版本{{ brand.version }}</n-tag>
        </p>
        <p v-if="brand.tagline" class="muted about-meta">{{ brand.tagline }}</p>
        <p v-if="brand.copyright" class="muted about-copy">{{ brand.copyright }}</p>
      </div>
    </div>

    <div v-if="brand" class="about-facts">
      <div class="about-badges">
        <n-tag size="small" type="success" round>完全免费</n-tag>
        <n-tag size="small" type="info" round>{{ brand.license ? `${brand.license}开源` : '已开源' }}</n-tag>
      </div>
      <p class="muted about-desc">本软件完全免费且已在GitHub开源，不含任何游戏版权素材与付费功能。</p>
      <div class="about-links">
        <a href="https://xiaoyispace.top/bgcw/" target="_blank" rel="noopener">官方网站</a>
        <a v-if="brand.sourceUrl" :href="brand.sourceUrl" target="_blank" rel="noopener">GitHub仓库</a>
      </div>
    </div>

    <div v-if="brand" class="update-block">
      <div class="update-row">
        <n-button :disabled="updateChecking" @click="checkForUpdate">
          {{ updateChecking ? '检查中…' : '检查更新' }}
        </n-button>
        <span v-if="updateMessage" class="update-status" :class="updateMessageOk ? 'ok' : 'error'" role="status" aria-live="polite">{{ updateMessage }}</span>
      </div>
      <p v-if="updateResult?.available && updateResult.notes" class="update-notes">更新说明：{{ updateResult.notes }}</p>
      <div v-if="updateResult?.available" class="update-actions">
        <n-button v-if="updateResult.url" type="primary" @click="openDownloadPage">打开下载页</n-button>
        <span v-else class="muted update-status">服务器没给下载地址</span>
      </div>
    </div>
  </n-modal>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { NButton, NModal, NTag } from 'naive-ui'
import { getBrand } from '../api/brand.js'
import { checkUpdate, openUpdateDownload } from '../api/update.js'
import { humanError } from '../utils/humanError.js'

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show'])

const appIcon = '/app-icon.png'

const brand = ref(null)
const brandLoading = ref(false)
const brandError = ref('')

const updateChecking = ref(false)
const updateMessage = ref('')
const updateMessageOk = ref(true)
const updateResult = ref(null)

async function loadBrand() {
  if (brand.value || brandLoading.value) return
  brandLoading.value = true
  brandError.value = ''
  try {
    brand.value = await getBrand()
  } catch (error) {
    brandError.value = `版本信息读不到：${humanError(error)}`
  } finally {
    brandLoading.value = false
  }
}

function updateFailureText(error) {
  if (error === 'not_configured') return '还没有配置更新地址'
  return error ? `检查失败：${error}` : '检查失败，再试一次'
}

async function checkForUpdate() {
  if (updateChecking.value) return
  updateChecking.value = true
  updateMessage.value = ''
  updateResult.value = null
  try {
    const result = await checkUpdate()
    updateResult.value = result
    if (result?.error) {
      updateMessageOk.value = false
      updateMessage.value = updateFailureText(result.error)
    } else if (result?.available) {
      updateMessageOk.value = true
      updateMessage.value = `服务器上有新版本${result.remoteVersion}`
    } else {
      updateMessageOk.value = true
      updateMessage.value = result?.remoteVersion
        ? `已是最新版本${result.remoteVersion}`
        : '已是最新版本'
    }
  } catch (error) {
    updateMessageOk.value = false
    updateMessage.value = updateFailureText(error.message)
  } finally {
    updateChecking.value = false
  }
}

async function openDownloadPage() {
  try {
    const result = await openUpdateDownload()
    if (result?.opened) {
      updateMessageOk.value = true
      updateMessage.value = '已在浏览器打开下载页'
    } else {
      updateMessageOk.value = false
      updateMessage.value = result?.reason === 'no_url'
        ? '服务器还没给出下载地址'
        : '先检查更新再打开下载页'
    }
  } catch (error) {
    updateMessageOk.value = false
    updateMessage.value = `打开下载页失败：${humanError(error)}`
  }
}

watch(() => props.show, (open) => {
  if (open) void loadBrand()
})

onMounted(() => {
  if (props.show) void loadBrand()
})
</script>

<style scoped>
.muted {
  color: var(--muted);
}

.error {
  color: var(--danger);
}

.ok {
  color: var(--safe);
}

.about-hero {
  display: flex;
  align-items: center;
  gap: 14px;
}

.about-icon {
  width: 48px;
  height: 48px;
  flex-shrink: 0;
  border-radius: var(--radius-md);
  object-fit: cover;
}

.about-lines {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.about-lines p {
  margin: 0;
}

.about-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.about-name-row b {
  font-size: var(--fs-title);
  font-weight: 600;
  color: var(--text);
}

.about-meta {
  font-size: var(--fs-body-sm);
}

.about-copy {
  font-size: var(--fs-caption);
  color: var(--faint);
}

.about-facts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border-soft);
}

.about-badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.about-desc {
  margin: 0;
  font-size: var(--fs-body-sm);
  line-height: 1.6;
}

.about-links {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-size: var(--fs-body-sm);
}

.about-links a {
  color: var(--accent-bright);
  text-decoration: none;
}

.about-links a:hover {
  text-decoration: underline;
}

.update-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-soft);
}

.update-row,
.update-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  min-width: 0;
}

.update-status {
  margin: 0;
  font-size: var(--fs-body-sm);
  overflow-wrap: anywhere;
}

.update-notes {
  margin: 0;
  color: var(--muted);
  font-size: var(--fs-body-sm);
  white-space: pre-line;
  overflow-wrap: anywhere;
}
</style>
