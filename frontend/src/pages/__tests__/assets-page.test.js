// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach }from 'vitest'
import { mount, flushPromises, enableAutoUnmount }from '@vue/test-utils'
import { nextTick } from 'vue'
import { createPinia, setActivePinia }from 'pinia'
import { readFileSync }from 'node:fs'
import { join }from 'node:path'
import AssetsPage from '../AssetsPage.vue'

// Naive 的下拉/自动完成在 jsdom 里会碰 matchMedia，补个空实现
window.matchMedia = window.matchMedia || ((query) => ({
  matches: false,
  media: query,
  addEventListener() {},
  removeEventListener() {},
  addListener() {},
  removeListener() {},
}))
// jsdom 没有 Element.scrollTo，Naive 下拉的虚拟列表定位时会调它
Element.prototype.scrollTo = Element.prototype.scrollTo || (() => {})
import {
  choosePackZip,
  cleanLibraryOrphans,
  commitLibraryImport,
  deleteLibraryItem,
  discoverLibrary,
  linkLibraryImport,
  listLibraryItems,
  listPacks,
  packAction,
  pickImportImages,
  relocateLibraryItem,
  rescanLibrary,
  restoreLibraryItem,
  scanLibraryOrphans,
  trashLibraryItem,
  updateLibraryItem,
}from '../../api/library.js'
import { listAssets, updateAssetBatch, updateAssetCard }from '../../api/cast.js'
import {
  favoriteEmojiStoryAsset,
  listEmojiStoryAssets,
  revealEmojiStoryAsset,
  setEmojiStoryRoot,
}from '../../api/emojiStory.js'
import { chooseFolder }from '../../api/settings.js'

// 搜索是“停手 350 毫秒再发请求”，每个用例结束把页面卸掉：定时器跟着清，
// 不然上一个用例的延迟搜索会跑到下一个用例里，偷走它排好的 mockResolvedValueOnce。
enableAutoUnmount(afterEach)

// R39 深链用例需要 route.query 带 ?manage=packs，但下面既有用例都依赖空 query。
// vi.mock 的工厂是文件级提升的，没法按用例写死，所以让 useRoute 返回同一份可变对象：
// 默认就是空 query（既有用例的语义一点没变），需要深链的用例在 beforeEach 里替换，
// afterEach 再复原成 {}。
const routeState = vi.hoisted(() => ({ query: {} }))

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push: vi.fn() }),
}))

// 浏览用的立绘库替身：3 行（2 张立绘 + 1 张背景），带 facets。
// 按 game / character / favorite / search 过滤，和后端 list 的过滤语义一致。
const BROWSE_ROWS = [
  {
    id: 'a1', game: '千恋万花', character: '丛雨', body: '日常', face: '微笑',
    displayName: '丛雨日常', note: '备注一', favorite: false, tags: ['日常'], missing: false,
  },
  {
    id: 'a2', game: '千恋万花', character: '芦花', body: '日常', face: '生气',
    displayName: '', note: '', favorite: true, tags: [], missing: false,
  },
  {
    id: 'b1', game: '背景', character: '教室', body: 'manual', face: '教室_白天',
    displayName: '', note: '', favorite: false, tags: [], missing: false,
  },
]

function browseLibraryMock(params = {}) {
  let items = BROWSE_ROWS
  if (params.trash) {
    items = []
  }else {
    if (params.game) items = items.filter((i) => i.game === params.game)
    if (params.character) items = items.filter((i) => i.character === params.character)
    if (params.favorite) items = items.filter((i) => i.favorite)
    if (params.search) {
      items = items.filter((i) =>
        `${i.game} ${i.character} ${i.body} ${i.face} ${(i.tags || []).join(' ')}`.includes(params.search),
      )
    }
  }
  return Promise.resolve({
    items,
    total: items.length,
    tags: ['日常'],
    games: ['千恋万花', '背景', '道具'],
    gameCharacters: { 千恋万花: ['丛雨', '芦花'], 背景: ['教室'], 道具: [] },
    scopedGames: ['千恋万花'],
  })
}

function mockBrowseLibrary() {
  vi.mocked(listLibraryItems).mockImplementation(browseLibraryMock)
}

vi.mock('../../api/library.js', () => ({
  listLibraryItems: vi.fn(async (params = {}) => browseLibraryMock(params)),
  libraryThumbUrl: (id, trash) => `/library-thumb?id=${id}${trash ? '&trash=1' : ''}`,
  libraryImageUrl: (id, trash) => `/library-image?id=${id}${trash ? '&trash=1' : ''}`,
  updateLibraryItem: vi.fn(async (id, payload) => ({ id, ...payload })),
  trashLibraryItem: vi.fn(async (id) => ({ id })),
  restoreLibraryItem: vi.fn(async (id) => ({ id })),
  deleteLibraryItem: vi.fn(async () => ({ deleted: true })),
  revealLibraryItem: vi.fn(async () => ({ path: 'C:\\x\\a.png', selected: true })),
  pickImportImages: vi.fn(async () => ({ paths: [] })),
  commitLibraryImport: vi.fn(async () => ({ results: [], imported: 0, duplicate: 0, warning: 0, rejected: 0 })),
  linkLibraryImport: vi.fn(async () => ({ results: [], linked: 0, duplicate: 0, warning: 0, rejected: 0 })),
  discoverLibrary: vi.fn(async () => ({ candidates: [], total: 0, truncated: false, roots: [], unavailable: [] })),
  relocateLibraryItem: vi.fn(async (id, path) => ({ id, externalPath: path, missing: false })),
  listPacks: vi.fn(async () => ({ packs: [] })),
  packAction: vi.fn(async () => ({})),
  rescanLibrary: vi.fn(async () => ({ cleared: true, restarting: true })),
  scanLibraryOrphans: vi.fn(async () => ({ images: 0, thumbs: 0, total: 0, bytes: 0, preview: [] })),
  cleanLibraryOrphans: vi.fn(async () => ({ removed: 0, bytes: 0, total: 0 })),
  choosePackZip: vi.fn(async () => ({ path: 'F:\\packs\\新包.zip' })),
}))

// 素材库路径框旁的“浏览…”：服务端原生文件夹框。
vi.mock('../../api/settings.js', () => ({
  chooseFolder: vi.fn(async () => ({ path: '' })),
}))

// BGM / 音效还走 forge-assets（音频进不了图片库）；立绘/背景已经不走这里了。
const emojiLibraryMock = vi.hoisted(() => async () => ({
  root: 'F:\\Assets\\表情包库',
  total: 3,
  galgame: 2,
  other: 1,
  favorites: 1,
  items: [
    { id: 'a', name: '丛雨_笑', category: 'galgame', favorite: true, url: '/emoji/a.png' },
    { id: 'b', name: '从雨_哭', category: 'galgame', favorite: false, url: '/emoji/b.png' },
    { id: 'c', name: '猫猫', category: 'other', favorite: false, url: '/emoji/c.png' },
  ],
}))

vi.mock('../../api/emojiStory.js', () => ({
  listEmojiStoryAssets: vi.fn(emojiLibraryMock),
  setEmojiStoryRoot: vi.fn(async (root) => ({
    root,
    total: 0,
    galgame: 0,
    other: 0,
    favorites: 0,
    items: [],
  })),
  favoriteEmojiStoryAsset: vi.fn(async (id, favorite) => ({ id, favorite })),
  revealEmojiStoryAsset: vi.fn(async (id) => ({ path: `F:\\表情\\${id}.png`, selected: true })),
}))

