// @vitest-environment jsdom
import { describe, expect, it, vi }from 'vitest'
import { mount }from '@vue/test-utils'
import Sidebar from '../../components/Sidebar.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ path: '/export' }),
  RouterLink: { props: ['to'], template: '<a class="nav-item" :data-to="to"><slot /></a>' },
}))

describe('Sidebar：导出草稿是核心导航第一项', () => {
  it('导出草稿排在立绘合成、素材库和更多功能之前', () => {
    const wrapper = mount(Sidebar, {
      global: {
        stubs: {
          AppIcon: true,
        },
      },
    })
    const targets = wrapper.findAll('.nav .nav-item').map((item) => item.attributes('data-to'))
    expect(targets).toEqual(['/export', '/sprite-compose', '/assets', '/more'])
    expect(wrapper.find('.nav .nav-item').text()).toContain('导出草稿')
  })
})
