// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createPinia, setActivePinia }from 'pinia'
import DouyinEmojiPage from '../DouyinEmojiPage.vue'
import { useUiStore }from '../../stores/ui.js'
import {
  downloadDouyinEmojis,
  cancelDouyinLoginWindow,
  getDouyinLoginWindowStatus,
  getDouyinStatus,
  importDouyinEmojisToStory,
  listDouyinEmojis,
  loginDouyin,
  openDouyinLogin,
  startDouyinLoginWindow,
}from '../../api/douyin.js'

const mockPush = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mockPush }),
}))

vi.mock('../../api/douyin.js', () => ({
  getDouyinStatus: vi.fn(),
  startDouyinLoginWindow: vi.fn(async () => ({ job: 'job-1', state: 'waiting' })),
  getDouyinLoginWindowStatus: vi.fn(),
  cancelDouyinLoginWindow: vi.fn(async () => ({ state: 'closed', message: '已关掉登录窗口' })),
  openDouyinLogin: vi.fn(async () => ({ ok: true })),
  loginDouyin: vi.fn(),
  logoutDouyin: vi.fn(async () => ({ loggedIn: false })),
  listDouyinEmojis: vi.fn(),
  downloadDouyinEmojis: vi.fn(),
  importDouyinEmojisToStory: vi.fn(async () => ({ imported: 2, total: 2 })),
  openDouyinFolder: vi.fn(async () => ({ ok: true })),
}))

const STATUS = {
  capability: { ok: true, message: '' },
  hasSession: false,
  loggedIn: false,
  nickname: '',
  defaultFolder: 'D:/Downloads/冰翼抖音表情',
}

const ITEMS = [
  { id: 'id-1', url: 'https://a/1.webp', proxyUrl: '/api/douyin-emoji/image?url=1' },
  { id: 'id-2', url: 'https://a/2.webp', proxyUrl: '/api/douyin-emoji/image?url=2' },
]

function mountPage() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(DouyinEmojiPage, { global: { plugins: [pinia] } })
}

// Cookie兜底在折叠里，收起时内容不在DOM里，先点开再操作。
async function openCookieFallback(wrapper) {
  await wrapper.find('.n-collapse-item__header-main').trigger('click')
  await flushPromises()
}