vi.mock('../../api/cast.js', () => ({
  listAssets: vi.fn(async (kind) => {
    if (kind === 'bgm') {
      return {
        items: [
          { key: 'b1', kind: 'bgm', name: 'bgm1.wav', displayName: 'bgm1', group: '通用', path: '/x/bgm1.wav', size: 1024, favorite: false, tags: ['日常'] },
          { key: 'b2', kind: 'bgm', name: 'bgm2.wav', displayName: 'bgm2', group: '通用', path: '/x/bgm2.wav', size: 2048, favorite: true, tags: [] },
        ],
      }
    }
    return {
      items: [
        { key: 's1', kind: 'sfx', name: 'se1.wav', displayName: 'se1', group: '通用', path: '/x/se1.wav', size: 512, favorite: false, tags: [] },
      ],
    }
  }),
  assetMediaUrl: (path) => `/asset-media?path=${encodeURIComponent(path)}`,
  updateAssetCard: vi.fn(async (kind, key, patch) => ({
    kind, key, card: { favorite: false, tags: [], displayName: '', ...patch },
  })),
  updateAssetBatch: vi.fn(async (kind, keys, patch) => ({
    kind,
    count: keys.length,
    cards: keys.map((key) => ({ key, card: { favorite: false, tags: [], displayName: '', ...patch } })),
  })),
}))

function mountPage() {
  return mount(AssetsPage, { global: { plugins: [createPinia()] } })
}

async function switchTab(wrapper, label) {
  const tab = wrapper.findAll('.n-tabs-tab').find((b) => b.text().includes(label))
  await tab.trigger('click')
  await flushPromises()
}

function searchInput(wrapper) {
  return wrapper.findComponent('.search').find('input')
}

function pageItems(wrapper) {
  return wrapper.findAll('.n-pagination-item')
}

function nextPageBtn(wrapper) {
  return pageItems(wrapper).filter((i) => i.classes().includes('n-pagination-item--button')).at(-1)
}

function findButton(wrapper, text) {
  return wrapper.findAll('button').find((b) => b.text().includes(text))
}

