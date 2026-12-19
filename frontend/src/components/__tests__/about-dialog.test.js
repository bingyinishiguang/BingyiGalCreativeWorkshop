// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const { getBrand, checkUpdate, openUpdateDownload } = vi.hoisted(() => ({
  getBrand: vi.fn(async () => ({
    appName: '冰翼Gal创作工坊',
    version: '1.0',
    versionLabel: '开发中',
    tagline: 'Galgame素材工作台',
    copyright: '© 2026 冰翼逆时光',
    license: 'Apache-2.0',
    sourceUrl: 'https://github.com/bingyinishiguang/BingyiGalCreativeWorkshop',
  })),
  checkUpdate: vi.fn(async () => ({
    available: false, localVersion: '1.0', remoteVersion: '1.0.0', url: null, notes: '', error: null,
  })),
  openUpdateDownload: vi.fn(async () => ({
    opened: true, url: 'https://xiaoyizhuji.top/bgcw/downloads/bgcw-1.1.zip',
  })),
}))

vi.mock('../../api/brand.js', () => ({ getBrand }))
vi.mock('../../api/update.js', () => ({ checkUpdate, openUpdateDownload }))

import AboutDialog from '../AboutDialog.vue'

function findButton(label) {
  return [...document.body.querySelectorAll('button')].find((b) => b.textContent.trim() === label)
}

describe('AboutDialog：独立关于弹窗', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    checkUpdate.mockResolvedValue({
      available: false, localVersion: '1.0', remoteVersion: '1.0.0', url: null, notes: '', error: null,
    })
    openUpdateDownload.mockResolvedValue({
      opened: true, url: 'https://xiaoyizhuji.top/bgcw/downloads/bgcw-1.1.zip',
    })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('显示应用名、版本与版权，不显示“开发中”', async () => {
    const wrapper = mount(AboutDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    expect(getBrand).toHaveBeenCalledTimes(1)
    const text = document.body.textContent
    expect(text).toContain('冰翼Gal创作工坊')
    expect(text).toContain('版本1.0')
    expect(text).toContain('Galgame素材工作台')
    expect(text).toContain('© 2026 冰翼逆时光')
    expect(text).toContain('完全免费')
    expect(text).toContain('Apache-2.0开源')
    expect(text).toContain('GitHub仓库')
    expect(text).not.toContain('开发中')
    wrapper.unmount()
  })

  it('点“检查更新”只调一次后端，已是最新版给出提示', async () => {
    const wrapper = mount(AboutDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    findButton('检查更新').click()
    await flushPromises()
    expect(checkUpdate).toHaveBeenCalledTimes(1)
    expect(document.body.textContent).toContain('已是最新版本1.0.0')
    wrapper.unmount()
  })

  it('有新版本时显示版本、说明和下载按钮，点击走后端打开', async () => {
    checkUpdate.mockResolvedValueOnce({
      available: true, localVersion: '1.0', remoteVersion: '1.1',
      url: 'https://xiaoyizhuji.top/bgcw/downloads/bgcw-1.1.zip', notes: '修了字幕对齐。', error: null,
    })
    const wrapper = mount(AboutDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    findButton('检查更新').click()
    await flushPromises()
    expect(document.body.textContent).toContain('服务器上有新版本1.1')
    expect(document.body.textContent).toContain('更新说明：修了字幕对齐。')
    const dlBtn = findButton('打开下载页')
    expect(dlBtn).toBeTruthy()
    dlBtn.click()
    await flushPromises()
    expect(openUpdateDownload).toHaveBeenCalledTimes(1)
    expect(document.body.textContent).toContain('已在浏览器打开下载页')
    wrapper.unmount()
  })

  it('发现新版但没给下载地址时不显示空按钮；服务器报错如实提示', async () => {
    checkUpdate.mockResolvedValueOnce({
      available: true, localVersion: '1.0', remoteVersion: '1.1', url: null, notes: '', error: null,
    })
    const wrapper = mount(AboutDialog, { props: { show: true }, attachTo: document.body })
    await flushPromises()
    findButton('检查更新').click()
    await flushPromises()
    expect(findButton('打开下载页')).toBeFalsy()
    expect(document.body.textContent).toContain('服务器没给下载地址')

    checkUpdate.mockResolvedValueOnce({
      available: false, localVersion: '1.0', remoteVersion: null, url: null, notes: '',
      error: 'latest.json返回HTTP 404',
    })
    findButton('检查更新').click()
    await flushPromises()
    expect(document.body.textContent).toContain('检查失败：latest.json返回HTTP 404')
    wrapper.unmount()
  })
})
