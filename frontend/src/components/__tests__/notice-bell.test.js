// @vitest-environment jsdom
// R36：通知铃铛 + ui store 的通知列表。
// 口径：showToast 顺手 push 一条通知（只在这一处挂钩），铃铛红点只看未读数。
import { describe, it, expect, vi, beforeEach, afterEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createRouter, createMemoryHistory }from 'vue-router'
import { createPinia, setActivePinia }from 'pinia'
import NoticeBell from '../NoticeBell.vue'
import { useUiStore }from '../../stores/ui.js'
import { NPopover }from 'naive-ui'

const Stub = { template: '<div />' }

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: Stub },
      { path: '/assets', component: Stub },
    ],
  })
}

// 弹层 teleport 到 body，内容从 body 里找（最后一个是当前用例的）
function popEl() {
  const els = document.body.querySelectorAll('.notice-pop')
  return els[els.length - 1]
}

function popShow(wrapper) {
  return wrapper.findComponent(NPopover).props('show')
}

async function mountBell() {
  const router = makeRouter()
  await router.push('/')
  await router.isReady()
  const wrapper = mount(NoticeBell, { global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

describe('ui store：通知列表', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('toast会顺手进通知列表，未读数跟着涨', () => {
    const ui = useUiStore()
    expect(ui.notices).toEqual([])
    expect(ui.unreadCount).toBe(0)
    ui.showToast('已导出到输出目录')
    expect(ui.notices.length).toBe(1)
    expect(ui.notices[0].text).toBe('已导出到输出目录')
    expect(ui.notices[0].read).toBe(false)
    expect(ui.unreadCount).toBe(1)
  })

  it('空文本不产生通知；新通知排在最前', () => {
    const ui = useUiStore()
    ui.showToast('')
    expect(ui.notices.length).toBe(0)
    ui.showToast('第一条')
    ui.showToast('第二条')
    expect(ui.notices.map((n) => n.text)).toEqual(['第二条', '第一条'])
  })

  it('标记已读 / 清空', () => {
    const ui = useUiStore()
    ui.showToast('甲')
    ui.showToast('乙')
    expect(ui.unreadCount).toBe(2)
    ui.markNoticesRead()
    expect(ui.unreadCount).toBe(0)
    ui.clearNotices()
    expect(ui.notices).toEqual([])
  })

  it('最多留20条，更早的挤掉', () => {
    const ui = useUiStore()
    for (let i = 0; i < 25; i += 1) ui.pushNotice(`第${i}条`)
    expect(ui.notices.length).toBe(20)
    expect(ui.notices[0].text).toBe('第24条')
  })
})

describe('NoticeBell：铃铛 + 弹层', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('没有通知时不显示红点，点开是空态', async () => {
    const { wrapper } = await mountBell()
    expect(wrapper.find('.n-badge-sup').exists()).toBe(false)
    await wrapper.find('.bell-btn').trigger('click')
    expect(popEl().querySelector('.pop-empty').textContent).toBe('暂无通知')
    expect(popEl().querySelector('.pop-clear')).toBeNull()
  })

  it('有未读时亮红点，点开后红点消失并标记已读', async () => {
    const ui = useUiStore()
    ui.pushNotice('渲染完成')
    const { wrapper } = await mountBell()
    expect(wrapper.find('.n-badge-sup').exists()).toBe(true)
    await wrapper.find('.bell-btn').trigger('click')
    expect(popEl().querySelectorAll('.pop-item').length).toBe(1)
    expect(popEl().querySelector('.pop-item').classList.contains('is-new')).toBe(true)
    expect(popEl().querySelector('.pop-time').textContent).toBe('刚刚')
    expect(ui.unreadCount).toBe(0)
    expect(wrapper.find('.n-badge-sup').exists()).toBe(false)
  })

  it('清空按钮把列表清掉', async () => {
    const ui = useUiStore()
    ui.pushNotice('甲')
    const { wrapper } = await mountBell()
    await wrapper.find('.bell-btn').trigger('click')
    popEl().querySelector('.pop-clear').click()
    await flushPromises()
    expect(ui.notices).toEqual([])
    expect(popEl().querySelector('.pop-empty')).toBeTruthy()
  })

  it('Esc关掉弹层；再点铃铛能开能关', async () => {
    const { wrapper } = await mountBell()
    await wrapper.find('.bell-btn').trigger('click')
    expect(popShow(wrapper)).toBe(true)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(popShow(wrapper)).toBe(false)
    await wrapper.find('.bell-btn').trigger('click')
    expect(popShow(wrapper)).toBe(true)
    wrapper.unmount()
  })

  it('换路由时自己关掉', async () => {
    const { wrapper, router } = await mountBell()
    await wrapper.find('.bell-btn').trigger('click')
    expect(popShow(wrapper)).toBe(true)
    await router.push('/assets')
    await flushPromises()
    expect(popShow(wrapper)).toBe(false)
  })

  // 三种关闭方式里"点外部"最容易在重构中丢掉（监听挂在 document 上，删了也不会报错）。
  it('点面板外面关掉，点面板里面不关', async () => {
    const { wrapper } = await mountBell()
    await wrapper.find('.bell-btn').trigger('click')
    expect(popShow(wrapper)).toBe(true)

    // 点面板内部（标题区）不该关
    popEl().querySelector('.pop-head').dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(popShow(wrapper)).toBe(true)

    // 点面板外部（body）应该关
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(popShow(wrapper)).toBe(false)
  })

  it('卸载时把document上的mousedown / keydown监听摘掉', async () => {
    const { wrapper } = await mountBell()
    const removeSpy = vi.spyOn(document, 'removeEventListener')
    wrapper.unmount()
    const removed = removeSpy.mock.calls.map(([type]) => type)
    expect(removed).toContain('mousedown')
    expect(removed).toContain('keydown')
    removeSpy.mockRestore()
  })
})