describe('DouyinEmojiPage：登录、列表和下载', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getDouyinStatus.mockResolvedValue({ ...STATUS })
    loginDouyin.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    getDouyinLoginWindowStatus.mockResolvedValue({ state: 'ok', loggedIn: true, nickname: '冰翼', message: '' })
    listDouyinEmojis.mockResolvedValue({ items: ITEMS, count: 2, limited: false, note: '' })
    downloadDouyinEmojis.mockResolvedValue({
      ok: true, folder: 'D:/Downloads/冰翼抖音表情', count: 2, failed: [], files: [],
    })
  })

  it('没登录时先给一键登录窗口，Cookie收进高级兜底', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('打开抖音登录窗口')
    expect(wrapper.text()).toContain('检测到登录后自动读取表情')
    expect(wrapper.text()).toContain('只存本机')
    expect(wrapper.find('.login-advanced').exists()).toBe(true)
    await openCookieFallback(wrapper)
    expect(wrapper.find('#douyin-cookie').exists()).toBe(true)
    expect(wrapper.text()).toContain('还没登录')
    expect(wrapper.text()).toContain('冰翼抖音表情')
  })

  it('一键登录：弹窗任务完成后自动登录并拉列表，不用Cookie', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text().includes('打开抖音登录窗口')).trigger('click')
    await flushPromises()
    expect(startDouyinLoginWindow).toHaveBeenCalled()
    expect(getDouyinLoginWindowStatus).toHaveBeenCalledWith('job-1')
    expect(loginDouyin).not.toHaveBeenCalled()
    expect(listDouyinEmojis).toHaveBeenCalled()
    expect(wrapper.findAll('.emoji-card')).toHaveLength(2)
    expect(wrapper.text()).toContain('已登录：冰翼')
  })

  it('窗口一直等待时给重新打开，先掐旧任务再开新的', async () => {
    getDouyinLoginWindowStatus.mockResolvedValue({ state: 'waiting', waited: 42, message: '' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text().includes('打开抖音登录窗口')).trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('已等42秒')
    const reopen = wrapper.findAll('button').find((b) => b.text().includes('重新打开'))
    expect(reopen).toBeTruthy()
    await reopen.trigger('click')
    await flushPromises()
    expect(cancelDouyinLoginWindow).toHaveBeenCalledWith('job-1')
    expect(startDouyinLoginWindow).toHaveBeenCalledTimes(2)
  })

  it('核对登录时显示正在核对，不当成失败', async () => {
    getDouyinLoginWindowStatus.mockResolvedValue({ state: 'verifying', message: '正在核对登录' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text().includes('打开抖音登录窗口')).trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('正在核对')
    expect(wrapper.text()).not.toContain('登录窗口没登录成功')
  })

  it('打开抖音网页只调兜底接口，不发登录请求', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await openCookieFallback(wrapper)
    const button = wrapper.findAll('button').find((b) => b.text().includes('在浏览器打开抖音'))
    await button.trigger('click')
    await flushPromises()
    expect(openDouyinLogin).toHaveBeenCalled()
    expect(loginDouyin).not.toHaveBeenCalled()
    expect(useUiStore().toast).toContain('已在浏览器打开抖音')
  })

  it('登录成功后自动拉列表，默认全选', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await openCookieFallback(wrapper)
    await wrapper.find('#douyin-cookie textarea').setValue('sessionid=abc')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(loginDouyin).toHaveBeenCalledWith('sessionid=abc')
    expect(listDouyinEmojis).toHaveBeenCalled()
    expect(wrapper.findAll('.emoji-card')).toHaveLength(2)
    expect(wrapper.text()).toContain('已选2张')
  })

  it('点卡片取消勾选后下载只带剩下的id', async () => {
    getDouyinStatus.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.findAll('.emoji-card')).toHaveLength(2)
    await wrapper.findAll('.emoji-card')[0].trigger('click')
    expect(wrapper.text()).toContain('已选1张')
    await wrapper.findAll('button').find((b) => b.text().includes('下载1张')).trigger('click')
    await flushPromises()
    expect(downloadDouyinEmojis).toHaveBeenCalledWith(['id-2'], 'D:/Downloads/冰翼抖音表情', true)
    expect(wrapper.text()).toContain('已下载2张到本地')
  })

  it('可以把已下载的表情补加入讲故事素材库', async () => {
    getDouyinStatus.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button')
      .find((b) => b.text().includes('把已下载的加入表情包讲故事'))
      .trigger('click')
    await flushPromises()
    expect(importDouyinEmojisToStory).toHaveBeenCalledWith('D:/Downloads/冰翼抖音表情')
    expect(wrapper.text()).toContain('已加入2张')
  })

  it('下载有失败时把失败数说清楚', async () => {
    getDouyinStatus.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    downloadDouyinEmojis.mockResolvedValue({
      ok: true, folder: 'D:/Downloads/冰翼抖音表情', count: 1,
      failed: [{ id: 'id-2', message: 'timeout' }], files: [],
    })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text().includes('下载2张')).trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('下好1张，1张失败')
    expect(wrapper.text()).toContain('打开文件夹')
  })

  it('列表接口报错时显示后端原话，不清空前一次结果', async () => {
    getDouyinStatus.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    listDouyinEmojis.mockRejectedValueOnce(new Error('登录已失效，请重新复制Cookie'))
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('登录已失效，请重新复制Cookie')
    expect(wrapper.findAll('.emoji-card')).toHaveLength(0)
  })

  it('退出登录回到登录表单', async () => {
    getDouyinStatus.mockResolvedValue({ ...STATUS, loggedIn: true, nickname: '冰翼' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '退出登录').trigger('click')
    await flushPromises()
    await openCookieFallback(wrapper)
    expect(wrapper.find('#douyin-cookie').exists()).toBe(true)
    expect(wrapper.text()).toContain('还没登录')
  })
})
