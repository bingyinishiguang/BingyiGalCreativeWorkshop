// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import ExportPage from '../ExportPage.vue'
import { generateTake }from '../../api/voice.js'
import {
  alignEmojiStoryWhole,
  analyzeEmojiStoryAudio,
  analyzeEmojiStoryLine,
  buildEmojiStoryDraft,
  listEmojiStoryAssets,
  splitEmojiStoryAudio,
  transcribeEmojiStoryAudio,
  uploadEmojiStoryAudio,
  uploadEmojiStoryText,
}from '../../api/emojiStory.js'
import { emojiAiArrange, emojiAiLearn, emojiAiPlan, emojiAiReject, emojiAiStatus }from '../../api/emojiAi.js'
import { NButton, NInput, NModal, NPagination }from 'naive-ui'

const AI_READY = { configured: true, modelName: '测试模型', total: 3, known: 3, remaining: 0, textCount: 1 }

const ASSET_FIXTURE = [
  { id: 'galgame表情包/a.png', name: 'A', category: 'galgame', favorite: false, url: '/img/a', thumbUrl: '/thumb/a' },
  { id: 'galgame表情包/b.png', name: 'B', category: 'galgame', favorite: false, url: '/img/b', thumbUrl: '/thumb/b' },
  { id: '不属于galgame的表情包/c.png', name: 'C', category: 'other', favorite: true, url: '/img/c', thumbUrl: '/thumb/c' },
]
function assetPageResponse(params = {}) {
  let items = [...ASSET_FIXTURE]
  if (params.ids?.length) items = items.filter((item) => params.ids.includes(item.id))
  if (params.category === 'galgame' || params.category === 'other') items = items.filter((item) => item.category === params.category)
  if (params.favorite) items = items.filter((item) => item.favorite)
  const query = String(params.search || '').trim().toLowerCase()
  if (query) items = items.filter((item) => `${item.name} ${item.id}`.toLowerCase().includes(query))
  const total = items.length
  const offset = Number(params.offset || 0)
  const limit = Number(params.limit || total || 1)
  return {
    total, allTotal: ASSET_FIXTURE.length, galgame: 2, other: 1,
    items: items.slice(offset, offset + limit),
    offset, hasMore: offset + limit < total,
  }
}

const push = vi.fn()
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('naive-ui', async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, useDialog: () => ({ warning: (opts) => { opts.onNegativeClick && opts.onNegativeClick() } }) }
})
vi.mock('../../api/export.js', () => ({
  getExportOptions: vi.fn(async () => ({ draftDirectory: 'D:/JianyingDrafts' })),
  openFolder: vi.fn(async () => ({ ok: true })),
  checkDraftDirectory: vi.fn(async (path) => ({
    typed: path || '',
    exists: true,
    defaultDirectory: 'D:/JianyingDrafts',
    defaultExists: true,
  })),
}))
vi.mock('../../api/voice.js', () => ({
  getTtsSettings: vi.fn(async () => ({ textLanguage: 'zh', textSplitMethod: 'cut2', speed: 1.1, sampleSteps: 32 })),
  generateTake: vi.fn(),
  takeMediaUrl: (id) => `/media/${id}`,
}))
vi.mock('../../api/emojiStory.js', () => ({
  listEmojiStoryAssets: vi.fn(),
  analyzeEmojiStoryLine: vi.fn(async () => ({ cues: [{ start: 0, end: 1.5, text: '字幕' }], trim: { headTrimMs: 200 } })),
  analyzeEmojiStoryAudio: vi.fn(async () => ({ cues: [{ start: 0, end: 1.8, text: '导入字幕' }], trim: { headTrimMs: 100 } })),
  uploadEmojiStoryAudio: vi.fn(async () => ({ id: 'audio-1', name: '外部配音.wav', duration: 2.2 })),
  uploadEmojiStoryText: vi.fn(),
  splitEmojiStoryAudio: vi.fn(),
  transcribeEmojiStoryAudio: vi.fn(),
  alignEmojiStoryWhole: vi.fn(),
  emojiStoryAudioUrl: (id) => `/emoji-audio/${id}`,
  buildEmojiStoryDraft: vi.fn(async () => ({ name: '测试草稿', path: 'D:/draft/test', duration: 4, tracks: 4 })),
  favoriteEmojiStoryAsset: vi.fn(async (id, favorite) => ({ id, favorite })),
}))
vi.mock('../../api/emojiAi.js', () => ({
  emojiAiStatus: vi.fn(),
  emojiAiLearn: vi.fn(),
  emojiAiPlan: vi.fn(async () => ({ cuts: [] })),
  emojiAiArrange: vi.fn(),
  emojiAiReject: vi.fn(async (id) => ({ id, count: 1 })),
}))

function button(wrapper, text) {
  // 弹窗（NModal）teleport 到 body，普通 find 找不到里面的按钮，退到组件树里找
  const target = wrapper.findAll('button').find((item) => item.text().includes(text))
    || wrapper.findAllComponents(NButton).find((item) => item.text().includes(text))
  expect(target, `找不到按钮${text}`).toBeTruthy()
  return target
}

function pickerModal(wrapper) {
  return wrapper.findAllComponents(NModal).find((m) => String(m.props('title') || '').startsWith('给第'))
}

function lastInBody(selector) {
  const els = document.body.querySelectorAll(selector)
  return els[els.length - 1]
}

async function clickEmojiSelect(index) {
  const btn = lastInBody('.emoji-picker').querySelectorAll('.emoji-select')[index]
  btn.click()
  await flushPromises()
}

async function setPickerSearch(wrapper, value) {
  const comp = wrapper.findAllComponents(NInput).find((i) => i.classes().includes('search-input'))
  await comp.find('input').setValue(value)
}

