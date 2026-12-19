<!-- 素材库分页条：上一页 / 页码 / 下一页，页数多时多一个“跳转”。
     立绘、表情包、音频、管理列表四处共用，翻页时列表不会整块消失（由父组件保留旧内容）。 -->
<template>
  <n-pagination
    class="emoji-pagination"
    :aria-label="label"
    :page="page"
    :page-count="pageCount"
    :disabled="busy"
    :show-quick-jumper="pageCount > 7"
    @update:page="(next) => emit('change', next)"
  />
</template>

<script setup>
import { NPagination }from 'naive-ui'

const props = defineProps({
  page: { type: Number, default: 1 },
  pageCount: { type: Number, default: 1 },
  busy: { type: Boolean, default: false },
  label: { type: String, default: '分页' },
})
const emit = defineEmits(['change'])

</script>
<style scoped>
.emoji-pagination {
  justify-content: center;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
</style>
