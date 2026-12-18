// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import SettingsPage from '../SettingsPage.vue'
import { NButton, NInput }from 'naive-ui'
import { getSettings, saveSettings, DEFAULT_SETTINGS, chooseFolder }from '../../api/settings.js'
import { getBrand }from '../../api/brand.js'
import { checkUpdate, openUpdateDownload }from '../../api/update.js'
import { getAssistantSettings, saveAssistantSettings }from '../../api/assistant.js'
import { emojiAiTest }from '../../api/emojiAi.js'
import { getMediaPaths, saveMediaPaths, chooseMediaPath }from '../../api/mediaPaths.js'
import { getFeedbackSummary, retryFeedback }from '../../api/feedback.js'


vi.mock('../../api/settings.js', () => ({
  DEFAULT_SETTINGS: { singleMode: 'folder', singlePath: '', batchPath: '', dragPath: '' },
  getSettings: vi.fn(async () => ({
    singleMode: 'folder',
    singlePath: 'D:\\单张',
    batchPath: '',
    dragPath: '',
    defaultSinglePath: 'D:\\默认单张',
    defaultBatchPath: 'D:\\默认批量',
    defaultDragPath: 'D:\\默认拖出',
    effectiveBatchPath: 'D:\\默认批量',
    effectiveDragPath: 'D:\\默认拖出',
  })),
  saveSettings: vi.fn(async (values) => ({
    ...values,
    defaultSinglePath: 'D:\\默认单张',
    defaultBatchPath: 'D:\\默认批量',
    defaultDragPath: 'D:\\默认拖出',
    effectiveBatchPath: 'D:\\默认批量',
    effectiveDragPath: 'D:\\默认拖出',
  })),
  // 选文件夹（r27）：默认返回一个挑好的路径；取消/报错的用例在下面单测里改写。
  chooseFolder: vi.fn(async () => ({ path: 'D:\\挑的' })),
}))

vi.mock('../../api/brand.js', () => ({
  getBrand: vi.fn(async () => ({
    appName: '冰翼Gal创作工坊',
    version: '1.0',
    tagline: 'Galgame素材工作台',
    copyright: '© 2026冰翼逆时光',
  })),
}))

vi.mock('../../api/update.js', () => ({
  checkUpdate: vi.fn(),
  openUpdateDownload: vi.fn(),
}))

vi.mock('../../api/assistant.js', () => ({
  getAssistantSettings: vi.fn(async () => ({ models: [], activeModelId: '' })),
  saveAssistantSettings: vi.fn(),
}))

vi.mock('../../api/emojiAi.js', () => ({
  emojiAiTest: vi.fn(),
}))

// 素材目录三项：默认表情库、素材库用原位置，立绘库指着一个不存在的目录。
vi.mock('../../api/mediaPaths.js', () => ({
  getMediaPaths: vi.fn(async () => ({
    file: 'D:\\素材目录.json',
    paths: {
      emojiLibrary: { value: '', effective: 'D:\\表情库', exists: true, legacy: 'D:\\表情库', label: '表情包库' },
      assets: { value: '', effective: 'D:\\素材', exists: true, legacy: 'D:\\素材', label: '素材库' },
      cast: { value: 'E:\\立绘', effective: 'E:\\立绘', exists: false, legacy: '', label: '立绘库' },
    },
  })),
  saveMediaPaths: vi.fn(async (values) => ({
    file: 'D:\\素材目录.json',
    paths: {
      emojiLibrary: { value: values.emojiLibrary || '', effective: values.emojiLibrary || 'D:\\表情库', exists: true, legacy: 'D:\\表情库', label: '表情包库' },
      assets: { value: values.assets || '', effective: values.assets || 'D:\\素材', exists: true, legacy: 'D:\\素材', label: '素材库' },
      cast: { value: values.cast || '', effective: values.cast || '', exists: Boolean(values.cast), legacy: '', label: '立绘库' },
    },
  })),
  chooseMediaPath: vi.fn(async () => ({ path: 'D:\\挑的素材' })),
}))