async function mountWithStory() {
  const wrapper = mount(ExportPage)
  await flushPromises()
  await wrapper.find('.story-card textarea').setValue('第一句话\n第二句话')
  await button(wrapper, '拆成段落').trigger('click')
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.mocked(listEmojiStoryAssets).mockReset()
  vi.mocked(listEmojiStoryAssets).mockImplementation(assetPageResponse)
  generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 2 }))
  vi.mocked(uploadEmojiStoryAudio).mockReset()
  vi.mocked(uploadEmojiStoryAudio).mockImplementation(async () => ({ id: 'audio-1', name: '外部配音.wav', duration: 2.2 }))
  analyzeEmojiStoryLine.mockResolvedValue({ cues: [{ start: 0, end: 1.5, text: '字幕' }], trim: { headTrimMs: 200 } })
  buildEmojiStoryDraft.mockResolvedValue({ name: '测试草稿', path: 'D:/draft/test', duration: 4, tracks: 4 })
  vi.mocked(emojiAiStatus).mockReset()
  vi.mocked(emojiAiStatus).mockResolvedValue({ ...AI_READY })
  vi.mocked(emojiAiLearn).mockReset()
  vi.mocked(emojiAiArrange).mockReset()
  vi.mocked(emojiAiPlan).mockReset()
  vi.mocked(emojiAiPlan).mockResolvedValue({ cuts: [] })
  vi.mocked(splitEmojiStoryAudio).mockReset()
  vi.mocked(transcribeEmojiStoryAudio).mockReset()
})