// 方案 B 二期：浏览的立绘/背景 tab 读立绘库（GET /api/library），
// 作品/角色下拉来自 facets（games / gameCharacters），不再走 forge-cast 实时扫。
describe('AssetsPage浏览（方案B二期）：一个库、一个搜索、一个收藏', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    routeState.query = {}
    mockBrowseLibrary()
    // 有的用例把表情包库换成 50 张的大库：clearAllMocks 不还原实现，这里换回 3 张的默认库。
    vi.mocked(listEmojiStoryAssets).mockImplementation(emojiLibraryMock)
  })

  it('作品和角色选择都是下拉框，作品下拉只放真作品（背景/道具是伪作品名，不进下拉）', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const workSelect = wrapper.findComponent('#work-select')
    expect(workSelect.exists()).toBe(true)
    expect(workSelect.props('options').map((o) => o.label)).toEqual(['千恋万花'])
    const roleSelect = wrapper.findComponent('#role-select')
    expect(roleSelect.exists()).toBe(true)
    expect(roleSelect.props('options').map((o) => o.label)).toEqual(['丛雨', '芦花'])
    // 角色 chips 已经删了：全站没有 .chip-btn
    expect(wrapper.findAll('.chip-btn')).toHaveLength(0)
  })

  it('筛选和tabs在顶栏同一行，列表里没有筛选行', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const toolbar = wrapper.find('.toolbar')
    expect(toolbar.find('.tabs').exists()).toBe(true)
    expect(toolbar.find('.filters').exists()).toBe(true)
    expect(toolbar.find('#work-select').exists()).toBe(true)
    expect(toolbar.find('#role-select').exists()).toBe(true)
    // 列表列里没有筛选行（以前的 .work-select-row / .chips 在列表里）
    expect(wrapper.find('.list-col').find('.filters').exists()).toBe(false)
    expect(wrapper.find('.list-col').find('#work-select').exists()).toBe(false)
    expect(wrapper.find('.list-col').find('#role-select').exists()).toBe(false)
  })

  it('表情包tab展示缩略图，可按分类筛、可收藏，张数只在tab角标里写一遍', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).not.toHaveBeenCalled()
    await switchTab(wrapper, '表情包')
    // tab 角标已经有 3，列表头不再重复一行“共3张 · Galgame2 · 其他1”
    expect(wrapper.find('.tab-count').text()).toBe('3')
    expect(wrapper.text()).not.toContain('共3张 · Galgame2 · 其他1')
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(3)
    expect(wrapper.find('.library-emoji-card img').attributes('src')).toBe('/emoji/a.png')
    await wrapper.findComponent('.emoji-category-select').vm.$emit('update:value', 'other')
    await flushPromises()
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(1)
    expect(wrapper.text()).toContain('猫猫')
    await wrapper.find('.emoji-star').trigger('click')
    await flushPromises()
    expect(favoriteEmojiStoryAsset).toHaveBeenCalledWith('c', true)
    expect(wrapper.find('.library-emoji-card.favorite').exists()).toBe(true)
    await wrapper.findComponent('.emoji-category-select').vm.$emit('update:value', 'all')
    await searchInput(wrapper).setValue('Galgame')
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(2)
  })

  // ---- 搜索：停手就搜、一键清空；空态给出路 ----
  const settleSearch = async () => {
    await new Promise((resolve) => setTimeout(resolve, 450))
    await flushPromises()
  }

  it('搜索框停手350毫秒自己搜，不用按回车；有字时出清空键', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const input = searchInput(wrapper)
    expect(input.attributes('placeholder')).toBe('在“丛雨”里搜表情、标签')
    expect(wrapper.find('.search-clear').exists()).toBe(false)
    await input.setValue('日常')
    await flushPromises()
    // 刚打完字还没到 350 毫秒：请求还没发
    expect(vi.mocked(listLibraryItems)).toHaveBeenLastCalledWith(expect.objectContaining({ search: '' }))
    await settleSearch()
    expect(vi.mocked(listLibraryItems)).toHaveBeenLastCalledWith(expect.objectContaining({ search: '日常' }))
    expect(wrapper.findAll('.asset-item')).toHaveLength(1)
    expect(wrapper.findAll('.asset-item')[0].text()).toContain('丛雨日常')
    expect(wrapper.find('.search-clear').exists()).toBe(true)
  })

  it('点清空键或按 Esc 回到全部结果', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const input = searchInput(wrapper)
    await input.setValue('日常')
    await settleSearch()
    expect(vi.mocked(listLibraryItems)).toHaveBeenLastCalledWith(expect.objectContaining({ search: '日常' }))
    await wrapper.find('.search-clear').trigger('click')
    await flushPromises()
    expect(input.element.value).toBe('')
    expect(vi.mocked(listLibraryItems)).toHaveBeenLastCalledWith(expect.objectContaining({ search: '' }))
    expect(wrapper.findAll('.asset-item')[0].text()).toContain('丛雨日常')

    await input.setValue('日常')
    await settleSearch()
    await input.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(input.element.value).toBe('')
    expect(vi.mocked(listLibraryItems)).toHaveBeenLastCalledWith(expect.objectContaining({ search: '' }))
    expect(wrapper.findAll('.asset-item')[0].text()).toContain('丛雨日常')
  })

  it('搜不到时空态里给一个“清空搜索”，点一下回全部', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await searchInput(wrapper).setValue('zzz')
    await settleSearch()
    expect(wrapper.text()).toContain('没找到和“zzz”有关的素材')
    await wrapper.find('.empty-actions').find('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.asset-item')).toHaveLength(1)
    expect(wrapper.findAll('.asset-item')[0].text()).toContain('丛雨日常')
  })

  it('浏览空态里点“导入图片”直接进管理并弹选图框', async () => {
    // 第一次是作品/角色清单：空库。后面的列表调用照默认实现走。
    vi.mocked(listLibraryItems).mockResolvedValueOnce({
      items: [], total: 0, tags: [], games: [], gameCharacters: {}, scopedGames: [],
    })
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    expect(wrapper.text()).toContain('立绘库是空的')
    await wrapper.find('.empty-actions').findAll('button').find((b) => b.text() === '导入图片').trigger('click')
    await flushPromises()
    expect(pickImportImages).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('回收站')
  })

  // ---- 表情包：翻页不闪、翻着看、定位文件、换库路径能选 ----
  function mockBigEmoji() {
    const items = Array.from({ length: 50 }, (_, index) => ({
      id: `e${index + 1}`, name: `表情${index + 1}`, category: 'galgame', favorite: false,
      url: `/emoji/e${index + 1}.png`,
    }))
    const state = { hold: false, release: null, params: [] }
    vi.mocked(listEmojiStoryAssets).mockImplementation(async (params = {}) => {
      state.params.push(params)
      const offset = Number(params.offset) || 0
      const data = {
        root: 'R', total: items.length, galgame: items.length, other: 0, favorites: 0,
        items: items.slice(offset, offset + 24),
      }
      if (state.hold && offset > 0) {
        state.hold = false
        return new Promise((resolve) => {
          state.release = () => resolve(data)
        })
      }
      return data
    })
    return state
  }

  it('翻页时旧图墙留在原地变淡，新页到了再换，不塌成一行字', async () => {
    const state = mockBigEmoji()
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(24)
    state.hold = true
    await nextPageBtn(wrapper).trigger('click')
    await flushPromises()
    const grid = wrapper.find('.library-emoji-grid')
    expect(grid.classes()).toContain('refreshing')
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(24)
    expect(wrapper.find('.library-emoji-card span').text()).toBe('表情1')
    expect(wrapper.find('.emoji-page-summary').text()).toContain('第1/3页')
    state.release()
    await flushPromises()
    expect(grid.classes()).not.toContain('refreshing')
    expect(wrapper.find('.library-emoji-card span').text()).toBe('表情25')
    expect(wrapper.find('.emoji-page-summary').text()).toContain('第2/3页')
  })

  it('预览栏的上一张/下一张翻着看，到页尾再翻就是换页', async () => {
    mockBigEmoji()
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    const title = () => wrapper.find('.preview-nav .preview-title').text()
    await wrapper.findAll('.library-emoji-card')[2].trigger('click')
    expect(title()).toBe('表情3')
    expect(wrapper.find('.preview-col .hint').text()).toContain('第3张')
    await wrapper.find('button[aria-label="下一张"]').trigger('click')
    await nextTick()
    expect(title()).toBe('表情4')

    await wrapper.findAll('.library-emoji-card')[23].trigger('click')
    expect(title()).toBe('表情24')
    await wrapper.find('button[aria-label="下一张"]').trigger('click')
    await flushPromises()
    expect(title()).toBe('表情25')
    expect(wrapper.find('.emoji-page-summary').text()).toContain('第2/3页')
    await wrapper.find('button[aria-label="上一张"]').trigger('click')
    await flushPromises()
    expect(title()).toBe('表情24')
    expect(wrapper.find('.emoji-page-summary').text()).toContain('第1/3页')
    await wrapper.find('button[aria-label="下一张"]').trigger('click')
    await flushPromises()
    expect(title()).toBe('表情25')
  })

  it('图墙里按左右方向键也能翻，焦点跟着挪', async () => {
    mockBigEmoji()
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    await wrapper.findAll('.library-emoji-card')[0].trigger('click')
    await wrapper.find('.library-emoji-grid').trigger('keydown', { key: 'ArrowRight' })
    await nextTick()
    expect(wrapper.find('.preview-nav .preview-title').text()).toBe('表情2')
    await wrapper.find('.library-emoji-grid').trigger('keydown', { key: 'ArrowLeft' })
    await nextTick()
    expect(wrapper.find('.preview-nav .preview-title').text()).toBe('表情1')
  })

  it('预览栏“在文件夹中显示”定位到这一张文件', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    await wrapper.findAll('.library-emoji-card')[0].trigger('click')
    await findButton(wrapper, '在文件夹中显示').trigger('click')
    await flushPromises()
    expect(revealEmojiStoryAsset).toHaveBeenCalledWith('a')
  })

  it('更换库面板里点“浏览…”弹原生文件夹框，选完把路径回填', async () => {
    vi.mocked(chooseFolder).mockResolvedValue({ path: 'G:\\表情库' })
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    await wrapper.findAll('button').find((button) => button.text() === '更换库').trigger('click')
    await findButton(wrapper, '浏览…').trigger('click')
    await flushPromises()
    expect(chooseFolder).toHaveBeenCalledWith(null, 'F:\\Assets\\表情包库')
    expect(wrapper.findComponent('.emoji-root-input').find('input').element.value).toBe('G:\\表情库')
  })

  it('表情包搜过词再切走、切回来，不再按旧词筛着', async () => {
    const state = mockBigEmoji()
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    await searchInput(wrapper).setValue('表情1')
    await settleSearch()
    expect(state.params.at(-1).search).toBe('表情1')
    await switchTab(wrapper, '立绘')
    await switchTab(wrapper, '表情包')
    expect(state.params.at(-1).search).toBe('')
    expect(searchInput(wrapper).element.value).toBe('')
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(24)
  })

  it('BGM 选中一段后搜了个词把它筛掉，预览栏跟着清空', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    await wrapper.findAll('.asset-item')[0].trigger('click')
    await flushPromises()
    expect(wrapper.find('.preview-col').text()).toContain('bgm1')
    await searchInput(wrapper).setValue('zzz')
    await nextTick()
    expect(wrapper.findAll('.asset-item')).toHaveLength(0)
    expect(wrapper.find('.preview-col').text()).toContain('没有选中素材')
  })

  it('表情包库路径平时收着，点“更换库”才出来，切换后收起并重读', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    expect(wrapper.findComponent('.emoji-root-input').exists()).toBe(false)

    const change = wrapper.findAll('button').find((button) => button.text() === '更换库')
    await change.trigger('click')
    const input = wrapper.findComponent('.emoji-root-input').find('input')
    expect(input.exists()).toBe(true)
    expect(input.element.value).toBe('F:\\Assets\\表情包库')
    expect(change.attributes('aria-expanded')).toBe('true')

    await input.setValue('G:\\表情')
    await wrapper.findAll('button').find((button) => button.text() === '切换库').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(setEmojiStoryRoot).toHaveBeenCalledWith('G:\\表情')
    expect(wrapper.findComponent('.emoji-root-input').exists()).toBe(false)
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(3)
  })

  it('点表情包在预览栏里看大图，换分类后列表里没有它就清空预览', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    const preview = wrapper.find('.preview-col')
    expect(preview.text()).toContain('没有选中素材')

    const card = wrapper.findAll('.library-emoji-card')[1]
    await card.trigger('click')
    expect(card.classes()).toContain('current')
    expect(preview.find('img').attributes('src')).toBe('/emoji/b.png')
    expect(preview.text()).toContain('从雨_哭')
    expect(preview.text()).toContain('Galgame')
    expect(preview.text()).not.toContain('没有选中素材')

    // 预览栏里也能收藏，和卡片角上的星是同一个状态
    await preview.findAll('button').find((button) => button.text().includes('收藏')).trigger('click')
    await flushPromises()
    expect(favoriteEmojiStoryAsset).toHaveBeenCalledWith('b', true)
    expect(preview.text()).toContain('取消收藏')

    // 换到“其他”分类，从雨_哭 不在这一页了，预览跟着清掉
    await wrapper.findComponent('.emoji-category-select').vm.$emit('update:value', 'other')
    await flushPromises()
    expect(preview.text()).toContain('没有选中素材')
    expect(wrapper.findAll('.library-emoji-card')[0].classes()).not.toContain('current')
  })

  it('表情包大库按24张一页，页码和上一页下一页直接换页', async () => {
    const all = Array.from({ length: 70 }, (_, index) => ({
      id: `emoji-${index}.png`,
      name: `表情${index + 1}`,
      category: 'galgame',
      categoryLabel: 'Galgame',
      favorite: false,
      url: `/emoji/${index}.png`,
      thumbUrl: `/thumb/${index}.png`,
    }))
    vi.mocked(listEmojiStoryAssets)
      .mockResolvedValueOnce({
        root: 'F:\\Assets\\表情包库', total: 70, allTotal: 70, galgame: 70, other: 0,
        items: all.slice(0, 24), hasMore: true,
      })
      .mockResolvedValueOnce({
        root: 'F:\\Assets\\表情包库', total: 70, allTotal: 70, galgame: 70, other: 0,
        items: all.slice(24, 48), hasMore: true,
      })
      .mockResolvedValueOnce({
        root: 'F:\\Assets\\表情包库', total: 70, allTotal: 70, galgame: 70, other: 0,
        items: all.slice(48), hasMore: false,
      })
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await switchTab(wrapper, '表情包')

    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenCalledWith(expect.objectContaining({
      offset: 0, limit: 24, search: '', category: 'all', favorite: false,
    }))
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(24)
    expect(wrapper.find('.emoji-page-summary').text()).toBe('第1/3页')
    expect(wrapper.find('.n-pagination-item--active').text()).toBe('1')

    const pageButtons = pageItems(wrapper)
    await pageButtons.find((button) => button.text() === '2').trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({
      offset: 24, limit: 24,
    }))
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(24)
    expect(wrapper.find('.emoji-page-summary').text()).toBe('第2/3页')

    await pageButtons.find((button) => button.text() === '3').trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({
      offset: 48, limit: 24,
    }))
    expect(wrapper.findAll('.library-emoji-card')).toHaveLength(22)
    expect(wrapper.find('.emoji-page-summary').text()).toBe('第3/3页')
    expect(nextPageBtn(wrapper).classes()).toContain('n-pagination-item--disabled')
    expect(wrapper.find('.library-more').exists()).toBe(false)
  })

  it('刷新表情包会绕过后端目录快照', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await switchTab(wrapper, '表情包')
    const refresh = wrapper.findAll('button').find((button) => button.text().includes('刷新表情包'))
    expect(refresh).toBeTruthy()
    await refresh.trigger('click')
    await flushPromises()
    expect(vi.mocked(listEmojiStoryAssets)).toHaveBeenLastCalledWith(expect.objectContaining({
      offset: 0, refresh: true,
    }))
  })

  it('改角色下拉框会按新角色读列表（game + character走服务端过滤）', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const roleSelect = wrapper.findComponent('#role-select')
    await roleSelect.vm.$emit('update:value', '芦花')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith({
      search: '', favorite: false, game: '千恋万花', character: '芦花', offset: 0,
    })
    // 换了角色，卡片就是芦花那张（displayName 为空，显示“组 / 表情”）
    expect(wrapper.text()).toContain('日常 / 生气')
  })

  it('BGM是卡片不是列表行：每张卡带音符图标和试听按钮', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    expect(wrapper.find('.bgm-list').exists()).toBe(false)
    expect(wrapper.find('.bgm-row').exists()).toBe(false)
    const cards = wrapper.findAll('.asset-item')
    expect(cards.length).toBe(2)
    for (const card of cards) {
      expect(card.find('.audio-icon svg').exists()).toBe(true)
      expect(card.text()).not.toContain('♪')
      const listen = card.findAll('button').find((b) => b.text().includes('试听'))
      expect(listen).toBeTruthy()
    }
    expect(wrapper.text()).toContain('bgm1')
  })

  it('BGM大库首屏只渲染12张，页码翻页不靠列表内滚', async () => {
    const tracks = Array.from({ length: 70 }, (_, index) => ({
      key: `b${index}`, kind: 'bgm', name: `bgm${index}.wav`, displayName: `bgm${index}`,
      group: '通用', path: `/x/bgm${index}.wav`, size: 1024, favorite: false, tags: [],
    }))
    vi.mocked(listAssets).mockResolvedValueOnce({ items: tracks })
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    expect(wrapper.findAll('.audio-card')).toHaveLength(12)
    expect(wrapper.find('.library-more').exists()).toBe(false)
    expect(wrapper.text()).toContain('第1/6页 · 共70段')
    const page2 = pageItems(wrapper).find((button) => button.text() === '2')
    await page2.trigger('click')
    expect(wrapper.findAll('.audio-card')).toHaveLength(12)
    expect(wrapper.text()).toContain('第2/6页 · 共70段')
  })

  it('音效也是同一套卡片网格', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '音效')
    const cards = wrapper.findAll('.asset-item')
    expect(cards.length).toBe(1)
    expect(cards[0].find('.audio-icon svg').exists()).toBe(true)
    expect(cards[0].text()).toContain('se1')
  })

  it('音频卡片收藏走素材档案，不改立绘库', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    await wrapper.find('.audio-card .manage-star').trigger('click')
    await flushPromises()
    expect(vi.mocked(updateAssetCard)).toHaveBeenCalledWith('bgm', 'b1', { favorite: true }, '')
    expect(vi.mocked(updateLibraryItem)).not.toHaveBeenCalled()
  })

  it('右侧可改音频显示名和标签，保存后列表同步', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    await wrapper.find('.audio-card').trigger('click')
    await wrapper.find('#audio-name-editor input').setValue('主题曲')
    await wrapper.find('#audio-tag-editor input').setValue('日常，舒缓')
    vi.mocked(updateAssetCard).mockResolvedValueOnce({
      kind: 'bgm', key: 'b1',
      card: { favorite: false, displayName: '主题曲', tags: ['日常', '舒缓'] },
    })
    await findButton(wrapper, '保存音频信息').trigger('click')
    await flushPromises()
    expect(vi.mocked(updateAssetCard)).toHaveBeenCalledWith('bgm', 'b1', {
      displayName: '主题曲', tags: ['日常', '舒缓'],
    }, '')
    expect(wrapper.find('.audio-card').text()).toContain('主题曲')
    expect(wrapper.find('.audio-card').text()).toContain('舒缓')
  })

  it('音频批量追加标签一次调用batch，并支持只看收藏', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, 'BGM')
    for (const box of wrapper.findAll('.audio-card .manage-check')) await box.trigger('click')
    await wrapper.findComponent('.audio-batch-tags').find('input').setValue('战斗，紧张')
    vi.mocked(updateAssetBatch).mockResolvedValueOnce({
      kind: 'bgm', count: 2,
      cards: [
        { key: 'b1', card: { favorite: false, displayName: 'bgm1', tags: ['日常', '战斗', '紧张'] } },
        { key: 'b2', card: { favorite: true, displayName: 'bgm2', tags: ['战斗', '紧张'] } },
      ],
    })
    await findButton(wrapper, '追加标签').trigger('click')
    await flushPromises()
    expect(vi.mocked(updateAssetBatch)).toHaveBeenCalledWith(
      'bgm', ['b1', 'b2'], { addTags: ['战斗', '紧张'] }, '',
    )
    await findButton(wrapper, '只看收藏').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.audio-card')).toHaveLength(1)
    expect(wrapper.find('.audio-card').text()).toContain('bgm2')
    await findButton(wrapper, '只看收藏').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.audio-card')).toHaveLength(2)
  })

  it('点一张立绘，预览图用 .preview-img完整显示，标题是卡片上的名字', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const card = wrapper.findAll('.asset-item')[0]
    await card.trigger('click')
    await flushPromises()
    const img = wrapper.find('img.preview-img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('alt')).toContain('丛雨日常')
    expect(wrapper.find('.preview-title').text()).toContain('丛雨日常')
  })

  it('背景tab = 背景 + 道具两次查询拼起来，卡片显示文件主名', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchTab(wrapper, '背景')
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ game: '背景' }),
    )
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ game: '道具' }),
    )
    const cards = wrapper.findAll('.asset-item')
    expect(cards).toHaveLength(1)
    expect(cards[0].text()).toContain('教室_白天')
  })

  it('立绘列表每页12张，页码换页走offset，不再用加载更多和内滚', async () => {
    const rows = Array.from({ length: 30 }, (_, index) => ({
      id: `s${index}`, game: '千恋万花', character: '丛雨', body: '日常', face: `表情${index}`,
      displayName: `丛雨${index}`, note: '', favorite: false, tags: [], missing: false,
    }))
    vi.mocked(listLibraryItems).mockImplementation(async (params = {}) => {
      if (!params.game) {
        return {
          items: rows.slice(0, 48), total: rows.length, tags: [], games: ['千恋万花', '背景', '道具'],
          gameCharacters: { 千恋万花: ['丛雨'], 背景: ['教室'], 道具: [] }, scopedGames: ['千恋万花'],
        }
      }
      const start = params.offset || 0
      return {
        items: rows.slice(start, start + 48), total: rows.length, tags: [], games: ['千恋万花', '背景', '道具'],
        gameCharacters: { 千恋万花: ['丛雨'], 背景: ['教室'], 道具: [] }, scopedGames: ['千恋万花'],
      }
    })
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    expect(wrapper.findAll('.asset-item')).toHaveLength(12)
    expect(wrapper.find('.library-more').exists()).toBe(false)
    expect(wrapper.text()).toContain('第1/3页 · 共30张')
    const page2 = pageItems(wrapper).find((button) => button.text() === '2')
    await page2.trigger('click')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ game: '千恋万花', offset: 12 }),
    )
    expect(wrapper.findAll('.asset-item')).toHaveLength(12)
    expect(wrapper.text()).toContain('第2/3页 · 共30张')
  })

  it('浏览搜索走服务端：回车后按search调列表，搜不到显示搜的词', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const search = searchInput(wrapper)
    await search.setValue('芦花')
    await search.trigger('keyup.enter')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ search: '芦花' }),
    )
    // 当前角色是丛雨，搜“芦花”在这一角色下没命中
    expect(wrapper.text()).toContain('没找到和“芦花”有关的素材')
  })

  it('只看收藏：点一下按favorite=1读列表，再点恢复', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await findButton(wrapper, '只看收藏').trigger('click')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ favorite: true }),
    )
    // 当前角色丛雨那张没收藏：说的是“这个角色还没收藏”，还给一个“看全部”
    expect(wrapper.text()).toContain('这个角色还没有收藏的立绘')
    const backToAll = wrapper.find('.empty-actions').findAll('button').find((b) => b.text() === '看全部')
    expect(backToAll.exists()).toBe(true)
    await backToAll.trigger('click')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      expect.objectContaining({ favorite: false }),
    )
    expect(wrapper.findAll('.asset-item')).toHaveLength(1)
  })

  it('浏览卡片点 ☆ 收藏：调update，favorite翻转且带上原displayName/note', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const star = wrapper.findAll('.manage-star')[0]
    await star.trigger('click')
    await flushPromises()
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('a1', {
      displayName: '丛雨日常', note: '备注一', favorite: true,
    })
  })

  it('浏览预览里点“移入回收站”调trash', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await wrapper.findAll('.asset-item')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '移入回收站').trigger('click')
    await flushPromises()
    expect(vi.mocked(trashLibraryItem)).toHaveBeenCalledWith('a1')
  })

  it('发现新素材：分组列出来，链接按（作品，角色，组，表情）分组调link-import', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    vi.mocked(discoverLibrary).mockResolvedValueOnce({
      candidates: [
        {
          path: 'F:\\Assets\\人物立绘\\Galgame角色\\千恋万花\\丛雨\\丛雨_姿势A_微笑.png',
          name: '丛雨_姿势A_微笑.png', size: 1024, mtime: 1700000000,
        },
        {
          path: 'F:\\Assets\\通用素材\\背景\\教室\\教室_白天.png',
          name: '教室_白天.png', size: 2048, mtime: 1700000000,
        },
      ],
      total: 2, truncated: false,
      roots: ['F:\\Assets\\人物立绘\\Galgame角色', 'F:\\Assets\\通用素材\\背景', 'F:\\Assets\\通用素材\\道具'],
      unavailable: [],
    })
    vi.mocked(linkLibraryImport).mockResolvedValueOnce({
      results: [{ name: '丛雨_姿势A_微笑.png', status: 'linked', reason: '' }],
      linked: 1, duplicate: 0, warning: 0, rejected: 0,
    })
    await findButton(wrapper, '发现新素材').trigger('click')
    await flushPromises()
    expect(wrapper.find('.discover-panel').exists()).toBe(true)
    expect(wrapper.findAll('.discover-group')).toHaveLength(2)
    const fields = wrapper.findAll('.discover-field').map((f) => f.find('input').element.value)
    expect(fields).toEqual(['千恋万花', '丛雨', '背景', '教室'])
    expect(wrapper.text()).toContain('丛雨_姿势A_微笑.png')
    expect(wrapper.text()).toContain('姿势A / 微笑')
    expect(wrapper.text()).toContain('教室_白天.png')
    await findButton(wrapper, '链接选中的').trigger('click')
    await flushPromises()
    expect(vi.mocked(linkLibraryImport)).toHaveBeenCalledTimes(2)
    expect(vi.mocked(linkLibraryImport)).toHaveBeenNthCalledWith(1, {
      paths: ['F:\\Assets\\人物立绘\\Galgame角色\\千恋万花\\丛雨\\丛雨_姿势A_微笑.png'],
      character: '丛雨', game: '千恋万花', body: '姿势A', face: '微笑', tags: [], force: false,
    })
    expect(vi.mocked(linkLibraryImport)).toHaveBeenNthCalledWith(2, {
      paths: ['F:\\Assets\\通用素材\\背景\\教室\\教室_白天.png'],
      character: '教室', game: '背景', body: 'manual', face: '教室_白天', tags: [], force: false,
    })
    expect(wrapper.text()).toContain('链接1张')
  })

  it('发现新素材：没东西时显示空态，不调link-import', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    vi.mocked(discoverLibrary).mockResolvedValueOnce({
      candidates: [], total: 0, truncated: false, roots: [], unavailable: [],
    })
    await findButton(wrapper, '发现新素材').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('没有新图片')
    expect(vi.mocked(linkLibraryImport)).not.toHaveBeenCalled()
  })

  it('失联行：卡片和预览都标“源文件找不到了”，点“重新定位”选新位置调relocate', async () => {
    const MISSING = {
      id: 'm1', game: '千恋万花', character: '丛雨', body: '姿势A', face: '微笑',
      displayName: '', note: '', favorite: false, tags: [], missing: true,
      source: 'link', externalPath: 'F:\\旧\\图.png',
    }
    vi.mocked(listLibraryItems).mockImplementation(async (params = {}) => {
      const facets = { games: ['千恋万花'], gameCharacters: { 千恋万花: ['丛雨'] }, scopedGames: [] }
      if (params.game === '千恋万花' && params.character === '丛雨') {
        return { items: [MISSING], total: 1, tags: [], ...facets }
      }
      return { items: [], total: 0, tags: [], ...facets }
    })
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    const card = wrapper.findAll('.asset-item')[0]
    expect(card.text()).toContain('源文件找不到了')
    await card.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('源文件找不到了，只剩索引')
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['F:\\新\\图.png'] })
    vi.mocked(relocateLibraryItem).mockResolvedValueOnce({
      ...MISSING, externalPath: 'F:\\新\\图.png', missing: false,
    })
    await findButton(wrapper, '重新定位').trigger('click')
    await flushPromises()
    expect(vi.mocked(relocateLibraryItem)).toHaveBeenCalledWith('m1', 'F:\\新\\图.png')
  })
})

