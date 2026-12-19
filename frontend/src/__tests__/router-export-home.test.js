// @vitest-environment jsdom
import { describe, expect, it }from 'vitest'
import router from '../router/index.js'

describe('启动页：导出草稿', () => {
  it('根地址打开后进入 /export', async () => {
    await router.replace('/assets')
    await router.replace('/')
    expect(router.currentRoute.value.path).toBe('/export')
  })

  it('下线的旧项目地址也回导出草稿，不再回立绘合成', async () => {
    await router.replace('/project/legacy/export')
    expect(router.currentRoute.value.path).toBe('/export')
  })

  it('表情下载有独立路由 /douyin-emoji', async () => {
    await router.replace('/douyin-emoji')
    expect(router.currentRoute.value.path).toBe('/douyin-emoji')
  })

  it('未知地址回导出草稿，不留白屏', async () => {
    await router.replace('/a-path-that-does-not-exist')
    expect(router.currentRoute.value.path).toBe('/export')
  })
})