// 网络卡：默认有一条待补发，地址是线上反馈口
vi.mock('../../api/feedback.js', () => ({
  getFeedbackSummary: vi.fn(async () => ({
    uploadUrl: 'https://xiaoyizhuji.top/bgcw/feedback',
    pending: 1,
  })),
  retryFeedback: vi.fn(async () => ({ sent: 1, pending: 0 })),
}))

describe('SettingsPage：恢复默认（B3，r11）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  function findButton(wrapper, label) {
    return wrapper.findAll('button').find((b) => b.text().trim() === label)
  }

  it('点“恢复默认”先弹确认，确认后存默认四项', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findButton(wrapper, '恢复默认').trigger('click')
    await flushPromises()

    // 确认框里只说保存位置，不再提 AI 模型（R34：AI 卡已拿掉）。弹窗 teleport 到 body，从 body 里读。
    const dialogText = document.body.querySelector('.confirm-dialog').textContent
    expect(dialogText).toContain('恢复默认设置？')
    expect(dialogText).toContain('保存位置恢复成默认')
    expect(dialogText).not.toContain('AI')
    expect(saveSettings).not.toHaveBeenCalled()

    // 确认框里的确认键（红色按钮），不是页面上那个同名按钮。
    const confirmBtn = wrapper.findAllComponents(NButton).find((b) => b.props('type') === 'error')
    await confirmBtn.trigger('click')
    await flushPromises()

    expect(saveSettings).toHaveBeenCalledTimes(1)
    expect(saveSettings).toHaveBeenCalledWith({ ...DEFAULT_SETTINGS })
    expect(wrapper.text()).toContain('已恢复默认')
  })

  it('确认框里点取消就不存', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findButton(wrapper, '恢复默认').trigger('click')
    await flushPromises()
    const cancelBtn = wrapper.findAllComponents(NButton).find((b) => b.text() === '取消')
    await cancelBtn.trigger('click')
    await flushPromises()

    expect(saveSettings).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('已恢复默认')
  })
})

describe('SettingsPage：选择文件夹（r27）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  function findButton(wrapper, label) {
    return wrapper.findAll('button').find((b) => b.text().trim() === label)
  }

  function findPickButtons(wrapper) {
    // 保存位置三张卡在前面，素材目录那张也在后面用同样的按钮文案，只取前三个。
    return wrapper.findAll('button').filter((b) => b.text().trim() === '选择文件夹').slice(0, 3)
  }

  function firstDirInput(wrapper) {
    return wrapper.find('input[placeholder="留空用默认位置"]')
  }

  it('点“选择文件夹”调后端选框，选了就填进输入框并当场存（R45）', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findPickButtons(wrapper)[0].trigger('click')
    await flushPromises()

    expect(chooseFolder).toHaveBeenCalledWith('single', 'D:\\单张', expect.any(AbortSignal))
    expect(firstDirInput(wrapper).element.value).toBe('D:\\挑的')
    expect(saveSettings).toHaveBeenCalledTimes(1)
    expect(saveSettings.mock.calls[0][0]).toMatchObject({ singlePath: 'D:\\挑的' })
  })

  it('批量保存那张传batch、初始目录用生效位置', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findPickButtons(wrapper)[1].trigger('click')
    await flushPromises()

    expect(chooseFolder).toHaveBeenCalledWith('batch', 'D:\\默认批量', expect.any(AbortSignal))
  })

  it('框里点了取消（path为空）就不改', async () => {
    chooseFolder.mockResolvedValueOnce({ path: '' })
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findPickButtons(wrapper)[0].trigger('click')
    await flushPromises()

    expect(firstDirInput(wrapper).element.value).toBe('D:\\单张')
    expect(wrapper.text()).not.toContain('没有响应')
  })

  it('选框报错就显示在字段下面', async () => {
    chooseFolder.mockRejectedValueOnce(new Error('选择文件夹目前仅支持Windows'))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findPickButtons(wrapper)[0].trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('选择文件夹目前仅支持Windows')
  })

  it('一个文件夹框没关时，三个选择按钮、三个输入框和恢复默认都锁住', async () => {
    let release
    chooseFolder.mockImplementationOnce(() => new Promise((resolve) => { release = resolve }))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    const picks = findPickButtons(wrapper)
    expect(picks).toHaveLength(3)
    await picks[0].trigger('click')
    await flushPromises()

    for (const pick of picks) expect(pick.attributes('disabled')).toBeDefined()
    // R45：底部不再有“保存设置”，锁的是三个路径输入框和恢复默认。
    for (const input of wrapper.findAll('input[placeholder="留空用默认位置"]')) {
      expect(input.attributes('disabled')).toBeDefined()
    }
    expect(findButton(wrapper, '恢复默认').attributes('disabled')).toBeDefined()

    release({ path: '' })
    await flushPromises()
  })

  it('等框的时候点“取消”就不等了，也不报错', async () => {
    chooseFolder.mockImplementationOnce((_t, _i, signal) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => {
        const error = new Error('The user aborted a request.')
        error.name = 'AbortError'
        reject(error)
      })
    }))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findPickButtons(wrapper)[0].trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('正在等文件夹框')
    await findButton(wrapper, '取消').trigger('click')
    await flushPromises()

    expect(wrapper.text()).not.toContain('文件夹选择框没有响应')
  })
})

