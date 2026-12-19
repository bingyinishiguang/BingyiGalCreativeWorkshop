// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import UpdateGate from '../UpdateGate.vue'
import { startUpdateDownload, getUpdateDownloadStatus, installUpdate }from '../../api/update.js'

vi.mock('../../api/update.js', () => ({
  startUpdateDownload: vi.fn(),
  getUpdateDownloadStatus: vi.fn(),
  installUpdate: vi.fn(),
}))

const baseInfo = {
  available: true,
  localVersion: '1.0',
  remoteVersion: '1.1.0',
  notes: '修了字幕对齐与导出稳定性。',
  size: 12_345_678,
  mandatory: true,
}

function findButton(wrapper, label) {
  return wrapper.findAll('button').find((button) => button.text().trim() === label)
}

describe('UpdateGate：启动强制更新', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    startUpdateDownload.mockResolvedValue({
      state: 'downloading', downloaded: 0, total: 12_345_678, percent: 0,
    })
    getUpdateDownloadStatus.mockResolvedValue({
      state: 'ready', downloaded: 12_345_678, total: 12_345_678, percent: 100,
    })
    installUpdate.mockResolvedValue({ installed: true, fileName: 'BGCW-1.1.0-setup.exe' })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('强制更新没有“稍后”，进页面自动开始下载', async () => {
    vi.useFakeTimers()
    const wrapper = mount(UpdateGate, { props: { info: baseInfo } })
    await flushPromises()

    expect(startUpdateDownload).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('必须更新')
    expect(wrapper.text()).toContain('不更新不能用')
    expect(findButton(wrapper, '稍后')).toBeFalsy()
    expect(findButton(wrapper, '退出程序')).toBeFalsy()
    wrapper.unmount()
  })

  it('下载完成后校验并自动打开安装程序', async () => {
    vi.useFakeTimers()
    const wrapper = mount(UpdateGate, { props: { info: baseInfo } })
    await flushPromises()
    expect(wrapper.text()).toContain('正在下载安装包')

    await vi.advanceTimersByTimeAsync(600)
    await flushPromises()

    expect(getUpdateDownloadStatus).toHaveBeenCalled()
    expect(installUpdate).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('安装包已打开')
    wrapper.unmount()
  })

  it('下载失败只给重试和退出，不给跳过', async () => {
    startUpdateDownload.mockResolvedValueOnce({
      state: 'error', downloaded: 0, total: null, percent: 0, error: 'sha256校验失败，文件已删除',
    })
    const wrapper = mount(UpdateGate, { props: { info: baseInfo } })
    await flushPromises()

    expect(wrapper.text()).toContain('sha256校验失败')
    expect(findButton(wrapper, '重新下载')).toBeTruthy()
    expect(findButton(wrapper, '退出程序')).toBeTruthy()
    expect(findButton(wrapper, '稍后')).toBeFalsy()
    wrapper.unmount()
  })

  it('可选更新不强制自动下载，提供下载更新和暂不更新', async () => {
    const wrapper = mount(UpdateGate, { props: { info: { ...baseInfo, mandatory: false } } })
    await flushPromises()

    expect(startUpdateDownload).not.toHaveBeenCalled()
    expect(findButton(wrapper, '下载更新')).toBeTruthy()
    const skip = findButton(wrapper, '暂不更新')
    expect(skip).toBeTruthy()
    await skip.trigger('click')
    expect(wrapper.emitted('dismiss')).toHaveLength(1)
    wrapper.unmount()
  })
})