const LIB_ITEMS = [
  {
    id: 'a1', game: '千恋万花', character: '丛雨', body: '日常', face: '微笑',
    displayName: '丛雨日常', note: '备注一', favorite: false, tags: ['日常'], missing: false,
  },
  {
    id: 'a2', game: '千恋万花', character: '芦花', body: '日常', face: '生气',
    displayName: '', note: '', favorite: true, tags: [], missing: false,
  },
]
const TRASH_ITEM = { ...LIB_ITEMS[0], deletedAt: '2026-11-20T10:00:00', favorite: false }
const PACKS = [
  { name: '包A', path: 'F:\\packs\\包A', source: 'builtin' },
  { name: '包B', path: 'D:\\包B', source: 'link' },
]
const PACK_ANALYSIS = {
  ok: true, errors: [], packName: '新包', sourceRoot: 'F:\\packs\\新包.zip',
  pbdCount: 1, txtCount: 2, pngCount: 3, fileCount: 6, totalBytes: 1024,
  games: ['千恋万花'], existing: false, pngPositionOk: true, pngChecked: 3,
}

async function enterManage(wrapper) {
  await findButton(wrapper, '管理').trigger('click')
  await flushPromises()
}

async function switchManageView(wrapper, label) {
  const tab = wrapper.findAll('.n-tabs-tab').find((b) => b.text().includes(label))
  await tab.trigger('click')
  await flushPromises()
}

