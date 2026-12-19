// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createPinia, setActivePinia }from 'pinia'
import VoiceSynthPage from '../VoiceSynthPage.vue'
import { NSelect, NSlider }from 'naive-ui'
import {
  adoptVoiceTake,
  generateTake,
  getComponentStatus,
  getDevices,
  getTtsSettings,
  getVoices,
  listAdoptedVoices,
  pickTtsComponent,
  saveTtsSettings,
  saveVoiceFile,
  selectVoice,
}from '../../api/voice.js'

const mockPush = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: mockPush }),
}))

// 复用配音页同一套 api：getVoices / selectVoice / generateTake / takeMediaUrl，
// 外加独立工具的新接口 adopt / list。
vi.mock('../../api/voice.js', () => ({
  getComponentStatus: vi.fn(async () => ({ connected: true, message: '已连接' })),
  pickTtsComponent: vi.fn(async () => ({ cancelled: true })),
  getDevices: vi.fn(async () => ({ gpu: true, name: 'Test CUDA GPU', message: 'CUDA可用' })),
  getHardware: vi.fn(async () => ({ recommendation: 'gpu', reason: '硬件支持CUDA' })),
  getTtsSettings: vi.fn(async () => ({ device: 'cpu', serviceMode: 'managed' })),
  saveTtsSettings: vi.fn(async (payload) => ({ device: payload.device, serviceMode: 'managed' })),
  getVoices: vi.fn(async () => ({
    items: Array.from({ length: 15 }, (_, i) => ({
      id: `v${i + 1}`,
      name: `角色${i + 1}`,
      work: '测试作品',
      ready: true,
    })),
  })),
  selectVoice: vi.fn(async () => ({})),
  generateTake: vi.fn(async () => ({ id: 'take-1', duration: 2.5, audioId: 'a1' })),
  takeMediaUrl: (takeId) => `/api/localtts/media?id=${encodeURIComponent(takeId)}`,
  adoptVoiceTake: vi.fn(async () => ({
    name: '你好世界',
    path: '/x/t1.wav',
    duration: 2.5,
    size: 12345,
    url: '/api/voice-synth/download?name=t1',
  })),
  saveVoiceFile: vi.fn(async () => ({
    name: '你好世界-20261219-120000.wav',
    path: '/x/exports/你好世界-20261219-120000.wav',
    dir: '/x/exports',
  })),
  listAdoptedVoices: vi.fn(),
}))

vi.mock('../../api/export.js', () => ({
  openFolder: vi.fn(async () => ({ ok: true })),
}))

function mountPage() {
  return mount(VoiceSynthPage)
}

// Naive控件没有原生select/range：用组件的update:value事件驱动，和用户操作等价。
async function setSelect(wrapper, id, value) {
  await wrapper.findComponent(id).vm.$emit('update:value', value)
  await flushPromises()
}

async function setSlider(wrapper, id, value) {
  await wrapper.findComponent(id).vm.$emit('update:value', value)
  await flushPromises()
}

