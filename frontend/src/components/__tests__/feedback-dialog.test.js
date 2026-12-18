// @vitest-environment jsdom
// 意见反馈（12-05）：类型、字数门槛、带上设备信息、成功页路径、失败不白写。
import { describe, it, expect, afterEach, beforeEach, vi }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createRouter, createMemoryHistory }from 'vue-router'
import { createPinia, setActivePinia }from 'pinia'

vi.mock('../../api/feedback.js', () => ({
  sendFeedback: vi.fn(),
  openFeedbackFolder: vi.fn(),
  getFeedbackSummary: vi.fn(async () => ({ count: 0, pending: 0, recent: [] })),
  retryFeedback: vi.fn(async () => ({ sent: 0, pending: 0 })),
}))
vi.mock('../../api/brand.js', () => ({
  getBrand: vi.fn(async () => ({ version: '1.2.3' })),
}))

import FeedbackDialog from '../FeedbackDialog.vue'
import { getFeedbackSummary, retryFeedback, sendFeedback }from '../../api/feedback.js'

const Stub = { template: '<div />' }

async function mountDialog(show = true) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/export', component: Stub }, { path: '/', component: Stub }],
  })
  await router.push('/export')
  await router.isReady()
  const wrapper = mount(FeedbackDialog, {
    props: { show },
    attachTo: document.body,
    global: { plugins: [router, createPinia()] },
  })
  await flushPromises()
  return wrapper
}

function body() {
  return document.body
}

function submitButton() {
  return [...body().querySelectorAll('button')].find((b) => b.textContent.trim() === '提交')
}

function typeText(value) {
  const area = body().querySelector('.fb-text textarea')
  area.value = value
  area.dispatchEvent(new Event('input'))
}