describe('ExportPage：AI排表情', () => {
  it('一键把每段台词交给AI挑图，写回段落并记住这是AI排的', async () => {
    emojiAiArrange.mockResolvedValue({ picks: [
      { id: '0:-1', imageId: 'galgame表情包/a.png', reason: '在打招呼' },
      { id: '1:-1', imageId: '不属于galgame的表情包/c.png', reason: '带字的问号' },
    ], withText: 2, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiLearn).not.toHaveBeenCalled()
    expect(emojiAiArrange).toHaveBeenCalledWith([
      { id: '0:-1', rowIndex: 0, slotIndex: -1, text: '第一句话', exclude: [] },
      { id: '1:-1', rowIndex: 1, slotIndex: -1, text: '第二句话', exclude: [] },
    ])
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ imageId: 'galgame表情包/a.png', aiPick: 'galgame表情包/a.png', aiReason: '在打招呼' })
    expect(saved.rows[1].imageId).toBe('不属于galgame的表情包/c.png')
    expect(wrapper.findAll('.assign-item')[0].text()).toContain('A')
    expect(wrapper.find('.ai-notice').text()).toContain('排好了。2格里2格是带字的。')
    expect(listEmojiStoryAssets).toHaveBeenCalledWith({ ids: ['galgame表情包/a.png', '不属于galgame的表情包/c.png'] })
  })

  it('接了模型就先按台词内容分镜，不按固定句数换图', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 3.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({
      cues: [
        { start: 0, end: 1, text: '第一句' },
        { start: 1, end: 2, text: '第二句' },
        { start: 2, end: 3, text: '第三句' },
        { start: 3, end: 4, text: '第四句' },
      ],
      trim: { headTrimMs: 200 },
    })
    emojiAiPlan.mockImplementation(async (rows) => ({ cuts: [{ id: rows[0].id, after: [2] }] }))
    emojiAiArrange.mockResolvedValue({ picks: [
      { id: '0:0', imageId: 'galgame表情包/a.png', reason: '开头' },
      { id: '0:1', imageId: '不属于galgame的表情包/c.png', reason: '后半段' },
    ], withText: 2, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiPlan).toHaveBeenCalledTimes(1)
    expect(emojiAiPlan.mock.calls[0][0][0].cues).toHaveLength(4)
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    // 模型把前三句分一张、第四句分一张，默认“每两条”被它改掉。
    expect(saved.rows[0].memeSlots).toHaveLength(2)
    expect(saved.rows[0].memeSlots[1].start).toBeCloseTo(2.2, 1)
    expect(wrapper.find('.ai-notice').text()).toContain('按内容分了2张图。')
  })

  it('分镜出错就按默认节奏排，不拦下整次排图', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 3.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({
      cues: [{ start: 0, end: 1, text: '第一句' }, { start: 1, end: 2, text: '第二句' }, { start: 2, end: 3, text: '第三句' }],
      trim: { headTrimMs: 200 },
    })
    emojiAiPlan.mockRejectedValue(new Error('模型超时'))
    emojiAiArrange.mockResolvedValue({ picks: [
      { id: '0:0', imageId: 'galgame表情包/a.png', reason: '开头' },
      { id: '0:1', imageId: '不属于galgame的表情包/c.png', reason: '后半段' },
    ], withText: 2, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiArrange).toHaveBeenCalledTimes(1)
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots).toHaveLength(2)
    expect(wrapper.find('.ai-notice').text()).toContain('分镜没算出来，按默认节奏排了。')
  })

  it('手动选过的段不动，只把空段交给AI', async () => {
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '1:-1', imageId: 'galgame表情包/b.png', reason: '在回话' }], withText: 1, fallback: 0 })
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await clickEmojiSelect(1)
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiArrange).toHaveBeenCalledWith([expect.objectContaining({ id: '1:-1', text: '第二句话' })])
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ imageId: 'galgame表情包/b.png', aiPick: '' })
    expect(saved.rows[1].aiPick).toBe('galgame表情包/b.png')
  })

  it('手动换掉AI排的那张，会告诉后端并把这一格交还给人', async () => {
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '0:-1', imageId: 'galgame表情包/a.png', reason: '在打招呼' }], withText: 1, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    emojiAiReject.mockClear()
    // 有图的段点卡片只是选中，不弹取用窗；点里面那张图才弹。
    await wrapper.findAll('.assign-item')[0].trigger('click')
    expect(pickerModal(wrapper).props('show')).toBe(false)
    expect(wrapper.find('.slot-editor').text()).toContain('在打招呼')
    await wrapper.find('.slot-card').trigger('click')
    await clickEmojiSelect(1)
    expect(emojiAiReject).toHaveBeenCalledWith('galgame表情包/a.png')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ imageId: 'galgame表情包/b.png', aiPick: '', aiReason: '' })
  })

  it('没接模型时先弹提醒，点了先按文件名排就按文件名里的情绪直接排', async () => {
    emojiAiStatus.mockResolvedValue({ ...AI_READY, configured: false, modelName: '', known: 3, remaining: 0, named: 3 })
    emojiAiArrange.mockResolvedValue({ picks: [
      { id: '0:-1', imageId: 'galgame表情包/a.png', reason: '文件名写着开心' },
      { id: '1:-1', imageId: 'galgame表情包/b.png', reason: '文件名写着平静' },
    ], withText: 1, fallback: 2, engine: 'local' })
    const wrapper = await mountWithStory()
    await flushPromises()
    expect(wrapper.text()).toContain('文件名能排，3张可直接用')
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiLearn).not.toHaveBeenCalled()
    expect(emojiAiArrange).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.ai-notice').text()).toContain('按文件名里的情绪排好了')
    expect(wrapper.find('.ai-notice').text()).toContain('1格是带字的')
    expect(localStorage.getItem('bgcw.emoji-story.v1')).toContain('galgame表情包/a.png')
  })

  it('模型看不了图时不开排，提示去设置页换模型', async () => {
    emojiAiStatus.mockResolvedValue({ ...AI_READY, known: 0, remaining: 2 })
    emojiAiLearn.mockRejectedValue(new Error('这个模型看不了图，在AI接口里换一个能看图的'))
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiArrange).not.toHaveBeenCalled()
    expect(wrapper.find('.ai-notice').text()).toContain('看不了图')
    expect(wrapper.find('.ai-notice').text()).toContain('设置页')
    // 接口配置已迁到设置页，导出页不再放“AI接口”入口按钮。
    expect(wrapper.find('button[aria-label="AI接口"]').exists()).toBe(false)
  })

  it('库里还有没认过的表情时先认图，认完再排', async () => {
    emojiAiStatus.mockResolvedValueOnce({ ...AI_READY }).mockResolvedValueOnce({ ...AI_READY, known: 1, remaining: 2 })
      .mockResolvedValueOnce({ ...AI_READY })
      .mockResolvedValue({ ...AI_READY })
    emojiAiLearn.mockResolvedValue({ learned: 2, failed: 0, remaining: 0, total: 3 })
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '0:-1', imageId: 'galgame表情包/a.png', reason: '在打招呼' }], withText: 1, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiLearn).toHaveBeenCalledTimes(1)
    expect(emojiAiArrange).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('AI认完全库')
  })

  it('认图一轮下来一张没认到，就拿着已认的先排，不死循环', async () => {
    emojiAiStatus.mockResolvedValue({ ...AI_READY, known: 1, remaining: 2 })
    emojiAiLearn.mockResolvedValue({ learned: 0, failed: 2, remaining: 2, total: 3 })
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '0:-1', imageId: 'galgame表情包/a.png', reason: '在打招呼' }], withText: 1, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiLearn).toHaveBeenCalledTimes(1)
    expect(emojiAiArrange).toHaveBeenCalledTimes(1)
  })

  it('AI报错时照原话提示，不弹窗，段落不变', async () => {
    emojiAiArrange.mockRejectedValue(new Error('模型那边限流或余额不足，等一会儿再排'))
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(wrapper.find('.ai-notice').text()).toContain('限流或余额不足')
    expect(JSON.parse(localStorage.getItem('bgcw.emoji-story.v1')).rows.every((row) => !row.imageId)).toBe(true)
    expect(button(wrapper, 'AI排表情').attributes('disabled')).toBeUndefined()
  })

  it('没配音的段只有一格，点“换一张”把换掉的那张排除掉', async () => {
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '0:-1', imageId: 'galgame表情包/a.png', reason: '在打招呼' }], withText: 1, fallback: 0 })
    const wrapper = await mountWithStory()
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.slot-swap')).toHaveLength(1)
    emojiAiReject.mockClear()
    emojiAiArrange.mockResolvedValue({ picks: [{ id: '0:-1', imageId: 'galgame表情包/b.png', reason: '更贴' }], withText: 1, fallback: 0 })
    await wrapper.find('.slot-swap').trigger('click')
    await flushPromises()
    expect(emojiAiArrange).toHaveBeenLastCalledWith([{ id: '0:-1', text: '第一句话', exclude: ['galgame表情包/a.png'] }])
    expect(emojiAiReject).toHaveBeenCalledWith('galgame表情包/a.png')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ imageId: 'galgame表情包/b.png', aiPick: 'galgame表情包/b.png', aiReason: '更贴' })
  })

  it('多张表情的段，每格下面各有“换一张”和理由', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 3.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({ cues: [
      { start: 0, end: 1, text: '第一句' }, { start: 1, end: 2, text: '第二句' }, { start: 2, end: 3, text: '第三句' },
    ], trim: { headTrimMs: 0 } })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    emojiAiArrange.mockResolvedValue({ picks: [
      { id: '0:0', imageId: 'galgame表情包/a.png', reason: '开头发问' },
      { id: '0:1', imageId: 'galgame表情包/b.png', reason: '后半句鼓劲' },
      { id: '1:0', imageId: '不属于galgame的表情包/c.png', reason: '在回话' },
      { id: '1:1', imageId: 'galgame表情包/a.png', reason: '补的' },
    ], withText: 4, fallback: 0 })
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiArrange.mock.calls[0][0].map((unit) => [unit.id, unit.text])).toEqual([
      ['0:0', '第一句第二句'], ['0:1', '第三句'], ['1:0', '第一句第二句'], ['1:1', '第三句'],
    ])
    expect(wrapper.findAll('.slot-swap')).toHaveLength(2)
    expect(wrapper.findAll('.slot-reason').map((node) => node.text())).toEqual(['开头发问', '后半句鼓劲'])
    emojiAiArrange.mockClear()
    await wrapper.findAll('.slot-swap')[1].trigger('click')
    await flushPromises()
    expect(emojiAiArrange).toHaveBeenCalledWith([{ id: '0:1', text: '第三句', exclude: ['galgame表情包/b.png'] }])
  })

  it('每段都是自己选的图时，直接说不用排，不调模型', async () => {
    const wrapper = await mountWithStory()
    for (const index of [0, 1]) {
      await wrapper.findAll('.assign-item')[index].trigger('click')
      await clickEmojiSelect(index)
    }
    await button(wrapper, 'AI排表情').trigger('click')
    await flushPromises()
    expect(emojiAiArrange).not.toHaveBeenCalled()
    expect(wrapper.find('.ai-notice').text()).toContain('每段都有图了')
  })
})