describe('SettingsPage：素材目录（12-04 换机要能改）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  // 素材目录三张按钮在保存位置三张之后，按顺序跳过前三个。
  function mediaPickButtons(wrapper) {
    return wrapper.findAll('button').filter((b) => b.text().trim() === '选择文件夹').slice(3)
  }

  it('读回来三项，指着不存在的目录给提示', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    expect(getMediaPaths).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('表情包库')
    expect(wrapper.text()).toContain('现在用原位置：D:\\表情库')
    expect(wrapper.text()).toContain('这个目录不在了，重选一下')
  })

  it('选完目录就填进输入框并保存', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await mediaPickButtons(wrapper)[2].trigger('click')
    await flushPromises()

    // 立绘库那条指的目录不在了，不拿死路径当初值，直接空着开框。
    expect(chooseMediaPath).toHaveBeenCalledWith('cast', '选择立绘库目录', '', expect.any(AbortSignal))
    expect(wrapper.find('input[placeholder="放人物立绘的根目录"]').element.value).toBe('D:\\挑的素材')
    expect(saveMediaPaths).toHaveBeenCalledWith(expect.objectContaining({ cast: 'D:\\挑的素材' }))
  })

  it('输入框改完失焦就存，不用再点一次保存', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    const input = wrapper.find('input[placeholder="放表情包的目录（比如emoji-download）"]')
    await input.setValue('F:\\新表情库')
    await input.trigger('change')
    await flushPromises()

    expect(saveMediaPaths).toHaveBeenCalledWith({
      emojiLibrary: 'F:\\新表情库',
      assets: '',
      cast: 'E:\\立绘',
    })
    expect(wrapper.text()).toContain('已保存')
  })
})

describe('SettingsPage：一行一个（R39，接r26的满宽）', () => {
  it('页面照常挂载：目录卡 + AI模型卡都在，不再放关于卡', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    const text = wrapper.text()
    for (const label of ['单张保存', '批量保存', '拖出文件夹', 'AI模型']) {
      expect(text, `设置页缺“${label}”`).toContain(label)
    }
    expect(wrapper.find('.about-card').exists()).toBe(false)
    expect(text).not.toContain('百度翻译')
    expect(wrapper.find('.cards').exists()).toBe(true)
  })
})

