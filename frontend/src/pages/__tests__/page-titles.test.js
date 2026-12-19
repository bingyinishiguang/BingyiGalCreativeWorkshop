// @vitest-environment node
import { describe, it, expect }from 'vitest'
import { readFileSync }from 'node:fs'
import { join }from 'node:path'

// 顶栏 TitleBar 的页面名就是全站唯一的页面标题。
// 正式页面正文不再放 h1，也不再放旧的 page-title / 同名 h2，避免一页两个标题。
const PAGES = [
  'ExportPage.vue',
  'SpriteComposePage.vue',
  'AssetsPage.vue',
  'MoreFeaturesPage.vue',
  'DouyinEmojiPage.vue',
  'SettingsPage.vue',
  'VoiceSynthPage.vue',
  'SubtitleAlignPage.vue',
]

const read = (name) => readFileSync(join(process.cwd(), 'src/pages', name), 'utf-8')

describe('正式页面标题只有一个', () => {
  it.each(PAGES)('%s正文没有h1', (name) => {
    expect(read(name)).not.toMatch(/<h1[\s>]/)
  })

  it.each(PAGES)('%s没有旧page-title或同名页头', (name) => {
    const source = read(name)
    expect(source).not.toContain('page-title')
    expect(source).not.toMatch(/<h2[^>]*>\s*(导出草稿|立绘合成|素材库|更多功能|设置|语音合成|字幕对齐)\s*<\/h2>/)
  })
})
