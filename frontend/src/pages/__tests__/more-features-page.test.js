// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createPinia, setActivePinia }from 'pinia'
import MoreFeaturesPage from '../MoreFeaturesPage.vue'
import { useUiStore }from '../../stores/ui.js'
import { openPicker, getPickerStatus }from '../../api/sprite.js'
import { getComponentStatus, getVoices }from '../../api/voice.js'
import { getDouyinStatus }from '../../api/douyin.js'

const mockPush = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: mockPush }),
}))

// 只 mock 取用精灵那两条接口；其余 api/sprite.js 不动（本页没用到）。
vi.mock('../../api/sprite.js', () => ({
  openPicker: vi.fn(async () => ({ ok: true })),
  getPickerStatus: vi.fn(async () => ({ ok: true, available: true, detail: '可用' })),
}))
// 卡片上的实时状态：三条接口都 mock，默认全“没查到”，各用例再单独给返回值。
vi.mock('../../api/voice.js', () => ({
  getComponentStatus: vi.fn(async () => { throw new Error('未连接') }),
  getVoices: vi.fn(async () => { throw new Error('未连接') }),
}))
vi.mock('../../api/douyin.js', () => ({
  getDouyinStatus: vi.fn(async () => { throw new Error('未连接') }),
}))

function mountPage() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return { wrapper: mount(MoreFeaturesPage, { global: { plugins: [pinia] } }), pinia }
}

function toolCard(wrapper, title) {
  const card = wrapper.findAll('.tool-card').find((c) => c.text().includes(title))
  expect(card, `找不到“${title}”卡`).toBeTruthy()
  return card
}

describe('MoreFeaturesPage：更多功能，四个小工具', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    openPicker.mockResolvedValue({ ok: true })
  })

  it('恰好4张卡：语音合成 / 字幕识别 / 表情下载 / 取用精灵', async () => {
    const { wrapper } = mountPage()
    await flushPromises()
    expect(wrapper.findAll('.tool-card').length).toBe(4)
    expect(toolCard(wrapper, '语音合成')).toBeTruthy()
    expect(toolCard(wrapper, '字幕识别')).toBeTruthy()
    expect(toolCard(wrapper, '表情下载')).toBeTruthy()
    expect(toolCard(wrapper, '取用精灵')).toBeTruthy()
  })

  it('语音合成 / 字幕识别 / 表情下载各自进对应页面，卡片内不再有打开按钮', async () => {
    const { wrapper } = mountPage()
    await flushPromises()
    const voice = toolCard(wrapper, '语音合成')
    const subtitle = toolCard(wrapper, '字幕识别')
    const emoji = toolCard(wrapper, '表情下载')
    expect(voice.find('button').exists()).toBe(false)
    expect(subtitle.find('button').exists()).toBe(false)
    expect(emoji.find('button').exists()).toBe(false)
    await voice.trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/voice-synth')
    await subtitle.trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/subtitle-recognize')
    await emoji.trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/douyin-emoji')
    expect(openPicker).not.toHaveBeenCalled()
  })

  it('取用精灵卡：点整张卡调POST /api/picker/open，成功toast报一声', async () => {
    const { wrapper } = mountPage()
    await flushPromises()
    const card = toolCard(wrapper, '取用精灵')
    expect(card.find('button').exists()).toBe(false)
    await card.trigger('click')
    await flushPromises()
    expect(openPicker).toHaveBeenCalled()
    expect(useUiStore().toast).toBe('冰翼取用精灵已打开')
    expect(wrapper.text()).not.toContain('打开失败')
  })

  it('取用精灵打开失败：行内报错带后端原话，不toast', async () => {
    openPicker.mockRejectedValueOnce(new Error('冰翼取用精灵目前仅支持Windows'))
    const { wrapper } = mountPage()
    await flushPromises()
    await toolCard(wrapper, '取用精灵').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('打开失败：冰翼取用精灵目前仅支持Windows')
    expect(useUiStore().toast).toBe('')
  })

  it('返回按钮回创作工坊首页（/export）', async () => {
    const { wrapper } = mountPage()
    await flushPromises()
    const back = wrapper.findAll('button').find((b) => b.text().includes('返回创作工坊'))
    expect(back).toBeTruthy()
    await back.trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/export')
  })
})