describe('SettingsPage：改完就生效（R45）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  function dirInput(wrapper) {
    return wrapper.find('input[placeholder="留空用默认位置"]')
  }

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

  it('页面上没有“保存设置”和多余的自动保存提示', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()

    const labels = wrapper.findAll('button').map((b) => b.text().trim())
    expect(labels).not.toContain('保存设置')
    expect(labels).toContain('恢复默认')
    expect(wrapper.text()).not.toContain('改完就生效，自动保存')
    expect(wrapper.find('.net-card').exists()).toBe(false)
    wrapper.unmount()
  })

  it('路径改完停手就自动落盘，不用再点按钮', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await dirInput(wrapper).setValue('E:\\新的单张')
    await wait(600)
    await flushPromises()

    expect(saveSettings).toHaveBeenCalledTimes(1)
    expect(saveSettings.mock.calls[0][0]).toMatchObject({ singlePath: 'E:\\新的单张' })
    expect(wrapper.text()).toContain('已保存')
    wrapper.unmount()
  })

  it('内容跟上次存的一样就不重复写盘', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await dirInput(wrapper).setValue('E:\\同一处')
    await wait(600)
    await flushPromises()
    expect(saveSettings).toHaveBeenCalledTimes(1)

    // 改回原值再敲一遍同一个位置：内容没变，不该再发一次保存。
    await dirInput(wrapper).setValue('E:\\同一处')
    await wait(600)
    await flushPromises()
    expect(saveSettings).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('存失败就把原因写在下面，不静默吞掉', async () => {
    saveSettings.mockRejectedValueOnce(new Error('磁盘写满了'))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await dirInput(wrapper).setValue('E:\\写不进去')
    await wait(600)
    await flushPromises()

    expect(wrapper.find('.save-message').text()).toContain('磁盘写满了')
    expect(wrapper.find('.save-message').classes()).toContain('error')
    wrapper.unmount()
  })
})