function mockLibraryList() {
  vi.mocked(listLibraryItems).mockImplementation(async (params) => {
    if (params.trash) return { items: [TRASH_ITEM], total: 1, tags: [] }
    if (params.favorite) return { items: [LIB_ITEMS[1]], total: 1, tags: [] }
    return { items: LIB_ITEMS, total: LIB_ITEMS.length, tags: ['日常'] }
  })
}

describe('AssetsPage管理（R34）：立绘库管理 + 素材包', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    routeState.query = {}
    mockLibraryList()
    vi.mocked(listPacks).mockResolvedValue({ packs: PACKS })
    vi.mocked(packAction).mockImplementation(async (payload) => {
      if (payload.action === 'preview') return PACK_ANALYSIS
      if (payload.action === 'copy' || payload.action === 'link') return { ...PACK_ANALYSIS, restartRequired: true }
      if (payload.action === 'delete') return { ok: true, name: payload.name, restartRequired: true }
      if (payload.action === 'remove-link') return { ok: true }
      return {}
    })
  })

  it('点“管理”进管理视图，调GET /api/library列出全部立绘', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      { search: '', favorite: false, trash: false, offset: 0 },
    )
    expect(wrapper.text()).toContain('丛雨日常')
    expect(wrapper.text()).toContain('芦花')
    // 浏览 tab 收起来了，管理子视图在位
    expect(wrapper.text()).toContain('回收站')
    expect(wrapper.text()).toContain('素材包')
  })

  it('收藏视图调favorite=1，回收站视图调trash=1', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '收藏')
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      { search: '', favorite: true, trash: false, offset: 0 },
    )
    await switchManageView(wrapper, '回收站')
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      { search: '', favorite: false, trash: true, offset: 0 },
    )
    expect(wrapper.text()).toContain('丛雨日常')
  })

  it('管理搜索走服务端：回车后按search调列表', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    const search = searchInput(wrapper)
    await search.setValue('丛雨')
    await search.trigger('keyup.enter')
    await flushPromises()
    expect(vi.mocked(listLibraryItems)).toHaveBeenCalledWith(
      { search: '丛雨', favorite: false, trash: false, offset: 0 },
    )
  })

  it('点 ☆ 收藏：调update，favorite翻转且带上原displayName/note', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    const star = wrapper.findAll('.manage-star')[0]
    await star.trigger('click')
    await flushPromises()
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('a1', {
      displayName: '丛雨日常', note: '备注一', favorite: true,
    })
  })

  it('标签保存：改标签框后调update，tags按逗号拆成列表', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    const editor = wrapper.find('#tag-editor input')
    expect(editor.element.value).toBe('日常')
    await editor.setValue('日常，微笑')
    await findButton(wrapper, '保存标签').trigger('click')
    await flushPromises()
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('a1', {
      displayName: '丛雨日常', note: '备注一', favorite: false, tags: ['日常', '微笑'],
    })
  })

  it('移入回收站：预览区按钮调trash；回收站里恢复调restore', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '移入回收站').trigger('click')
    await flushPromises()
    expect(vi.mocked(trashLibraryItem)).toHaveBeenCalledWith('a1')
    await switchManageView(wrapper, '回收站')
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '恢复').trigger('click')
    await flushPromises()
    expect(vi.mocked(restoreLibraryItem)).toHaveBeenCalledWith('a1')
  })

  it('彻底删除要点两次才调delete，第一次只改按钮文案', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '回收站')
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '彻底删除').trigger('click')
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).not.toHaveBeenCalled()
    expect(findButton(wrapper, '确认彻底删除').exists()).toBe(true)
    await findButton(wrapper, '确认彻底删除').trigger('click')
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).toHaveBeenCalledWith('a1')
  })

  it('双击的第二次点击不会绕过彻底删除确认', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '回收站')
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '彻底删除').trigger('click')
    await flushPromises()
    findButton(wrapper, '确认彻底删除').element.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).not.toHaveBeenCalled()
    expect(findButton(wrapper, '确认彻底删除').exists()).toBe(true)
    await findButton(wrapper, '确认彻底删除').trigger('click')
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).toHaveBeenCalledWith('a1')
  })

  it('批量：勾两张后批量收藏逐项调update，汇总成功数', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    for (const box of wrapper.findAll('.manage-check')) {
      await box.trigger('click')
    }
    await flushPromises()
    expect(wrapper.text()).toContain('已选2张')
    // 注意：顶栏也有个「收藏」子视图 tab，批量按钮在列表列的操作栏里，得按区域找。
    const batchFavoriteBtn = wrapper
      .find('.list-col')
      .findAll('.manage-bar button')
      .find((b) => b.text() === '收藏')
    await batchFavoriteBtn.trigger('click')
    await flushPromises()
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledTimes(2)
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('a1', {
      displayName: '丛雨日常', note: '备注一', favorite: true,
    })
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('a2', {
      displayName: '', note: '', favorite: true,
    })
    expect(wrapper.text()).toContain('批量收藏：成功2张')
  })

  it('批量彻底删除也要点两次确认', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '回收站')
    await wrapper.findAll('.manage-check')[0].trigger('click')
    await flushPromises()
    await findButton(wrapper, '彻底删除').trigger('click')
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).not.toHaveBeenCalled()
    await findButton(wrapper, '确认彻底删除').trigger('click')
    await flushPromises()
    expect(vi.mocked(deleteLibraryItem)).toHaveBeenCalledWith('a1')
  })

  it('导入图片选框未返回时不能再次弹框', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    let resolvePick
    vi.mocked(pickImportImages).mockImplementationOnce(() => new Promise((resolve) => { resolvePick = resolve }))
    const importButton = findButton(wrapper, '导入图片')
    await importButton.trigger('click')
    await importButton.trigger('click')
    expect(vi.mocked(pickImportImages)).toHaveBeenCalledTimes(1)
    resolvePick({ paths: [] })
    await flushPromises()
  })

  it('导入图片：选框回路径后填作品/角色提交，显示导入汇总', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['C:\\import\\a.png', 'C:\\import\\b.png'] })
    vi.mocked(commitLibraryImport).mockResolvedValueOnce({
      results: [
        { name: 'a.png', status: 'imported', reason: '' },
        { name: 'b.png', status: 'duplicate', reason: '库里已经有这张图了' },
      ],
      imported: 1, duplicate: 1, warning: 0, rejected: 0,
    })
    await findButton(wrapper, '导入图片').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('a.png')
    await wrapper.find('#import-game input').setValue('千恋万花')
    await wrapper.find('#import-character input').setValue('丛雨')
    await wrapper.find('#import-tags input').setValue('日常，微笑')
    await findButton(wrapper, '确认导入').trigger('click')
    await flushPromises()
    expect(vi.mocked(commitLibraryImport)).toHaveBeenCalledWith({
      paths: ['C:\\import\\a.png', 'C:\\import\\b.png'],
      character: '丛雨', game: '千恋万花', tags: ['日常', '微笑'], force: false,
    })
    expect(wrapper.text()).toContain('导入1张，重复1张')
    expect(wrapper.text()).toContain('已导入')
  })

  it('链接导入：面板标题是链接导入，提交调link-import，汇总显示链接数', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['C:\\link\\a.png'] })
    vi.mocked(linkLibraryImport).mockResolvedValueOnce({
      results: [{ name: 'a.png', status: 'linked', reason: '' }],
      linked: 1, duplicate: 0, warning: 0, rejected: 0,
    })
    await findButton(wrapper, '链接导入').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('链接导入')
    expect(wrapper.text()).toContain('只记路径')
    await wrapper.find('#import-game input').setValue('千恋万花')
    await wrapper.find('#import-character input').setValue('丛雨')
    await findButton(wrapper, '确认链接').trigger('click')
    await flushPromises()
    expect(vi.mocked(linkLibraryImport)).toHaveBeenCalledWith({
      paths: ['C:\\link\\a.png'], character: '丛雨', game: '千恋万花', tags: [], force: false,
    })
    expect(vi.mocked(commitLibraryImport)).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('链接1张')
    expect(wrapper.text()).toContain('已链接')
  })

  it('链接导入失败后，再点导入图片不残留链接模式', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockRejectedValueOnce(new Error('文件夹框没有响应'))
    await findButton(wrapper, '链接导入').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('文件夹框没有响应')
    await findButton(wrapper, '取消').trigger('click')
    await flushPromises()
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['C:\\import\\a.png'] })
    await findButton(wrapper, '导入图片').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('只记路径')
    expect(wrapper.text()).toContain('确认导入')
  })

  it('导入图片：选框没选到图就不开面板', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: [] })
    await findButton(wrapper, '导入图片').trigger('click')
    await flushPromises()
    expect(wrapper.find('#import-game').exists()).toBe(false)
  })

  it('导入提交失败显示后端原文', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['C:\\import\\a.png'] })
    vi.mocked(commitLibraryImport).mockRejectedValueOnce(new Error('角色名里有不能当文件夹名的字符。'))
    await findButton(wrapper, '导入图片').trigger('click')
    await flushPromises()
    await wrapper.find('#import-game input').setValue('千恋万花')
    await wrapper.find('#import-character input').setValue('丛雨')
    await findButton(wrapper, '确认导入').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('角色名里有不能当文件夹名的字符。')
  })

  it('作品名、角色名没填全时“确认导入”不可点，不发请求', async () => {
    const wrapper = mountPage()
    // 进页面那一次读作品清单，带上作品和角色，导入面板的下拉建议从这里来。
    vi.mocked(listLibraryItems).mockResolvedValueOnce({
      items: [], total: 0, tags: [], games: ['千恋万花'],
      gameCharacters: { 千恋万花: ['丛雨', '芦花'] }, scopedGames: [],
    })
    await flushPromises()
    await enterManage(wrapper)
    vi.mocked(pickImportImages).mockResolvedValueOnce({ paths: ['C:\\import\\a.png'] })
    await findButton(wrapper, '导入图片').trigger('click')
    await flushPromises()
    const confirm = () => wrapper.findAll('button').find((b) => b.text().includes('确认导入'))
    expect(confirm().attributes('disabled')).toBeDefined()
    await wrapper.find('#import-game input').setValue('千恋万花')
    await nextTick()
    expect(confirm().attributes('disabled')).toBeDefined()
    await wrapper.find('#import-character input').setValue('丛雨')
    await nextTick()
    expect(confirm().attributes('disabled')).toBeUndefined()
    // 作品、角色的下拉建议来自库里已有的名字
    const gameOptions = wrapper.findComponent('#import-game').props('options').map((o) => o.value)
    expect(gameOptions).toEqual(['千恋万花'])
    const roleOptions = wrapper.findComponent('#import-character').props('options').map((o) => o.value)
    expect(roleOptions).toEqual(['丛雨', '芦花'])
  })

  it('素材包 tab 的角标写出已装数量', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '素材包')
    const packTab = wrapper.findAll('.n-tabs-tab').find((b) => b.text().includes('素材包'))
    expect(packTab.find('.tab-count').text()).toBe('2')
  })

  it('跨页勾选后批量收藏，不在本页的那几张显示名和备注也原样带回', async () => {
    // 14 行、每页 12：第 1 页勾满，翻到第 2 页再勾 1 张，一共 13 张。
    const rows = Array.from({ length: 14 }, (_, index) => ({
      id: `m${index + 1}`, game: '千恋万花', character: '丛雨', body: '日常', face: `表情${index + 1}`,
      displayName: `名字${index + 1}`, note: `备注${index + 1}`, favorite: false, tags: [], missing: false,
    }))
    vi.mocked(listLibraryItems).mockImplementation(async (params = {}) => {
      const offset = Number(params.offset) || 0
      return { items: rows.slice(offset, offset + 12), total: rows.length, tags: [] }
    })
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await wrapper.findAll('button').find((b) => b.text() === '全选本页').trigger('click')
    await nextPageBtn(wrapper).trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.manage-card')).toHaveLength(2)
    await wrapper.findAll('.manage-check')[0].trigger('click')
    expect(wrapper.text()).toContain('已选13张')
    await wrapper
      .find('.list-col')
      .findAll('.manage-bar button')
      .find((b) => b.text() === '收藏')
      .trigger('click')
    await flushPromises()
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledTimes(13)
    // 第 1 页的 m1 早就不在当前页上了，靠勾选时记下的那份带回去，不能写成空
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('m1', {
      displayName: '名字1', note: '备注1', favorite: true,
    })
    expect(vi.mocked(updateLibraryItem)).toHaveBeenCalledWith('m13', {
      displayName: '名字13', note: '备注13', favorite: true,
    })
  })

  it('二次确认只当真几秒：6 秒没点，“确认彻底删除”自己退回第一下', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '回收站')
    await wrapper.findAll('.manage-card')[0].trigger('click')
    await flushPromises()
    // 进到“点第一下”之前才换假时钟：flushPromises 自己也靠定时器，换了会卡住。
    const armed = () => wrapper.findAll('button').some((b) => b.text() === '确认彻底删除')
    vi.useFakeTimers()
    try {
      await findButton(wrapper, '彻底删除').trigger('click')
      expect(armed()).toBe(true)
      vi.advanceTimersByTime(6000)
      await nextTick()
      expect(armed()).toBe(false)
      expect(findButton(wrapper, '彻底删除').exists()).toBe(true)
      expect(vi.mocked(deleteLibraryItem)).not.toHaveBeenCalled()
    }finally {
      vi.useRealTimers()
    }
  })

  it('素材包视图列出已装的包，预览后复制导入，删除要点两次', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '素材包')
    expect(vi.mocked(listPacks)).toHaveBeenCalled()
    expect(wrapper.text()).toContain('包A')
    expect(wrapper.text()).toContain('包B')
    expect(wrapper.text()).toContain('链接')
    await findButton(wrapper, '导入素材包').trigger('click')
    await flushPromises()
    await wrapper.find('#pack-path input').setValue('F:\\packs\\新包.zip')
    await findButton(wrapper, '预览').trigger('click')
    await flushPromises()
    expect(vi.mocked(packAction)).toHaveBeenCalledWith({ action: 'preview', path: 'F:\\packs\\新包.zip' })
    expect(wrapper.text()).toContain('包名：新包')
    expect(wrapper.text()).toContain('作品：千恋万花')
    await findButton(wrapper, '复制导入').trigger('click')
    await flushPromises()
    expect(vi.mocked(packAction)).toHaveBeenCalledWith({
      action: 'copy', path: 'F:\\packs\\新包.zip', confirmUpdate: false,
    })
    expect(wrapper.text()).toContain('已导入，重启程序后生效')
    const packRow = wrapper.findAll('.pack-row').find((row) => row.text().includes('包A'))
    await packRow.findAll('button').find((b) => b.text().includes('删除')).trigger('click')
    await flushPromises()
    expect(vi.mocked(packAction)).not.toHaveBeenCalledWith({ action: 'delete', name: '包A' })
    await packRow.findAll('button').find((b) => b.text().includes('确认删除')).trigger('click')
    await flushPromises()
    expect(vi.mocked(packAction)).toHaveBeenCalledWith({ action: 'delete', name: '包A' })
  })

  it('链接包点移除链接调remove-link', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '素材包')
    const packRow = wrapper.findAll('.pack-row').find((row) => row.text().includes('包B'))
    await packRow.findAll('button').find((b) => b.text().includes('移除链接')).trigger('click')
    await flushPromises()
    expect(vi.mocked(packAction)).toHaveBeenCalledWith({ action: 'remove-link', name: '包B' })
  })

  it('重新扫描要点两次才调rescan（会重启程序）', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '素材包')
    await findButton(wrapper, '重新扫描').trigger('click')
    await flushPromises()
    expect(vi.mocked(rescanLibrary)).not.toHaveBeenCalled()
    expect(findButton(wrapper, '确认重启并重新扫描').exists()).toBe(true)
    await findButton(wrapper, '确认重启并重新扫描').trigger('click')
    await flushPromises()
    expect(vi.mocked(rescanLibrary)).toHaveBeenCalledTimes(1)
  })

  it('维护页先扫描显示数量体积，清理要点两次并重新扫描', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    await switchManageView(wrapper, '维护')
    vi.mocked(scanLibraryOrphans).mockResolvedValueOnce({
      images: 1, thumbs: 1, total: 2, bytes: 2048, preview: ['orphan.png', 'orphan.webp'],
    })
    await findButton(wrapper, '扫描未入库文件').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('找到2个文件')
    expect(wrapper.text()).toContain('2KB')
    await findButton(wrapper, '清理这些文件').trigger('click')
    await flushPromises()
    expect(vi.mocked(cleanLibraryOrphans)).not.toHaveBeenCalled()
    vi.mocked(scanLibraryOrphans).mockResolvedValueOnce({
      images: 0, thumbs: 0, total: 0, bytes: 0, preview: [],
    })
    vi.mocked(cleanLibraryOrphans).mockResolvedValueOnce({ removed: 2, bytes: 2048, total: 2 })
    await findButton(wrapper, '确认永久清理').trigger('click')
    await flushPromises()
    expect(vi.mocked(cleanLibraryOrphans)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(scanLibraryOrphans)).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('没有可清理的文件')
  })

  it('返回浏览后管理视图收起，浏览tab恢复', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await enterManage(wrapper)
    expect(wrapper.findAll('.n-tabs-tab').some((b) => b.text().includes('回收站'))).toBe(true)
    await findButton(wrapper, '返回浏览').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.n-tabs-tab').some((b) => b.text().includes('回收站'))).toBe(false)
    expect(wrapper.findAll('.n-tabs-tab').some((b) => b.text().includes('BGM'))).toBe(true)
  })
})