describe('MoreFeaturesPage：卡片上的实时状态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getPickerStatus.mockResolvedValue({ ok: true, available: true, detail: '可用' })
    getComponentStatus.mockRejectedValue(new Error('未连接'))
    getVoices.mockRejectedValue(new Error('未连接'))
    getDouyinStatus.mockRejectedValue(new Error('未连接'))
  })

  it('语音合成：已连接写音色数，只数 ready 的', async () => {
    getComponentStatus.mockResolvedValue({ connected: true })
    getVoices.mockResolvedValue({ items: [{ id: 'a', ready: true }, { id: 'b', ready: true }, { id: 'c', ready: false }] })
    const { wrapper } = mountPage()
    await flushPromises()
    const note = toolCard(wrapper, '语音合成').find('.tool-note')
    expect(note.text()).toBe('组件已连接 · 2个音色')
    expect(note.classes()).toContain('ok')
  })

  it('语音合成：没连接 / 没音色都用提醒色', async () => {
    getComponentStatus.mockResolvedValue({ connected: false })
    getVoices.mockResolvedValue({ items: [] })
    const { wrapper } = mountPage()
    await flushPromises()
    expect(toolCard(wrapper, '语音合成').find('.tool-note').classes()).toContain('warn')

    getVoices.mockResolvedValue({ items: [{ id: 'a', ready: true }] })
    getComponentStatus.mockResolvedValue({ connected: true })
    const second = mountPage().wrapper
    await flushPromises()
    expect(toolCard(second, '语音合成').find('.tool-note').text()).toBe('组件已连接 · 1个音色')
  })

  it('表情下载：登录了写昵称，没登录写还没登录', async () => {
    getDouyinStatus.mockResolvedValue({ capability: { ok: true }, loggedIn: true, nickname: '冰翼' })
    const { wrapper } = mountPage()
    await flushPromises()
    expect(toolCard(wrapper, '表情下载').find('.tool-note').text()).toBe('已登录：冰翼')

    getDouyinStatus.mockResolvedValue({ capability: { ok: true }, loggedIn: false })
    const second = mountPage().wrapper
    await flushPromises()
    const note = toolCard(second, '表情下载').find('.tool-note')
    expect(note.text()).toBe('还没登录')
    expect(note.classes()).toContain('warn')
  })

  it('表情下载：下载组件不可用时先说组件', async () => {
    getDouyinStatus.mockResolvedValue({ capability: { ok: false }, loggedIn: false })
    const { wrapper } = mountPage()
    await flushPromises()
    expect(toolCard(wrapper, '表情下载').find('.tool-note').text()).toBe('下载组件不可用')
  })

  it('取用精灵：不可用时卡片上只留原因的前半句', async () => {
    getPickerStatus.mockResolvedValue({ ok: true, available: false, detail: '没找到带PySide6的Python。在命令行运行py -3 -m pip install PySide6' })
    const { wrapper } = mountPage()
    await flushPromises()
    const note = toolCard(wrapper, '取用精灵').find('.tool-note')
    expect(note.text()).toBe('没找到带PySide6的Python')
    expect(note.classes()).toContain('warn')
  })

  it('状态查不到就退回静态说明，不报错也不留空', async () => {
    getPickerStatus.mockRejectedValue(new Error('服务器返回500'))
    getPickerStatus.mockResolvedValueOnce(undefined)
    const { wrapper } = mountPage()
    await flushPromises()
    expect(toolCard(wrapper, '语音合成').find('.tool-note').text()).toBe('本地生成')
    expect(toolCard(wrapper, '表情下载').find('.tool-note').text()).toBe('只存本机')
    expect(toolCard(wrapper, '字幕识别').find('.tool-note').text()).toBe('本地识别，不上传')
    expect(toolCard(wrapper, '取用精灵').find('.tool-note').text()).toBe('独立窗口')
    expect(wrapper.find('.error-text').exists()).toBe(false)
  })
})
