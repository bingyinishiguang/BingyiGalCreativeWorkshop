// 草稿类型注册表：以后新增类型只加一项，页面顶部和导出校验都从这里取。
export const DRAFT_TYPES = [
  {
    id: 'emoji-story',
    label: '表情包讲故事',
    note: '表情包+配音+底部大字幕，16:9黑底',
  },
]

export const DEFAULT_DRAFT_TYPE = DRAFT_TYPES[0].id