describe('ExportPage：独立表情包讲故事导出', () => {
  it('拆段后逐段生成配音，字幕加回修音起点，不重复处理已完成段', async () => {
    const wrapper = await mountWithStory()
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    expect(generateTake).toHaveBeenCalledTimes(2)
    expect(generateTake.mock.calls[0][0]).toMatchObject({ text: '第一句话', speed: 1.1, fragmentInterval: 0.1, sampleSteps: 32 })
    expect(analyzeEmojiStoryLine).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('2/2段已配音')
    const payload = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(payload.rows[0].cues[0]).toMatchObject({ start: 0.2, end: 1.7 })
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    expect(generateTake).toHaveBeenCalledTimes(2)
  })

  it('自动补齐空段按Galgame优先，所有段落齐备后导出', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await button(wrapper, '自动补齐空段').trigger('click')
    let saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.map((row) => row.imageId)).toEqual(['galgame表情包/a.png', 'galgame表情包/b.png'])
    await button(wrapper, '生成剪映草稿').trigger('click')
    await flushPromises()
    expect(buildEmojiStoryDraft).toHaveBeenCalledTimes(1)
    const payload = buildEmojiStoryDraft.mock.calls[0][0]
    expect(payload.rows).toHaveLength(2)
    expect(payload.destination).toBe('D:/JianyingDrafts')
    expect(payload.subtitleSize).toBe(6)
    expect(wrapper.text()).toContain('草稿已生成')
  })

  it('一行多条字幕按默认每两条拆成多个表情槽位', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 3.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({
      cues: [
        { start: 0, end: 1, text: '第一句' },
        { start: 1, end: 2, text: '第二句' },
        { start: 2, end: 3, text: '第三句' },
      ],
      trim: { headTrimMs: 200 },
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots).toHaveLength(2)
    expect(saved.rows[0].memeSlots[0].start).toBe(0)
    expect(saved.rows[0].memeSlots[1].start).toBeCloseTo(2.2, 1)
    expect(saved.rows[0].memeSlots.map((slot) => slot.imageId)).toEqual(['', ''])
    await button(wrapper, '自动补齐空段').trigger('click')
    const filled = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(filled.rows[0].memeSlots.every((slot) => slot.imageId)).toBe(true)
  })

  it('配图区按换图槽位平铺，格数就是剪映里的画面段数', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 3.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({
      cues: [
        { start: 0, end: 1, text: '第一句' },
        { start: 1, end: 2, text: '第二句' },
        { start: 2, end: 3, text: '第三句' },
      ],
      trim: { headTrimMs: 0 },
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    // 两段各 3 条字幕，每两条换一张，配图区就该是 4 格
    expect(wrapper.findAll('.assign-item')).toHaveLength(4)
    expect(wrapper.text()).toContain('0/2段')
    expect(wrapper.text()).toContain('0/4张')
    expect(wrapper.find('.assign-note').text()).toContain('共4张')
    // 点第二段第二张，取用窗直接落到这一格
    await wrapper.findAll('.assign-item')[3].trigger('click')
    await flushPromises()
    expect(pickerModal(wrapper).props('show')).toBe(true)
    expect(pickerModal(wrapper).props('title')).toContain('第2段第2张')
  })

  it('一条长字幕默认按4.5秒粗拆，并能在段内加减张数', async () => {
    generateTake.mockImplementation(async ({ text }) => ({ id: `${text}-take`, duration: 9.4 }))
    analyzeEmojiStoryLine.mockResolvedValue({
      cues: [{ start: 0, end: 9, text: '第一句话' }],
      trim: { headTrimMs: 200 },
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    let saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots).toHaveLength(3)
    expect(saved.rows[0].memeSlots[0].start).toBe(0)
    expect(saved.rows[0].memeSlots[2].end).toBeCloseTo(9.4, 1)
    await button(wrapper, '加一张').trigger('click')
    saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots).toHaveLength(4)
    await button(wrapper, '少一张').trigger('click')
    saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots).toHaveLength(3)
  })

  it('手动选过首图后，自动补齐优先使用尚未用过的图', async () => {
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await clickEmojiSelect(0)
    await button(wrapper, '自动补齐空段').trigger('click')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.map((row) => row.imageId)).toEqual(['galgame表情包/a.png', 'galgame表情包/b.png'])
  })

  it('缺配音时阻止导出并明确指出段落', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '自动补齐空段').trigger('click')
    await button(wrapper, '生成剪映草稿').trigger('click')
    expect(buildEmojiStoryDraft).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('第1段还缺配音、字幕或表情包')
  })

  it('不依赖旧项目，页面明确固定画面格式与当前音色入口', async () => {
    const wrapper = await mountWithStory()
    expect(wrapper.find('h1').exists()).toBe(false)
    expect(wrapper.find('.work-grid .preview-card').exists()).toBe(true)
    expect(wrapper.find('.work-grid .export-settings').exists()).toBe(true)
    expect(wrapper.text()).toContain('16:9黑底')
    expect(wrapper.text()).toContain('底部大字幕')
    expect(wrapper.text()).toContain('调整音色')
    expect(wrapper.text()).not.toContain('导出结果目前不稳定')
  })

  it('选图器里点自动补齐时，先关窗也不会丢掉当前搜索筛选', async () => {
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await flushPromises()
    await setPickerSearch(wrapper, 'a.png')
    await flushPromises()
    const fill = wrapper.findAllComponents(NButton).find((item) => item.classes().includes('picker-autofill'))
    await fill.trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({
      search: 'a.png', offset: 0,
    }))
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.every((row) => row.imageId === 'galgame表情包/a.png')).toBe(true)
  })

  it('选图器按32张一页向服务端取图，不把整库塞进DOM', async () => {
    const many = Array.from({ length: 100 }, (_, index) => ({
      id: `galgame表情包/${index}.png`, name: `表情${index}`, category: 'galgame',
      favorite: false, url: `/img/${index}`, thumbUrl: `/thumb/${index}`,
    }))
    vi.mocked(listEmojiStoryAssets).mockImplementation(async (params = {}) => {
      const offset = Number(params.offset || 0)
      const limit = Number(params.limit || 32)
      return { total: 100, allTotal: 100, items: many.slice(offset, offset + limit), offset, hasMore: offset + limit < 100 }
    })
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 0, limit: 32 }))
    const emojiItems = () => lastInBody('.emoji-picker').querySelectorAll('.emoji-item')
    const pager = () => wrapper.findComponent(NPagination)
    const pageItems = () => pager().findAll('.n-pagination-item')
    const activePage = () => pager().find('.n-pagination-item--active').text()
    expect(emojiItems()).toHaveLength(32)
    expect(activePage()).toBe('1')
    expect(pageItems().find((node) => node.text() === '4')).toBeTruthy()
    const nextBtn = pageItems().filter((node) => node.classes().includes('n-pagination-item--button')).at(-1)
    await nextBtn.trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 32, limit: 32 }))
    expect(emojiItems()).toHaveLength(32)
    expect(activePage()).toBe('2')
  })

  it('自动补齐只取够段数的页，不读整库', async () => {
    const many = Array.from({ length: 1000 }, (_, index) => ({
      id: `galgame表情包/${index}.png`, name: `表情${index}`, category: 'galgame',
      favorite: false, url: `/img/${index}`, thumbUrl: `/thumb/${index}`,
    }))
    vi.mocked(listEmojiStoryAssets).mockImplementation(async (params = {}) => {
      const offset = Number(params.offset || 0)
      const limit = Number(params.limit || 32)
      return { total: 1000, allTotal: 1000, items: many.slice(offset, offset + limit), offset, hasMore: offset + limit < 1000 }
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '自动补齐空段').trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenCalledWith(expect.objectContaining({ offset: 0, limit: 32 }))
  })

  it('旧草稿只按已选图片ID补元数据，不拉整库', async () => {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({
      storyText: '旧段',
      rows: [{
        id: 'old-row', text: '旧段', takeId: '', audioId: '', audioName: '', duration: 2,
        cues: [{ start: 0, end: 2, text: '旧段' }], imageId: 'galgame表情包/b.png', memeSlots: [],
      }],
    }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenCalledWith(expect.objectContaining({
      ids: ['galgame表情包/b.png'],
    }))
  })

  it('空状态也保持预览与草稿设置常驻，并展示真实草稿轨道结构', async () => {
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.findAll('.draft-track')).toHaveLength(3)
    expect(wrapper.find('.preview-card').exists()).toBe(true)
    expect(wrapper.find('.export-settings').exists()).toBe(true)
    expect(wrapper.text()).toContain('等待故事')
    expect(vi.mocked(listEmojiStoryAssets)).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('★')
    expect(wrapper.text()).not.toContain('☆')
  })

  it('三栏布局、草稿类型入口和拆段后的四条时间轴都在', async () => {
    const wrapper = await mountWithStory()
    expect(wrapper.find('.content-column').exists()).toBe(true)
    expect(wrapper.find('.stage-column').exists()).toBe(true)
    expect(wrapper.find('.side-column').exists()).toBe(true)
    expect(wrapper.findComponent('.draft-type-select').exists()).toBe(true)
    expect(wrapper.findAll('.draft-track')).toHaveLength(4)
    expect(wrapper.text()).toContain('草稿类型')
    expect(wrapper.text()).toContain('时间轴')
  })

  it('导入外部音频后不调本机配音，改用audioId对齐并写入本地草稿', async () => {
    const wrapper = await mountWithStory()
    const input = wrapper.find('input[type="file"]')
    const file = new File(['wav'], '外部配音.wav', { type: 'audio/wav' })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryAudio).toHaveBeenCalledWith(file)
    expect(generateTake).not.toHaveBeenCalled()
    expect(analyzeEmojiStoryAudio).toHaveBeenCalledWith('audio-1', '第一句话')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ audioId: 'audio-1', audioName: '外部配音.wav', duration: 2.2 })
    expect(wrapper.text()).toContain('导入音频')
  })

  it('一次选多个配音文件，按文件名顺序配到每段并对齐字幕', async () => {
    uploadEmojiStoryAudio.mockImplementation(async (file) => ({
      id: `id-${file.name}`, name: file.name, duration: 2,
    }))
    const wrapper = await mountWithStory()
    const input = wrapper.find('input[data-role="batch-audio"]')
    const files = [new File(['x'], '02 第二句.wav'), new File(['x'], '01 第一句.wav')]
    Object.defineProperty(input.element, 'files', { value: files, configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryAudio).toHaveBeenCalledTimes(2)
    expect(uploadEmojiStoryAudio.mock.calls.map((call) => call[0].name))
      .toEqual(['01 第一句.wav', '02 第二句.wav'])
    expect(analyzeEmojiStoryAudio).toHaveBeenCalledTimes(2)
    expect(generateTake).not.toHaveBeenCalled()
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0]).toMatchObject({ audioId: 'id-01 第一句.wav', audioName: '01 第一句.wav' })
    expect(saved.rows[1].audioName).toBe('02 第二句.wav')
    expect(wrapper.text()).toContain('2/2段已配音')
  })

  it('文件数和段数不一样时不动段落，直接说清楚', async () => {
    const wrapper = await mountWithStory()
    const input = wrapper.find('input[data-role="batch-audio"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], '只有一条.wav')], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryAudio).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('两边数量要一样')
  })

  it('整篇配音平时只露主入口，另两种用法收在更多方式里', async () => {
    const wrapper = await mountWithStory()
    expect(wrapper.text()).toContain('导入整篇配音')
    expect(wrapper.findAll('.voice-extra-row')).toHaveLength(0)
    await button(wrapper, '更多方式').trigger('click')
    expect(wrapper.findAll('.voice-extra-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('按停顿切成多段')
    expect(wrapper.text()).toContain('听出文字再拆段')
    await button(wrapper, '收起').trigger('click')
    expect(wrapper.findAll('.voice-extra-row')).toHaveLength(0)
  })

  it('整篇配音按停顿切段，一次拿到每段配音和字幕', async () => {
    splitEmojiStoryAudio.mockResolvedValue({ rows: [
      { text: '第一句话', audioId: 'whole-1', audioName: '整篇01', duration: 2, cues: [{ start: 0, end: 2, text: '第一句话' }] },
      { text: '第二句话', audioId: 'whole-2', audioName: '整篇02', duration: 2.5, cues: [{ start: 0, end: 2.5, text: '第二句话' }] },
    ] })
    const wrapper = await mountWithStory()
    await button(wrapper, '更多方式').trigger('click')
    await wrapper.findAll('button').filter((b) => b.text().trim() === '选音频')[0].trigger('click')
    const input = wrapper.find('input[data-role="whole-audio"]')
    const file = new File(['wav'], '整篇.wav', { type: 'audio/wav' })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryAudio).toHaveBeenCalledWith(file)
    expect(splitEmojiStoryAudio).toHaveBeenCalledWith('audio-1', ['第一句话', '第二句话'])
    expect(analyzeEmojiStoryAudio).not.toHaveBeenCalled()
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.map((row) => row.audioId)).toEqual(['whole-1', 'whole-2'])
    expect(saved.rows[1].cues).toHaveLength(1)
    expect(wrapper.text()).toContain('2段配音和字幕就绪')
  })

  it('整篇配音只对时间不切音频，段带起止和字幕', async () => {
    alignEmojiStoryWhole.mockResolvedValue({
      duration: 4.5,
      rows: [
        { text: '第一句话', start: 0, end: 2, cues: [{ start: 0, end: 2, text: '第一句话' }] },
        { text: '第二句话', start: 2, end: 4.5, cues: [{ start: 0, end: 2.5, text: '第二句话' }] },
      ],
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '导入整篇配音').trigger('click')
    const input = wrapper.find('input[data-role="whole-audio"]')
    const file = new File(['wav'], '整篇.wav', { type: 'audio/wav' })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(alignEmojiStoryWhole).toHaveBeenCalledWith('audio-1', ['第一句话', '第二句话'])
    expect(splitEmojiStoryAudio).not.toHaveBeenCalled()
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('2段字幕就绪')
    expect(wrapper.text()).toContain('整篇配音已就位')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.wholeAudioId).toBe('audio-1')
    expect(saved.rows.map((row) => [row.start, row.end])).toEqual([[0, 2], [2, 4.5]])
  })

  it('稿子里有配音没念的段落，对齐后把提示带到页面上', async () => {
    alignEmojiStoryWhole.mockResolvedValue({
      duration: 4.5,
      rows: [
        { text: '第一句话', start: 0, end: 2, cues: [{ start: 0, end: 2, text: '第一句话' }] },
        { text: '第二句话', start: 2, end: 4.5, cues: [{ start: 0, end: 2.5, text: '第二句话' }] },
      ],
      issues: [
        { code: 'missing', severity: 'warning', message: '第1段在配音里没找到，像是稿子里多写的，删掉它的时长会更准' },
      ],
    })
    const wrapper = await mountWithStory()
    await button(wrapper, '导入整篇配音').trigger('click')
    const input = wrapper.find('input[data-role="whole-audio"]')
    const file = new File(['wav'], '整篇.wav', { type: 'audio/wav' })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(wrapper.text()).toContain('第1段在配音里没找到')
  })

  it('粘贴什么就切什么，首行标题也照原样成段', async () => {
    const wrapper = mount(ExportPage)
    await flushPromises()
    await wrapper.find('.story-card textarea').setValue('纸片人心事03｜故事是假的，情绪是真的\n第一句话。\n第二句话。')
    await button(wrapper, '拆成段落').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.story-row')).toHaveLength(3)
    expect(wrapper.findAll('.story-row textarea')[0].element.value).toContain('纸片人心事03')
  })

  it('上传稿子读成文字，不自动拆段', async () => {
    uploadEmojiStoryText.mockResolvedValue({ name: '故事.txt', text: '第一句。第二句。', chars: 9 })
    const wrapper = mount(ExportPage)
    await flushPromises()
    const input = wrapper.find('input[data-role="story-file"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], '故事.txt')], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryText).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.story-card textarea').element.value).toBe('第一句。第二句。')
    expect(wrapper.findAll('.story-row')).toHaveLength(0)
    expect(wrapper.text()).toContain('点“拆成段落”')
  })

  it('已经有段落时，导入稿子要先确认才覆盖', async () => {
    const wrapper = await mountWithStory()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    const input = wrapper.find('input[data-role="story-file"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], '故事.txt')], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(uploadEmojiStoryText).not.toHaveBeenCalled()
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    confirm.mockRestore()
  })

  it('没写故事只给整篇配音时，听出中文、按句切段再对时间', async () => {
    transcribeEmojiStoryAudio.mockResolvedValue({
      text: '第一段话。\n第二段话。',
      duration: 5,
      segments: [
        { start: 0, end: 2, text: '第一段话。' },
        { start: 2.2, end: 5, text: '第二段话。' },
      ],
    })
    alignEmojiStoryWhole.mockResolvedValue({
      rows: [
        { text: '第一段话。', start: 0, end: 2, duration: 2, cues: [{ start: 0, end: 2, text: '第一段话。' }] },
        { text: '第二段话。', start: 2, end: 5, duration: 3, cues: [{ start: 0, end: 3, text: '第二段话。' }] },
      ],
      duration: 5,
    })
    const wrapper = mount(ExportPage)
    await flushPromises()
    await button(wrapper, '听配音写稿').trigger('click')
    const input = wrapper.find('input[data-role="whole-audio"]')
    const file = new File(['wav'], '整篇.wav', { type: 'audio/wav' })
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(transcribeEmojiStoryAudio).toHaveBeenCalledWith('audio-1')
    // 听写只做一次：句时间是现成的，直接交给对齐，不再让后端重识别
    expect(alignEmojiStoryWhole).toHaveBeenCalledWith('audio-1', ['第一段话。', '第二段话。'], [
      { start: 0, end: 2, text: '第一段话。' },
      { start: 2.2, end: 5, text: '第二段话。' },
    ])
    expect(splitEmojiStoryAudio).not.toHaveBeenCalled()
    expect(wrapper.find('.story-card textarea').element.value).toBe('第一段话。\n第二段话。')
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('听出2段')
    expect(wrapper.text()).not.toContain('文字改了')
  })

  it('配音字幕齐了只缺图，生成草稿时先自动补齐', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    const before = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(before.rows.every((row) => !row.imageId)).toBe(true)
    await button(wrapper, '生成剪映草稿').trigger('click')
    await flushPromises()
    expect(buildEmojiStoryDraft).toHaveBeenCalledTimes(1)
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.every((row) => row.imageId)).toBe(true)
    expect(wrapper.text()).toContain('草稿已生成')
  })

  it('没有配音时长时“加一张”置灰，避免点了没反应', async () => {
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await clickEmojiSelect(0)
    const add = button(wrapper, '加一张')
    expect(add.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('待配音')
    await add.trigger('click')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].memeSlots || []).toHaveLength(0)
  })

  it('搜索无结果时自动补齐不越过筛选乱填图', async () => {
    const wrapper = await mountWithStory()
    await wrapper.findAll('.assign-item')[0].trigger('click')
    await setPickerSearch(wrapper, '绝对不存在的表情')
    const pickerFill = wrapper.findAllComponents(NButton).find((item) => item.classes().includes('picker-autofill'))
    expect(pickerFill.attributes('disabled')).toBeDefined()
    await button(wrapper, '自动补齐空段').trigger('click')
    await flushPromises()
    expect(lastInBody('.emoji-picker').textContent).toContain('没有匹配的表情包')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows.every((row) => !row.imageId)).toBe(true)
    await setPickerSearch(wrapper, '')
    expect(lastInBody('.emoji-picker').textContent).not.toContain('没有匹配的表情包')
  })

  it('已有字幕时“重新对齐”会重新分析，不是空按钮', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    analyzeEmojiStoryLine.mockClear()
    // 逐段按钮默认收起来，展开才有
    await button(wrapper, '逐段改动').trigger('click')
    await button(wrapper, '重新对齐').trigger('click')
    await flushPromises()
    expect(analyzeEmojiStoryLine).toHaveBeenCalledTimes(1)
  })

  it('主故事文本改了但没重新拆段时，禁止按旧段落导出', async () => {
    const wrapper = await mountWithStory()
    await wrapper.find('.story-card textarea').setValue('第一句话\n第二句话\n新加的一句')
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('文字改了，先点“拆成段落”')
    expect(button(wrapper, '生成剪映草稿').attributes('disabled')).toBeDefined()
    expect(button(wrapper, '生成配音并对齐').attributes('disabled')).toBeDefined()
    await button(wrapper, '拆成段落').trigger('click')
    expect(wrapper.findAll('.story-row')).toHaveLength(3)
    expect(wrapper.text()).not.toContain('文字改了，先点“拆成段落”')
    expect(button(wrapper, '生成剪映草稿').attributes('disabled')).toBeUndefined()
  })

  it('超过200行时明确拒绝，不静默丢掉后面的行', { timeout: 20000 }, async () => {
    const wrapper = await mountWithStory()
    const lines = Array.from({ length: 201 }, (_, index) => `第${index + 1}句`)
    await wrapper.find('.story-card textarea').setValue(lines.join('\n'))
    await button(wrapper, '拆成段落').trigger('click')
    expect(wrapper.findAll('.story-row')).toHaveLength(200)
    expect(wrapper.text()).toContain('最多200段')
    expect(wrapper.text()).toContain('多出1段要删掉')
    expect(button(wrapper, '生成剪映草稿').attributes('disabled')).toBeDefined()
  })

  it('自定义草稿目录刷新后保留，不被默认目录覆盖', async () => {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({ storyText: '', rows: [], destination: 'D:/自定义草稿目录' }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    const field = wrapper.find('input[placeholder="留空就用默认目录"]')
    expect(field.element.value).toBe('D:/自定义草稿目录')
    // 目录还在时不许乱改用户填的路径，右边给一颗「用默认」随时可以退回
    expect(wrapper.find('.use-default-btn').exists()).toBe(true)
    expect(wrapper.find('.draft-dir-note').text()).toContain('默认目录：D:/JianyingDrafts')
  })

  it('R48：上次的草稿目录在这台电脑上不存在时，自动改回剪映默认目录', async () => {
    const { checkDraftDirectory } = await import('../../api/export.js')
    checkDraftDirectory.mockImplementationOnce(async () => ({
      typed: 'F:/别的电脑的剪映草稿',
      exists: false,
      defaultDirectory: 'D:/JianyingDrafts',
      defaultExists: true,
    }))
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({ storyText: '', rows: [], destination: 'F:/别的电脑的剪映草稿' }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.find('input[placeholder="留空就用默认目录"]').element.value).toBe('D:/JianyingDrafts')
    expect(wrapper.find('.draft-dir-note').text()).toContain('找不到')
    expect(wrapper.find('.draft-dir-note').classes()).not.toContain('warn')
  })

  it('R48：没存过目录时用探测到的默认目录填上，不再重复抄一遍路径', async () => {
    localStorage.removeItem('bgcw.emoji-story.v1')
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.find('input[placeholder="留空就用默认目录"]').element.value).toBe('D:/JianyingDrafts')
    expect(wrapper.find('.use-default-btn').exists()).toBe(false)
    expect(wrapper.find('.draft-dir-note').text()).toBe('已自动识别剪映默认目录')
  })

  it('R48：后端探测不到剪映草稿目录时留空，说明行变成警示', async () => {
    const { getExportOptions } = await import('../../api/export.js')
    getExportOptions.mockResolvedValueOnce({ draftDirectory: '' })
    localStorage.removeItem('bgcw.emoji-story.v1')
    const wrapper = mount(ExportPage)
    await flushPromises()
    const field = wrapper.find('input[placeholder="填剪映的草稿目录"]')
    expect(field.element.value).toBe('')
    expect(wrapper.find('.draft-dir-note').classes()).toContain('warn')
    expect(wrapper.find('.draft-dir-note').text()).toContain('没找到剪映的草稿目录')
  })

  it('旧草稿只有段落没有主文本时，用段落文字补回主文本', async () => {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({
      storyText: '',
      rows: [{ id: 'old-1', text: '旧段一', takeId: '', audioId: '', duration: 0, cues: [], imageId: '', memeSlots: [] }],
    }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.find('.story-card textarea').element.value).toBe('旧段一')
    expect(wrapper.text()).not.toContain('文字改了，先点“拆成段落”')
  })

  it('已有配音时改主文本再拆段，会先确认避免丢配音', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await wrapper.find('.story-card textarea').setValue('第一句话\n第二句话\n新加的一句')
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await button(wrapper, '拆成段落').trigger('click')
    expect(confirm).toHaveBeenCalled()
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    confirm.mockRestore()
  })

  it('直接改段落文字也先确认，取消时保留原文字和配音', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    const rowText = wrapper.findAll('.story-row textarea')[0]
    await rowText.trigger('focus')
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await rowText.setValue('改过的第一句话')
    expect(rowText.attributes('disabled')).toBeUndefined()
    await rowText.trigger('change')
    expect(confirm).toHaveBeenCalled()
    expect(rowText.element.value).toBe('第一句话')
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].takeId).toBeTruthy()
    confirm.mockRestore()
  })

  it('确认改段落文字后，配音、字幕和配图一起清掉', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await button(wrapper, '自动补齐空段').trigger('click')
    const rowText = wrapper.findAll('.story-row textarea')[0]
    await rowText.trigger('focus')
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    await rowText.setValue('改过的第一句话')
    await rowText.trigger('change')
    expect(confirm).toHaveBeenCalled()
    const saved = JSON.parse(localStorage.getItem('bgcw.emoji-story.v1'))
    expect(saved.rows[0].takeId).toBeFalsy()
    expect(saved.rows[0].cues).toHaveLength(0)
    expect(saved.rows[0].imageId).toBe('')
    expect(saved.rows[0].memeSlots).toHaveLength(0)
    confirm.mockRestore()
  })

  it('旧草稿里坏掉的槽位和字幕对象不会把页面打崩', async () => {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({
      storyText: '旧段',
      rows: [{
        id: 'broken-1', text: '旧段', duration: 2,
        cues: [null, { start: 'x', end: 2, text: '旧字幕' }],
        memeSlots: [null, { imageId: 5, start: 'x', end: 1 }],
      }],
    }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.findAll('.story-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('旧字幕')
    expect(wrapper.find('[data-role="cue-preview"]').exists()).toBe(true)
  })

  it('行尾空格不算改文本，重新拆段仍复用已生成的配音', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await wrapper.find('.story-card textarea').setValue('第一句话 \n第二句话')
    await button(wrapper, '拆成段落').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.story-row')).toHaveLength(2)
    expect(JSON.parse(localStorage.getItem('bgcw.emoji-story.v1')).rows[0].takeId).toBeTruthy()
  })

  it('旧草稿的表情包已不在素材库时，不把段算作已选图，导出前先补一张', async () => {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({
      storyText: '旧段',
      rows: [{
        id: 'gone-1', text: '旧段', takeId: 'take-1', duration: 2,
        cues: [{ start: 0, end: 2, text: '旧段' }], imageId: 'gone.png',
        memeSlots: [{ imageId: 'gone.png', start: 0, end: 2 }],
      }],
    }))
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(wrapper.text()).toContain('0/1段选图')
    await button(wrapper, '生成剪映草稿').trigger('click')
    await flushPromises()
    expect(buildEmojiStoryDraft).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('草稿已生成')
    expect(JSON.parse(localStorage.getItem('bgcw.emoji-story.v1')).rows[0].memeSlots[0].imageId).not.toBe('gone.png')
  })

  it('换图节奏会重排多张表情，取消后节奏和配图都保留', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await button(wrapper, '加一张').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.slot-card')).toHaveLength(2)
    const select = wrapper.findComponent('.meme-every-select')
    expect(select.props('value')).toBe(2)
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await select.vm.$emit('update:value', 1)
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(select.props('value')).toBe(2)
    expect(wrapper.findAll('.slot-card')).toHaveLength(2)
    confirm.mockRestore()
  })

  it('第二次改段落取消时，退回上一次确认的文字而不是最早版本', async () => {
    const wrapper = await mountWithStory()
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    const rowText = wrapper.findAll('.story-row textarea')[0]
    await rowText.trigger('focus')
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    await rowText.setValue('第一次改过')
    await rowText.trigger('change')
    expect(rowText.element.value).toBe('第一次改过')
    await button(wrapper, '生成配音并对齐').trigger('click')
    await flushPromises()
    await rowText.trigger('focus')
    confirm.mockReturnValue(false)
    await rowText.setValue('第二次改过')
    await rowText.trigger('change')
    expect(rowText.element.value).toBe('第一次改过')
    confirm.mockRestore()
  })
})

