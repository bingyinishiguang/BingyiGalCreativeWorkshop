// @vitest-environment jsdom
// R39：立绘合成页的空态从"只有一段说明"变成"一条能走出去的路"——素材包为空时
// 给一颗「去素材库导入素材包」按钮，直接跳到素材库的「管理 → 素材包」（只有那边
// 能导作品 ZIP）。这个页面之前没有测试文件，空态 + 跳转这条链只能靠临时用例验过就算，
// 所以这里把它补成常驻回归：空态出现、按钮文案、点击后的 push 参数，外加
// "有素材时不出空态"这条反向约束（防止空态被写成永远为真）。
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createPinia }from 'pinia'
import SpriteComposePage from '../SpriteComposePage.vue'
import { getCatalog }from '../../api/sprite.js'
import { NButton, NModal, NSelect }from 'naive-ui'

const mockPush = vi.fn()

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: mockPush }),
}))

// 只替后端接口，utils/sprite.js 的纯逻辑用真的（目录级联的语义本身也在别处单测着）。
vi.mock('../../api/sprite.js', () => ({
  getCatalog: vi.fn(async () => ({})),
  previewUrl: (selection, cacheBuster = 0) =>
    `/api/preview?game=${selection.game}&t=${cacheBuster}`,
  exportUrl: (selection) => `/api/export?game=${selection.game}&face=${selection.face}`,
  exportFile: vi.fn(async () => ({ path: 'D:\\exports\\丛雨_微笑.png', dir: 'D:\\exports', name: '丛雨_微笑.png', size: 1024 })),
  expressionPreviewUrl: (selection) => `/api/expression-preview?face=${selection.face}`,
  startBatch: vi.fn(async () => ({ id: 'job-1' })),
  getBatchJob: vi.fn(async () => ({ id: 'job-1', state: 'finished' })),
}))

vi.mock('../../api/export.js', () => ({
  openFolder: vi.fn(async () => ({ ok: true })),
}))

const ONE_GAME_CATALOG = {
  千恋万花: { characters: { 丛雨: { bodies: { 日常: ['微笑', '生气'] } } } },
}

function mountPage() {
  return mount(SpriteComposePage, { global: { plugins: [createPinia()] } })
}

function emptyStateButton(wrapper) {
  return wrapper
    .findAll('.empty-state button')
    .find((button) => button.text().includes('去素材库导入素材包'))
}

beforeEach(() => {
  vi.clearAllMocks()
  mockPush.mockClear()
  sessionStorage.clear()
  // 每个用例默认回到"目录是空的"，需要素材的用例自己 mockResolvedValueOnce。
  vi.mocked(getCatalog).mockResolvedValue({})
})