describe('SettingsPage：AI接口卡（r43，从导出页弹窗搬来）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  function findButton(wrapper, label) {
    return wrapper.findAll('button').find((b) => b.text().trim() === label)
  }

  function aiField(wrapper, placeholder) {
    const comp = wrapper.findAllComponents(NInput).find((i) => i.props('placeholder') === placeholder)
    return comp.find('input')
  }

  function aiPasswordField(wrapper) {
    const comp = wrapper.findAllComponents(NInput).find((i) => i.props('type') === 'password')
    return comp.find('input')
  }

  it('填地址、模型和密钥，保存后不把密钥留在输入框', async () => {
    getAssistantSettings.mockResolvedValue({ models: [], activeModelId: '' })
    saveAssistantSettings.mockImplementation(async (payload) => ({
      models: payload.models.map((model) => ({ ...model, hasApiKey: Boolean(model.apiKey) })),
      activeModelId: payload.activeModelId,
    }))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    expect(getAssistantSettings).toHaveBeenCalledTimes(1)
    await findButton(wrapper, '保存模型').trigger('click')
    await flushPromises()
    expect(saveAssistantSettings).not.toHaveBeenCalled()
    expect(wrapper.find('.ai-message').text()).toBe('填上接口地址和模型名')
    await aiField(wrapper, '如：豆包视觉').setValue('我的视觉模型')
    await aiField(wrapper, '服务商给的模型名').setValue('vision-1')
    await aiField(wrapper, '如：https://服务商地址/v1').setValue('https://example.com/v1')
    await aiPasswordField(wrapper).setValue('sk-test')
    await findButton(wrapper, '保存模型').trigger('click')
    await flushPromises()
    const payload = saveAssistantSettings.mock.calls[0][0]
    expect(payload.models[0]).toMatchObject({ name: '我的视觉模型', model: 'vision-1', baseUrl: 'https://example.com/v1', apiKey: 'sk-test' })
    expect(payload.activeModelId).toBe(payload.models[0].id)
    expect(aiPasswordField(wrapper).element.value).toBe('')
    expect(aiPasswordField(wrapper).attributes('placeholder')).toBe('已保存，留空不改')
    expect(wrapper.find('.ai-message').text()).toBe('模型已保存')
  })

  it('已存的模型能切出来改，留空的密钥原样交给后端沿用', async () => {
    getAssistantSettings.mockResolvedValue({ models: [
      { id: 'm1', name: '豆包', baseUrl: 'https://a.com/v1', model: 'a-vision', hasApiKey: true },
      { id: 'm2', name: '备用的', baseUrl: 'https://b.com/v1', model: 'b-vision', hasApiKey: false },
    ], activeModelId: 'm2' })
    saveAssistantSettings.mockImplementation(async (payload) => ({ ...payload, models: payload.models.map((m) => ({ ...m, hasApiKey: true })) }))
    const wrapper = mount(SettingsPage)
    await flushPromises()
    expect(aiField(wrapper, '服务商给的模型名').element.value).toBe('b-vision')
    await wrapper.findComponent('.ai-model-select').vm.$emit('update:value', 'm1')
    expect(aiField(wrapper, '服务商给的模型名').element.value).toBe('a-vision')
    await findButton(wrapper, '保存模型').trigger('click')
    await flushPromises()
    const payload = saveAssistantSettings.mock.calls[0][0]
    expect(payload.activeModelId).toBe('m1')
    expect(payload.models.find((model) => model.id === 'm1').apiKey).toBe('')
    expect(payload.models.find((model) => model.id === 'm2').model).toBe('b-vision')
  })

  it('常用模型一点就填好接口和模型名，用户只用补API Key', async () => {
    getAssistantSettings.mockResolvedValue({ models: [], activeModelId: '' })
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await wrapper.findComponent('.ai-preset-select').vm.$emit('update:value', 'Kimi K3.1 Pro（月之暗面）')
    expect(aiField(wrapper, '如：豆包视觉').element.value).toBe('Kimi K3.1 Pro')
    expect(aiField(wrapper, '如：https://服务商地址/v1').element.value).toBe('https://api.moonshot.cn/v1')
    expect(aiField(wrapper, '服务商给的模型名').element.value).toBe('kimi-k3.1-pro')
    // 预设只填接口和模型，密钥还得用户自己给
    expect(aiPasswordField(wrapper).element.value).toBe('')
  })

  it('带旧密钥切预设时当新模型填，不把别家的密钥带过去', async () => {
    getAssistantSettings.mockResolvedValue({ models: [
      { id: 'm1', name: '豆包', baseUrl: 'https://a.com/v1', model: 'a-vision', hasApiKey: true },
    ], activeModelId: 'm1' })
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await wrapper.findComponent('.ai-preset-select').vm.$emit('update:value', 'GLM-4.6V（智谱）')
    expect(aiField(wrapper, '如：豆包视觉').element.value).toBe('GLM-4.6V')
    expect(aiPasswordField(wrapper).attributes('placeholder')).toBe('服务商给的密钥')
  })

  it('测试连接先存再测，看不见图的模型如实提示', async () => {
    getAssistantSettings.mockResolvedValue({ models: [{ id: 'm1', name: '豆包', baseUrl: 'https://a.com/v1', model: 'a', hasApiKey: true }], activeModelId: 'm1' })
    saveAssistantSettings.mockImplementation(async (payload) => payload)
    emojiAiTest.mockResolvedValue({ ok: true, vision: false, modelName: '豆包', message: '连上了，但这个模型看不到图里的字，换一个能看图的模型' })
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await findButton(wrapper, '测试连接').trigger('click')
    await flushPromises()
    expect(saveAssistantSettings).toHaveBeenCalledTimes(1)
    expect(emojiAiTest).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.ai-message').text()).toContain('看不到图里的字')
    expect(wrapper.find('.ai-message').classes()).not.toContain('ok')
  })

  it('接口地址不以http://或https://开头时拦住不发后端', async () => {
    const wrapper = mount(SettingsPage)
    await flushPromises()
    await aiField(wrapper, '服务商给的模型名').setValue('gpt-4o')
    await aiField(wrapper, '如：https://服务商地址/v1').setValue('api.openai.com/v1')
    await findButton(wrapper, '保存模型').trigger('click')
    await flushPromises()
    expect(saveAssistantSettings).not.toHaveBeenCalled()
    expect(wrapper.find('.ai-message').text()).toContain('http://或https://')
    expect(wrapper.find('.ai-message').classes()).not.toContain('ok')
  })
})