describe('VoiceSynthPage：独立语音合成', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    listAdoptedVoices.mockResolvedValueOnce({ items: [] })
    listAdoptedVoices.mockResolvedValue({
      items: [
        {
          name: '你好世界',
          path: '/x/t1.wav',
          duration: 2.5,
          size: 12345,
          url: '/api/voice-synth/download?name=t1',
          created: '2026-11-15',
        },
      ],
    })
  })

  it('渲染出来：文字框、15个声音的下拉框、生成按钮；全程不带项目', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('#synth-text').exists()).toBe(true)
    const options = wrapper.findComponent('#synth-voice').props('options')
    // 15 个角色声音；“未选声音”是占位文字，不是选项
    expect(options.length).toBe(15)
    expect(options.map((o) => o.label)).toContain('角色1 · 测试作品')
    expect(wrapper.findComponent('#synth-voice').props('placeholder')).toBe('未选声音')
    expect(wrapper.findAll('button').some((b) => b.text().includes('生成'))).toBe(true)
    expect(wrapper.text()).not.toContain('项目')
    expect(getVoices).toHaveBeenCalled()
  })

  it('选声音后点生成：先selectVoice再generateTake，候选出现，可试听、可采用、可下载', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.find('#synth-text textarea').setValue('你好世界')
    await setSelect(wrapper, '#synth-voice', 'v1')
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '生成').trigger('click')
    await flushPromises()

    expect(selectVoice).toHaveBeenCalledWith('v1')
    expect(generateTake).toHaveBeenCalledWith(
      expect.objectContaining({
        text: '你好世界',
        textLanguage: 'zh',
        textSplitMethod: 'cut2',
        speed: 1,
        fragmentInterval: 0.1,
        sampleSteps: 32,
      }),
    )
    const candidate = wrapper.find('.take-row')
    expect(candidate.exists()).toBe(true)
    expect(candidate.text()).toContain('你好世界')
    expect(candidate.text()).toContain('2.50s')
    expect(candidate.findAll('button').some((b) => b.text().includes('试听'))).toBe(true)
    // 生成不等于采用：第一条也必须等 adopt 接口成功才显示已采用。
    expect(candidate.text()).toContain('采用')
    expect(candidate.text()).not.toContain('已采用')
    expect(adoptVoiceTake).not.toHaveBeenCalled()
    await candidate.findAll('button').find((b) => b.text() === '下载').trigger('click')
    await flushPromises()
    expect(saveVoiceFile).toHaveBeenCalledWith({ takeId: 'take-1', label: '你好世界' })
  })

  it('第二条是新候选：点采用走 /api/voice-synth/adopt，已采用列表出现下载地址', async () => {
    generateTake
      .mockResolvedValueOnce({ id: 'take-1', duration: 2.5, audioId: 'a1' })
      .mockResolvedValueOnce({ id: 'take-2', duration: 3.0, audioId: 'a2' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.find('#synth-text textarea').setValue('你好世界')
    await setSelect(wrapper, '#synth-voice', 'v1')
    const generateBtn = () => wrapper.findAll('button').find((b) => b.text() === '生成')
    await generateBtn().trigger('click')
    await flushPromises()
    await generateBtn().trigger('click')
    await flushPromises()

    const rows = wrapper.findAll('.take-row')
    expect(rows.length).toBe(2)
    const second = rows[1]
    expect(second.text()).toContain('采用')
    await second.findAll('button').find((b) => b.text() === '采用').trigger('click')
    await flushPromises()

    expect(adoptVoiceTake).toHaveBeenCalledWith('take-2', '你好世界')
    expect(listAdoptedVoices).toHaveBeenCalled()
    const adopted = wrapper.find('.adopted-block')
    expect(adopted.exists()).toBe(true)
    expect(adopted.text()).toContain('你好世界')
    await adopted.findAll('button').find((b) => b.text() === '下载').trigger('click')
    await flushPromises()
    expect(saveVoiceFile).toHaveBeenCalledWith({ name: '你好世界' })

    // 再采用第一条，两条都要保留自己的已采用状态，不能只记最后一个 id。
    await rows[0].findAll('button').find((b) => b.text() === '采用').trigger('click')
    await flushPromises()
    expect(adoptVoiceTake).toHaveBeenCalledWith('take-1', '你好世界')
    for (const row of wrapper.findAll('.takes-block .take-row')) expect(row.text()).toContain('已采用')
  })

  it('本页可切到CUDA；独立组件未连接时可选择组件并重检', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('设备：CPU · CUDA可用')
    await wrapper.findAll('button').find((b) => b.text() === '使用CUDA').trigger('click')
    await flushPromises()
    expect(saveTtsSettings).toHaveBeenCalledWith({ device: 'cuda' })
    expect(wrapper.text()).toContain('设备：CUDA · CUDA可用')

    getComponentStatus.mockResolvedValueOnce({ connected: false, message: '未连接' })
    const disconnected = mountPage()
    await flushPromises()
    pickTtsComponent.mockResolvedValueOnce({ cancelled: false })
    const pick = disconnected.findAll('button').find((b) => b.text() === '选择语音组件')
    expect(pick.exists()).toBe(true)
    await pick.trigger('click')
    await flushPromises()
    expect(pickTtsComponent).toHaveBeenCalled()
  })

  it('组件Torch不支持CUDA时阻止无效生成，并允许直接改用CPU', async () => {
    getTtsSettings.mockResolvedValueOnce({ device: 'cuda', serviceMode: 'managed' })
    getDevices.mockResolvedValueOnce({ gpu: false, message: '当前Torch是CPU构建' })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.find('#synth-text textarea').setValue('你好世界')
    await setSelect(wrapper, '#synth-voice', 'v1')
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '生成').trigger('click')
    await flushPromises()
    expect(generateTake).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('改用CPU')
    await wrapper.findAll('button').find((b) => b.text() === '改用CPU').trigger('click')
    await flushPromises()
    expect(saveTtsSettings).toHaveBeenCalledWith({ device: 'cpu' })
  })

  it('空文字或没选声音时生成按钮是禁用的', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const generateBtn = wrapper.findAll('button').find((b) => b.text() === '生成')
    expect(generateBtn.attributes('disabled')).toBeDefined()
    await wrapper.find('#synth-text textarea').setValue('有文字了')
    await flushPromises()
    // 还是没选声音，依然禁用
    expect(generateBtn.attributes('disabled')).toBeDefined()
    expect(generateTake).not.toHaveBeenCalled()
  })

  it('目标语种只保留中文和日语；停顿不展示，采样步数是第四列滑块', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const languages = wrapper.findComponent('#synth-language').props('options')
    expect(languages.map((o) => o.label)).toEqual(['中文', '日语'])
    expect(wrapper.findComponent('#synth-language').props('value')).toBe('zh')
    expect(wrapper.findComponent('#synth-split').props('value')).toBe('cut2')
    expect(wrapper.findComponent('#synth-speed').props('value')).toBe(1)
    expect(wrapper.find('#synth-pause').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('句间停顿')
    const steps = wrapper.findComponent('#synth-steps')
    expect(steps.exists()).toBe(true)
    expect(steps.props('value')).toBe(32)
    expect(steps.props('min')).toBe(4)
    expect(steps.props('max')).toBe(32)
    expect(steps.props('step')).toBe(4)
    expect(wrapper.text()).not.toContain('重复惩罚')
    expect(wrapper.text()).not.toContain('温度')
  })

  it('音色设置里的语种、切句、语速和采样步数会回填到本次生成参数', async () => {
    getTtsSettings.mockResolvedValueOnce({
      device: 'cpu',
      serviceMode: 'managed',
      textLanguage: 'ja',
      textSplitMethod: 'cut5',
      speed: 1.35,
      fragmentInterval: 0.8,
      sampleSteps: 16,
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.findComponent('#synth-language').props('value')).toBe('ja')
    expect(wrapper.findComponent('#synth-split').props('value')).toBe('cut5')
    expect(wrapper.findComponent('#synth-speed').props('value')).toBe(1.35)
    expect(wrapper.find('#synth-pause').exists()).toBe(false)
    expect(wrapper.findComponent('#synth-steps').props('value')).toBe(16)
  })

  it('本次参数会随generateTake传给后端，不改音色预设', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.find('#synth-text textarea').setValue('日本語のテスト')
    await setSelect(wrapper, '#synth-voice', 'v1')
    await setSelect(wrapper, '#synth-language', 'ja')
    await setSelect(wrapper, '#synth-split', 'cut5')
    await setSlider(wrapper, '#synth-speed', 1.3)
    await setSlider(wrapper, '#synth-steps', 8)
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '生成').trigger('click')
    await flushPromises()

    expect(generateTake).toHaveBeenCalledWith(expect.objectContaining({
      text: '日本語のテスト',
      textLanguage: 'ja',
      textSplitMethod: 'cut5',
      speed: 1.3,
      fragmentInterval: 0.1,
      sampleSteps: 8,
    }))
    expect(saveTtsSettings).not.toHaveBeenCalled()
  })

  // R41：用户嫌文字框太矮（原来 4 行 / min-height 90px），加高到 6 行。
  it('R41：文字框是6行', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('#synth-text textarea').attributes('rows')).toBe('6')
  })
})
