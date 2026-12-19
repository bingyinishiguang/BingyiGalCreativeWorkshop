import { describe, it, expect, vi, beforeEach, afterEach }from 'vitest'
import { createPinia, setActivePinia }from 'pinia'
import { useUiStore }from './ui.js'

describe('useUiStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('默认是工作台视图、流水线收起、没有选中行', () => {
    const ui = useUiStore()
    expect(ui.homeView).toBe('workshop')
    expect(ui.showPipelineStrip).toBe(false)
    expect(ui.selectedRowId).toBe('')
    expect(ui.toast).toBe('')
  })

  it('首页子视图只在三档里切', () => {
    const ui = useUiStore()
    ui.showHomeView('tools')
    expect(ui.homeView).toBe('tools')
    ui.showHomeView('all')
    expect(ui.homeView).toBe('all')
    ui.showHomeView('nope')
    expect(ui.homeView).toBe('all')
  })

  it('流水线开关来回切', () => {
    const ui = useUiStore()
    ui.togglePipelineStrip()
    expect(ui.showPipelineStrip).toBe(true)
    ui.togglePipelineStrip()
    expect(ui.showPipelineStrip).toBe(false)
  })

  it('选中行和轻提示：提示2.6秒后自己消失', () => {
    const ui = useUiStore()
    ui.selectRow('k123')
    expect(ui.selectedRowId).toBe('k123')
    ui.showToast('还没接进来')
    expect(ui.toast).toBe('还没接进来')
    vi.advanceTimersByTime(2600)
    expect(ui.toast).toBe('')
  })
})