// R39 深链：立绘合成空态的「去素材库导入素材包」跳到 /assets?manage=packs，
// 落地后要直接是「管理 → 素材包」，而且包列表得自己读出来（loadPacks 平时由
// toggleManageMode / switchManageView 触发，深链路径上这两步都不会走）。
describe('AssetsPage深链（R39）：?manage=packs直接落在管理 → 素材包', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockLibraryList()
    vi.mocked(listPacks).mockResolvedValue({ packs: PACKS })
    routeState.query = { manage: 'packs' }
  })

  afterEach(() => {
    // 复原成空 query，别把深链泄漏给同文件其它用例。
    routeState.query = {}
  })

  it('一进页面就是管理模式 + 素材包子视图，并且自己把包列表读出来', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()

    // 管理模式的入口按钮已经变成「返回浏览」——说明 manageMode 初始就是 true
    expect(findButton(wrapper, '返回浏览'), '深链没有直接进管理模式').toBeTruthy()
    expect(findButton(wrapper, '管理')).toBeFalsy()

    // 顶栏是管理子视图（全部 / 收藏 / 回收站 / 素材包 / 维护），不是浏览 tab（立绘 / 背景 / BGM / 音效）
    const tabs = wrapper.findAll('.n-tabs-tab').map((t) => t.text())
    expect(tabs).toHaveLength(5)
    expect(tabs.some((t) => t.includes('素材包'))).toBe(true)
    expect(tabs.some((t) => t.includes('BGM'))).toBe(false)

    // 当前选中的就是「素材包」（tab 上挂包数角标，所以用前缀判断）
    const active = wrapper.find('.n-tabs-tab--active')
    expect(active.exists(), '没有选中的管理子视图').toBe(true)
    expect(active.text().startsWith('素材包'), `选中的是“${active.text()}”`).toBe(true)

    // 素材包视图的骨架在位：导入按钮 + 包列表（读出来才有 .pack-row）
    expect(findButton(wrapper, '导入素材包')).toBeTruthy()
    expect(wrapper.text()).toContain('包A')
    expect(wrapper.findAll('.pack-row')).toHaveLength(PACKS.length)

    // 深链补读只该跑一次，不能重复请求
    expect(vi.mocked(listPacks)).toHaveBeenCalledTimes(1)
    // 深链进的是素材包，别顺手把旧版立绘库也读一遍
    expect(vi.mocked(listLibraryItems)).not.toHaveBeenCalled()
  })

  it('深链只是初始值：点“返回浏览”照常回浏览，不把用户锁在管理里', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await flushPromises()
    await findButton(wrapper, '返回浏览').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.n-tabs-tab').some((t) => t.text().includes('BGM'))).toBe(true)
    expect(findButton(wrapper, '管理')).toBeTruthy()
  })
})