describe('SpriteComposePage第一轮UI细节：选择状态、tab语义与表情浏览', () => {
  it('有完整选择时显示可导出状态，tab选中态跟随切换', async () => {
    vi.mocked(getCatalog).mockResolvedValueOnce(ONE_GAME_CATALOG)
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.ready-badge').text()).toBe('可导出')
    expect(wrapper.find('.meta-heading').text()).toContain('已选')

    const tabs = wrapper.findAll('.n-tabs-tab')
    expect(tabs).toHaveLength(2)
    expect(tabs[0].classes()).toContain('n-tabs-tab--active')
    expect(tabs[1].classes()).not.toContain('n-tabs-tab--active')

    await tabs[1].trigger('click')
    expect(wrapper.findAll('.n-tabs-tab')[0].classes()).not.toContain('n-tabs-tab--active')
    expect(wrapper.findAll('.n-tabs-tab')[1].classes()).toContain('n-tabs-tab--active')
  })

  it('快速浏览是带图标的独立操作，点击仍能打开并关闭表情弹窗', async () => {
    vi.mocked(getCatalog).mockResolvedValueOnce(ONE_GAME_CATALOG)
    const wrapper = mountPage()
    await flushPromises()

    const browse = wrapper.find('.face-picker-btn')
    expect(browse.exists()).toBe(true)
    expect(browse.text()).toBe('快速浏览表情')
    expect(browse.find('svg').exists()).toBe(true)

    await browse.trigger('click')
    expect(wrapper.findComponent(NModal).props('show')).toBe(true)
    const dialogEl = document.body.querySelector('.face-dialog')
    expect(dialogEl).toBeTruthy()
    expect(dialogEl.getAttribute('role')).toBe('dialog')
    expect(dialogEl.getAttribute('aria-modal')).toBe('true')
    const closeBtn = wrapper.findAllComponents(NButton).find((b) => b.classes().includes('dialog-close'))
    await closeBtn.trigger('click')
    expect(wrapper.findComponent(NModal).props('show')).toBe(false)

    await browse.trigger('click')
    expect(wrapper.findComponent(NModal).props('show')).toBe(true)
    // esc/点遮罩关闭由 NModal 发 update:show，页面 v-model 收到就关
    await wrapper.findComponent(NModal).vm.$emit('update:show', false)
    expect(wrapper.findComponent(NModal).props('show')).toBe(false)
    wrapper.unmount()
  })

  it('表情很多时快速浏览只渲染一页，翻页后才请求下一批缩略图', async () => {
    const faces = Array.from({ length: 40 }, (_, index) => `表情${index + 1}`)
    vi.mocked(getCatalog).mockResolvedValueOnce({
      千恋万花: { characters: { 丛雨: { bodies: { 日常: faces } } } },
    })
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.find('.face-picker-btn').trigger('click')
    const dialogCards = () => wrapper.findAllComponents(NButton).filter((b) => b.classes().includes('face-card'))
    expect(dialogCards()).toHaveLength(18)
    expect(document.body.querySelector('.dialog-summary').textContent).toContain('每页18个')
    expect(document.body.querySelector('.dialog-pager').textContent).toContain('1 / 3')

    const nextBtn = wrapper.findAllComponents(NButton).find((b) => b.classes().includes('pager-next'))
    await nextBtn.trigger('click')
    expect(dialogCards()).toHaveLength(18)
    expect(dialogCards()[0].text()).toContain('表情19')
    expect(document.body.querySelector('.dialog-pager').textContent).toContain('2 / 3')
    wrapper.unmount()
  })

  it('批量选择操作直接同步队列，队列保留完整名称并提供逐项移除', async () => {
    vi.mocked(getCatalog).mockResolvedValueOnce(ONE_GAME_CATALOG)
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('.n-tabs-tab')[1].trigger('click')

    expect(wrapper.find('.selection-actions').exists()).toBe(true)
    expect(wrapper.find('.batch-run-top-btn').attributes('disabled')).toBeDefined()
    await wrapper.find('.selection-actions button').trigger('click')
    expect(wrapper.find('.selection-count').text()).toContain('2')

    expect(wrapper.findAll('.queue-row')).toHaveLength(2)
    expect(wrapper.find('.queue-remove').attributes('aria-label')).toBe('移除第1项')
    await wrapper.find('.queue-remove').trigger('click')
    expect(wrapper.findAll('.queue-row')).toHaveLength(1)
  })
})

describe('SpriteComposePage空态（R39）：去素材库导入素材包', () => {
  it('目录读出来是空的：显示空态 + “去素材库导入素材包”按钮，不出选择器', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(vi.mocked(getCatalog)).toHaveBeenCalledTimes(1)
    const empty = wrapper.find('.empty-state')
    expect(empty.exists(), '素材目录为空时没有空态').toBe(true)
    expect(empty.text()).toContain('还没有素材包')

    const button = emptyStateButton(wrapper)
    expect(button, '空态里没有“去素材库导入素材包”按钮').toBeTruthy()
    expect(button.text().trim()).toBe('去素材库导入素材包')

    // 没素材就不该渲染四级级联选择器 / 队列这些要素材才有意义的块
    expect(wrapper.find('.select-panel').exists()).toBe(false)
    expect(wrapper.find('.queue-block').exists()).toBe(false)
  })

  it('点按钮跳 /assets并带 ?manage=packs（落地直接是素材包管理）', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await emptyStateButton(wrapper).trigger('click')

    expect(mockPush).toHaveBeenCalledTimes(1)
    expect(mockPush).toHaveBeenCalledWith({ path: '/assets', query: { manage: 'packs' } })
  })

  it('目录里有素材时不显示空态按钮（空态只属于没素材的时候）', async () => {
    vi.mocked(getCatalog).mockResolvedValueOnce(ONE_GAME_CATALOG)
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.empty-state').exists()).toBe(false)
    expect(emptyStateButton(wrapper)).toBeUndefined()
    // 换成正常的选择器 + 预览区
    expect(wrapper.find('.select-panel').exists()).toBe(true)
    expect(wrapper.findAllComponents(NSelect).length).toBe(4)
    mockPush.mockClear()
  })

  it('目录接口报错时显示后端原文，不显示空态按钮（别把故障说成"没素材"）', async () => {
    vi.mocked(getCatalog).mockRejectedValueOnce(new Error('素材目录读不出来'))
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.text()).toContain('读素材目录失败：素材目录读不出来')
    expect(wrapper.find('.empty-state').exists()).toBe(false)
    expect(emptyStateButton(wrapper)).toBeUndefined()
  })
})
