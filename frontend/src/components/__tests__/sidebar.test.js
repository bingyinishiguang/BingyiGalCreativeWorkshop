// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createRouter, createMemoryHistory }from 'vue-router'
import Sidebar from '../Sidebar.vue'
import { NMenu }from 'naive-ui'

const Stub = { template: '<div />' }

function makeRouter() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/export', component: Stub },
      { path: '/sprite-compose', component: Stub },
      { path: '/assets', component: Stub },
      { path: '/more', component: Stub },
      { path: '/settings', component: Stub },
    ],
  })
  return router
}

describe('Sidebar：导出草稿优先的核心导航', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    localStorage.clear()
  })

  async function mountSidebar(path = '/sprite-compose') {
    const router = makeRouter()
    await router.push(path)
    await router.isReady()
    const wrapper = mount(Sidebar, { global: { plugins: [router] } })
    await flushPromises()
    return { wrapper, router }
  }

  it('导出草稿排第一，其余导航和设置保持不变', async () => {
    const { wrapper } = await mountSidebar()
    const links = wrapper.findAll('.n-menu-item')
    expect(links.map((l) => l.text())).toEqual(['导出草稿', '立绘合成', '素材库', '更多功能', '设置'])
    expect(links[0].find('a').attributes('href')).toBe('/export')
    expect(links[1].find('a').attributes('href')).toBe('/sprite-compose')
    expect(links[2].find('a').attributes('href')).toBe('/assets')
    expect(links[3].find('a').attributes('href')).toBe('/more')
    expect(links[4].find('a').attributes('href')).toBe('/settings')
  })

  it('当前路由那一项高亮（渐变淡底 + 右端发光圆点，无左侧竖线）', async () => {
    const { wrapper } = await mountSidebar('/assets')
    const active = wrapper.find('.n-menu-item-content--selected')
    expect(active.text()).toBe('素材库')
  })

  it('品牌按钮回首页', async () => {
    const { wrapper, router } = await mountSidebar('/assets')
    await wrapper.find('.brand').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/export')
  })

  it('收起按钮切collapsed，状态写进localStorage', async () => {
    const { wrapper } = await mountSidebar()
    expect(wrapper.find('aside').classes()).not.toContain('collapsed')
    // 第一次：展开态用右上角那颗 .collapse-btn 收起
    await wrapper.find('.collapse-btn').trigger('click')
    expect(wrapper.find('aside').classes()).toContain('collapsed')
    expect(localStorage.getItem('bgcw.sidebar.collapsed')).toBe('1')
    expect(wrapper.find('aside').element.style.width).toBe('48px')
    // 第二次：收起态没有独立按钮了，展开入口是左上角品牌那一格（R38）
    await wrapper.find('.brand').trigger('click')
    expect(wrapper.find('aside').classes()).not.toContain('collapsed')
    expect(localStorage.getItem('bgcw.sidebar.collapsed')).toBe('0')
  })

  it('Ctrl+B切换收起/展开', async () => {
    const { wrapper } = await mountSidebar()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'b', ctrlKey: true }))
    await flushPromises()
    expect(wrapper.find('aside').classes()).toContain('collapsed')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'B', ctrlKey: true }))
    await flushPromises()
    expect(wrapper.find('aside').classes()).not.toContain('collapsed')
  })

  it('收起态菜单收成图标栏（hover提示由NMenu自带），展开态不收', async () => {
    const { wrapper } = await mountSidebar()
    expect(wrapper.findAllComponents(NMenu)[0].props('collapsed')).toBe(false)
    await wrapper.find('.collapse-btn').trigger('click')
    expect(wrapper.findAllComponents(NMenu)[0].props('collapsed')).toBe(true)
  })

  it('R49：展开态宽度固定196px，收起态48px', async () => {
    const { wrapper } = await mountSidebar()
    expect(wrapper.find('aside').element.style.width).toBe('196px')
    await wrapper.find('.collapse-btn').trigger('click')
    expect(wrapper.find('aside').element.style.width).toBe('48px')
  })

  it('R49：localStorage 里存过的旧宽度不再生效，栏宽还是196', async () => {
    localStorage.setItem('bgcw.sidebar.width', '280')
    const { wrapper } = await mountSidebar()
    expect(wrapper.find('aside').element.style.width).toBe('196px')
  })

  it('R49：右沿没有拖拽条，横向不给拖', async () => {
    const { wrapper } = await mountSidebar()
    expect(wrapper.find('.drag-handle').exists()).toBe(false)
    expect(wrapper.find('[role="separator"]').exists()).toBe(false)
  })

  it('R38：收起态没有独立按钮，展开入口是左上角品牌那一格（悬浮浮出“展开”方钮）', async () => {
    // 从 /assets 起挂，而不是首页：这样"收起态点品牌不跳转"才有意义 ——
    // 若挂在 /sprite-compose（goHome 的目标），就算误触发 router.push 也看不出区别。
    const { wrapper, router } = await mountSidebar('/assets')

    // 1) 展开态：全场只有标题行右端那一颗 .collapse-btn，底部没有
    expect(wrapper.find('.side-head .collapse-btn').exists()).toBe(true)
    expect(wrapper.find('.side-foot .collapse-btn').exists()).toBe(false)
    expect(wrapper.findAll('.collapse-btn').length).toBe(1)
    expect(wrapper.find('.brand-toggle').exists()).toBe(false)
    expect(wrapper.find('.brand').attributes('aria-label')).toBe('冰翼Gal创作工坊')

    // 2) 收起态：.collapse-btn 一颗都不剩；品牌那一格里多了 .brand-toggle
    await wrapper.find('.collapse-btn').trigger('click')
    expect(wrapper.find('aside').classes()).toContain('collapsed')
    expect(wrapper.findAll('.collapse-btn').length).toBe(0)
    expect(wrapper.find('.side-foot .collapse-btn').exists()).toBe(false)
    expect(wrapper.find('.brand .brand-toggle').exists()).toBe(true)
    expect(wrapper.find('.brand').attributes('aria-label')).toBe('展开侧边栏')
    // 悬浮提示文案跟着身份走：这一格点下去是「展开」，别再写工坊名字
    expect(wrapper.find('.brand').attributes('title')).toBe('展开侧边栏Ctrl+B')
    // 底部只剩「分隔线 + 设置」两件套
    expect(wrapper.find('.side-foot').element.children.length).toBe(2)

    // 3) 点品牌那一格 = 展开；展开后收起按钮回来、aria-label 换回品牌名
    await wrapper.find('.brand').trigger('click')
    expect(wrapper.find('aside').classes()).not.toContain('collapsed')
    // 收起态这一格只展开，不许顺带执行 goHome（两条路径同时跑就会莫名其妙跳回首页）
    expect(router.currentRoute.value.path).toBe('/assets')
    expect(wrapper.find('.side-head .collapse-btn').exists()).toBe(true)
    expect(wrapper.findAll('.collapse-btn').length).toBe(1)
    expect(wrapper.find('.brand-toggle').exists()).toBe(false)
    expect(wrapper.find('.brand').attributes('aria-label')).toBe('冰翼Gal创作工坊')
  })
})