describe('ExportPage：整篇画面预览（12-04）', () => {
  // 两段 5 秒：第一段换两张图，第二段一张。和真实稿子的形状一样。
  function seedRows() {
    localStorage.setItem('bgcw.emoji-story.v1', JSON.stringify({
      storyText: '第一句\n第二句',
      memeEvery: 1,
      rows: [
        {
          id: 'p1', text: '第一句', takeId: '', audioId: '', audioName: '', duration: 3,
          cues: [{ start: 0, end: 1.4, text: '第一句前半' }, { start: 1.4, end: 3, text: '第一句后半' }],
          imageId: 'galgame表情包/a.png',
          memeSlots: [
            { imageId: 'galgame表情包/a.png', start: 0, end: 1.5 },
            { imageId: 'galgame表情包/b.png', start: 1.5, end: 3 },
          ],
        },
        {
          id: 'p2', text: '第二句', takeId: '', audioId: '', audioName: '', duration: 2,
          cues: [{ start: 0, end: 2, text: '第二句' }],
          imageId: '不属于galgame的表情包/c.png',
          memeSlots: [],
        },
      ],
    }))
  }

  it('画面轨按时间铺缩略图，一格就是草稿里一段画面', async () => {
    seedRows()
    const wrapper = mount(ExportPage)
    await flushPromises()
    await flushPromises()
    expect(wrapper.findAll('.film-cell')).toHaveLength(3)
    expect(wrapper.findAll('.film-cell img')).toHaveLength(3)
    expect(wrapper.text()).toContain('3张')
    expect(wrapper.find('.play-clock').text()).toBe('00:00 / 00:05')
  })

  it('点时间轴某一格，预览就切到那一张', async () => {
    seedRows()
    const wrapper = mount(ExportPage)
    await flushPromises()
    await flushPromises()
    await wrapper.findAll('.film-cell')[1].trigger('click')
    expect(wrapper.find('.video-preview img').attributes('src')).toBe('/img/b')
    await wrapper.findAll('.film-cell')[2].trigger('click')
    expect(wrapper.find('.video-preview img').attributes('src')).toBe('/img/c')
  })

  it('上一段下一段按时长走，播放能暂停', async () => {
    seedRows()
    const wrapper = mount(ExportPage)
    await flushPromises()
    await button(wrapper, '下一段').trigger('click')
    expect(wrapper.find('.play-clock').text()).toBe('00:03 / 00:05')
    await button(wrapper, '播放').trigger('click')
    expect(button(wrapper, '暂停')).toBeTruthy()
    await button(wrapper, '暂停').trigger('click')
    expect(button(wrapper, '播放')).toBeTruthy()
  })

  it('没有配音时长时播放键不可用', async () => {
    const wrapper = mount(ExportPage)
    await flushPromises()
    expect(button(wrapper, '播放').attributes('disabled')).toBeDefined()
  })
})
