// @vitest-environment jsdom
// R36：顶栏恢复成常驻 44px——面包屑 + 通知铃铛 +（桌面壳）窗口三键。
// 设置入口仍然只留侧边栏那一处，顶栏不许再出现齿轮/设置链接。
import { describe, it, expect, afterEach, vi }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createRouter, createMemoryHistory }from 'vue-router'
import { createPinia, setActivePinia }from 'pinia'
import { readFileSync }from 'node:fs'
import { join }from 'node:path'
import TitleBar from '../TitleBar.vue'
import { useUiStore }from '../../stores/ui.js'

// 已下线页面的字样：顶栏是面包屑，会出现当前页名（立绘合成 等），
// 所以这里只钉住"顶栏不长出导航/下线页入口"。
const RETIRED_LABELS = ['开始创作', '剧情生成器']
const Stub = { template: '<div />' }

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: Stub },
      { path: '/sprite-compose', component: Stub },
      { path: '/assets', component: Stub },
      { path: '/more', component: Stub },
      { path: '/voice-synth', component: Stub },
      { path: '/subtitle-recognize', component: Stub },
      { path: '/settings', component: Stub },
    ],
  })
}

// 桌面壳靠 URL 上的 ?shell=desktop 判定（utils/shell.js），所以用 history 改 search。
// 顶栏里的面包屑和铃铛分别依赖 router 与 pinia，必须一起装。
async function mountBar(search = '', path = '/sprite-compose') {
  window.history.replaceState({}, '', `/${search}`)
  const router = makeRouter()
  await router.push(path)
  await router.isReady()
  const wrapper = mount(TitleBar, { global: { plugins: [router, createPinia()] } })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  window.history.replaceState({}, '', '/')
})