beforeEach(() => {
  setActivePinia(createPinia())
  localStorage.clear()
  sendFeedback.mockReset()
  getFeedbackSummary.mockResolvedValue({ count: 0, pending: 0, recent: [] })
  retryFeedback.mockResolvedValue({ sent: 0, pending: 0 })
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('FeedbackDialog：意见反馈', () => {
  it('内容和类型都在，字数不够不让发', async () => {
    const wrapper = await mountDialog()
    expect(body().textContent).toContain('意见反馈')
    expect(body().textContent).toContain('出了问题')
    expect(body().textContent).toContain('提个建议')
    expect(body().textContent).toContain('带上版本和系统信息')
    expect(submitButton().disabled).toBe(true)

    typeText('三个字')
    await flushPromises()
    expect(submitButton().disabled).toBe(true)

    typeText('导出草稿第三段图重复')
    await flushPromises()
    expect(submitButton().disabled).toBe(false)
    wrapper.unmount()
  })

  it('提交带上类型、正文和设备信息', async () => {
    sendFeedback.mockResolvedValue({
      id: '反馈-1',
      path: 'D:\\数据\\反馈\\反馈-1.txt',
      text: '正文',
      uploaded: false,
      uploadConfigured: false,
    })
    const wrapper = await mountDialog()
    typeText('导出草稿第三段图重复了')
    await flushPromises()
    submitButton().click()
    await flushPromises()
    expect(sendFeedback).toHaveBeenCalledTimes(1)
    const payload = sendFeedback.mock.calls[0][0]
    expect(payload.kind).toBe('bug')
    expect(payload.text).toBe('导出草稿第三段图重复了')
    expect(payload.env.version).toBe('1.2.3')
    expect(payload.env.page).toBe('/export')
    wrapper.unmount()
  })

  it('成功后给出存档路径，能再写一条', async () => {
    sendFeedback.mockResolvedValue({
      id: '反馈-1',
      path: 'D:\\数据\\反馈\\反馈-1.txt',
      text: '正文',
      uploaded: false,
      uploadConfigured: false,
    })
    const wrapper = await mountDialog()
    typeText('导出草稿第三段图重复了')
    await flushPromises()
    submitButton().click()
    await flushPromises()
    expect(body().textContent).toContain('D:\\数据\\反馈\\反馈-1.txt')
    expect(body().textContent).toContain('复制内容')
    expect(body().textContent).toContain('打开文件夹')

    const again = [...body().querySelectorAll('button')].find((b) => b.textContent.trim() === '再写一条')
    again.click()
    await flushPromises()
    expect(body().querySelector('.fb-text textarea').value).toBe('')
    wrapper.unmount()
  })

  it('后端报错时留在表单上并显示原因', async () => {
    sendFeedback.mockRejectedValue(new Error('刚提交过，等几秒再发'))
    const wrapper = await mountDialog()
    typeText('导出草稿第三段图重复了')
    await flushPromises()
    submitButton().click()
    await flushPromises()
    expect(body().textContent).toContain('刚提交过，等几秒再发')
    expect(body().querySelector('.fb-text textarea')).toBeTruthy()
    wrapper.unmount()
  })

  it('关掉再打开回到空表单', async () => {
    sendFeedback.mockResolvedValue({
      id: '反馈-3', path: 'D:\\反馈\\反馈-3.txt', text: '', uploaded: false, uploadConfigured: false,
    })
    const wrapper = await mountDialog()
    typeText('关掉再打开应该是空的')
    await flushPromises()
    submitButton().click()
    await flushPromises()
    expect(body().textContent).toContain('D:\\反馈\\反馈-3.txt')

    await wrapper.setProps({ show: false })
    await flushPromises()
    await wrapper.setProps({ show: true })
    await flushPromises()
    expect(body().querySelector('.fb-text textarea').value).toBe('')
    expect(body().textContent).not.toContain('D:\\反馈\\反馈-3.txt')
    wrapper.unmount()
  })

  it('关掉设备信息就不带 env', async () => {
    sendFeedback.mockResolvedValue({
      id: '反馈-2', path: 'D:\\反馈\\反馈-2.txt', text: '', uploaded: false, uploadConfigured: false,
    })
    const wrapper = await mountDialog()
    typeText('希望导出能选竖版')
    const box = body().querySelector('.fb-env [role="checkbox"], .fb-env .n-checkbox')
    box.click()
    await flushPromises()
    submitButton().click()
    await flushPromises()
    expect(sendFeedback.mock.calls[0][0].env).toEqual({})
    wrapper.unmount()
  })

  it('能查看最近记录并补发未上传的反馈', async () => {
    getFeedbackSummary.mockResolvedValue({
      count: 2,
      pending: 1,
      recent: [
        { id: 'f1', kind: 'bug', text: '立绘导出偶发透明底变黑', createdAt: '2026-12-18T10:20:00' },
      ],
    })
    retryFeedback.mockResolvedValue({ sent: 1, pending: 0 })
    const wrapper = await mountDialog()
    const toggle = [...body().querySelectorAll('button')].find((b) => b.textContent.includes('最近记录（2）'))
    expect(toggle).toBeTruthy()
    toggle.click()
    await flushPromises()
    expect(body().textContent).toContain('立绘导出偶发透明底变黑')
    expect(body().textContent).toContain('有1条还没发到服务器')
    const retryBtn = [...body().querySelectorAll('button')].find((b) => b.textContent.trim() === '立即补发')
    retryBtn.click()
    await flushPromises()
    expect(retryFeedback).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('提交时记住联系方式，下次打开自动填回', async () => {
    sendFeedback.mockResolvedValue({
      id: '反馈-4', path: 'D:\\反馈\\反馈-4.txt', text: '', uploaded: true, uploadConfigured: true,
    })
    const wrapper = await mountDialog()
    const contactInput = body().querySelector('.fb-contact input')
    contactInput.value = '123456@qq.com'
    contactInput.dispatchEvent(new Event('input'))
    typeText('记住联系方式测试')
    await flushPromises()
    submitButton().click()
    await flushPromises()

    await wrapper.setProps({ show: false })
    await flushPromises()
    await wrapper.setProps({ show: true })
    await flushPromises()
    expect(body().querySelector('.fb-contact input').value).toBe('123456@qq.com')
    expect(body().querySelector('.fb-text textarea').value).toBe('')
    wrapper.unmount()
  })
})