describe('TitleBar（R36）：面包屑 + 铃铛，没有设置入口', () => {
  it('两种模式下顶栏都在，都有铃铛；没有设置入口、没有导航项', async () => {
    for (const search of ['', '?shell=desktop']) {
      const wrapper = await mountBar(search)
      expect(wrapper.find('header.titlebar').exists()).toBe(true)
      expect(wrapper.find('.bell-btn').exists()).toBe(true)
      expect(wrapper.find('.gear').exists()).toBe(false)
      expect(wrapper.find('a[href="/settings"]').exists()).toBe(false)
      expect(wrapper.find('a').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('设置')
      // 顶栏只有面包屑文字，没有导航链接（a）也没有导航项
      expect(wrapper.findAll('.nav-item').length).toBe(0)
      const text = wrapper.text()
      for (const label of RETIRED_LABELS) {
        expect(text).not.toContain(label)
      }
      // 页面唯一的 h1 由顶栏承载，避免正文再放一个同名的展示标题。
      expect(wrapper.find('h1.crumb-text').exists()).toBe(true)
      wrapper.unmount()
    }
  })

  it('面包屑跟着路由走，未知路由兜底成创作工坊', async () => {
    const compose = await mountBar('', '/sprite-compose')
    expect(compose.find('.crumb-text').text()).toBe('立绘合成')
    compose.unmount()

    const settings = await mountBar('', '/settings')
    expect(settings.find('.crumb-text').text()).toBe('设置')
    settings.unmount()

    const unknown = await mountBar('', '/')
    expect(unknown.find('.crumb-text').text()).toBe('创作工坊')
  })

  it('浏览器不渲染装饰三键，真实桌面壳仍显示三键', async () => {
    const browser = await mountBar('')
    expect(browser.find('.winbtns').exists()).toBe(false)
    expect(browser.findAll('.winbtn').length).toBe(0)
    expect(browser.find('.bell-btn').exists()).toBe(true)
    browser.unmount()

    const desktop = await mountBar('?shell=desktop')
    const buttons = desktop.findAll('.winbtns .winbtn')
    expect(buttons.length).toBe(3)
    expect(buttons.map((b) => b.attributes('aria-label'))).toEqual(['最小化', '最大化', '关闭'])
    expect(buttons[2].classes()).toContain('close')
    expect(buttons.every((b) => b.element.tagName === 'BUTTON')).toBe(true)
    desktop.unmount()
  })

  it('桌面壳里三键仍真的走pywebview桥：minimize / toggle_maximize / close', async () => {
    // 去掉 v-if 只是"显示"变了，功能不能被顺手写坏。这里把坞桥换成 spy，
    // 逐键点过去看有没有真调；同时验证最大化后图标同步成「还原」。
    const api = {
      minimize: vi.fn(),
      toggle_maximize: vi.fn(async () => ({ maximized: true })),
      close: vi.fn(),
      get_state: vi.fn()
        .mockResolvedValueOnce({ maximized: false })
        .mockResolvedValue({ maximized: true }),
      begin_move: vi.fn(),
      show_system_menu: vi.fn(),
    }
    window.pywebview = { api }
    try {
      const wrapper = await mountBar('?shell=desktop')
      expect(wrapper.findAll('.winbtns .winbtn')[1].attributes('aria-label')).toBe('最大化')

      await wrapper.findAll('.winbtn')[0].trigger('click')
      expect(api.minimize).toHaveBeenCalledTimes(1)

      await wrapper.findAll('.winbtn')[1].trigger('click')
      await flushPromises()
      expect(api.toggle_maximize).toHaveBeenCalledTimes(1)
      expect(wrapper.findAll('.winbtn')[1].attributes('aria-label')).toBe('还原')

      await wrapper.findAll('.winbtn')[2].trigger('click')
      expect(api.close).toHaveBeenCalledTimes(1)
      wrapper.unmount()
    }finally {
      delete window.pywebview
    }
  })

  it('源码级：三键只按isDesktop显隐，浏览器不再放装饰按钮', () => {
    const source = readFileSync(join(process.cwd(), 'src/components/TitleBar.vue'), 'utf-8')
    const winbtnsTag = source.match(/<div[^>]*class="winbtns"[^>]*>/)?.[0] || ''
    expect(winbtnsTag, 'TitleBar.vue里找不到 .winbtns容器').toBe('<div v-if="isDesktop" class="winbtns">')
  })
})

// 桌面壳桥接守卫：真三键不调错、不额外弹“仅桌面版”提示。
describe('TitleBar：桌面壳窗口桥', () => {
  // 和上面的 mountBar 同一套挂载方式，区别是要拿到 store 实例断言 toast。
  // 用 setActivePinia + 同一个 pinia 挂到组件上，保证断言的是组件真正写入的那个 store。
  async function mountBarWithStore(search = '', path = '/sprite-compose') {
    window.history.replaceState({}, '', `/${search}`)
    const router = makeRouter()
    await router.push(path)
    await router.isReady()
    const pinia = createPinia()
    setActivePinia(pinia)
    const wrapper = mount(TitleBar, { global: { plugins: [router, pinia] } })
    await flushPromises()
    return { wrapper, ui: useUiStore() }
  }

  it('桌面壳里点关闭会调桥且不弹提示', async () => {
    // 加了提示逻辑之后最容易顺手写坏的就是这条：桌面壳里照旧调桥、且不许弹提示
    // （否则真关窗口前还闪一句「仅桌面版可用」，明显是 bug）。
    const api = {
      minimize: vi.fn(),
      toggle_maximize: vi.fn(async () => ({ maximized: false })),
      close: vi.fn(),
      get_state: vi.fn(async () => ({ maximized: false })),
      begin_move: vi.fn(),
      show_system_menu: vi.fn(),
    }
    window.pywebview = { api }
    let wrapper = null
    let ui = null
    try {
      const mounted = await mountBarWithStore('?shell=desktop')
      wrapper = mounted.wrapper
      ui = mounted.ui
      await flushPromises()
      expect(ui.toast).toBe('')

      await wrapper.find('.winbtn.close').trigger('click')
      await flushPromises()
      expect(api.close).toHaveBeenCalledTimes(1)
      expect(ui.toast).toBe('')
    }finally {
      if (ui) ui.toast = ''
      if (wrapper) wrapper.unmount()
      delete window.pywebview
    }
  })
})
