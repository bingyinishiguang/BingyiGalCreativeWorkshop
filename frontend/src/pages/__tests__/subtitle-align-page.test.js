// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach }from 'vitest'
import { mount, flushPromises }from '@vue/test-utils'
import { createPinia, setActivePinia }from 'pinia'
import SubtitleAlignPage from '../SubtitleAlignPage.vue'
import {
  analyzeStandaloneSubtitles,
  listSubtitleUploads,
  recognizeStandaloneSubtitles,
  uploadSubtitleAudio,
}from '../../api/subtitle.js'
import { listAdoptedVoices }from '../../api/voice.js'

const mockPush = vi.fn()
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: mockPush }),
}))

const ADOPTED = [
  {
    name: '20261120-120000-你好.wav',
    path: 'C:\\data\\LocalTTS\\standalone\\20261120-120000-你好.wav',
    duration: 2,
    size: 12345,
    url: '/api/voice-synth/media?name=20261120-120000-%E4%BD%A0%E5%A5%BD.wav',
    created: '2026-11-20T12:00:00+00:00',
  },
  {
    name: '20261120-120100-再见.wav',
    path: 'C:\\data\\LocalTTS\\standalone\\20261120-120100-再见.wav',
    duration: 3.5,
    size: 23456,
    url: '/api/voice-synth/media?name=20261120-120100-%E5%86%8D%E8%A7%81.wav',
    created: '2026-11-20T12:01:00+00:00',
  },
]

// R34：只对语音合成已采用的音频；任意文件入口已撤掉，不再调 pick-audio。
vi.mock('../../api/subtitle.js', () => ({
  listSubtitleUploads: vi.fn(async () => ({ items: [] })),
  uploadSubtitleAudio: vi.fn(),
  analyzeStandaloneSubtitles: vi.fn(async () => ({
    cues: [
      { start: 0, end: 1, text: '你好', jp: 'こんにちは' },
      { start: 1, end: 2, text: '再见', jp: 'さようなら' },
    ],
    segmentSpans: [[0, 1], [1, 2]],
    finePauses: [],
    duration: 2,
    segments: 2,
    trim: { headTrimMs: 0, fullMs: 2000 },
    mediaUrl: '/api/subtitle-align/media?x=1',
  })),
  recognizeStandaloneSubtitles: vi.fn(async () => ({
    cues: [
      { start: 0, end: 3.3, text: '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？', conf: 'ASR' },
    ],
    text: '呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？',
    duration: 3.372,
    timingSource: 'ASR-ALIGN',
    match: 0.688,
    warning: '',
    model: 'faster-whisper-large-v3-turbo',
    device: 'cpu',
    computeType: 'int8',
    trim: { headTrimMs: 0, fullMs: 3372 },
    mediaUrl: '/api/subtitle-align/media?x=1',
  })),
}))

vi.mock('../../api/voice.js', () => ({
  listAdoptedVoices: vi.fn(async () => ({ items: ADOPTED })),
}))

function mountPage() {
  // R41：页面用 ui store 弹「已读入 xxx.txt」提示，mount 得带上 pinia。
  const pinia = createPinia()
  setActivePinia(pinia)
  return mount(SubtitleAlignPage, { global: { plugins: [pinia] } })
}

function findButton(wrapper, label) {
  return wrapper.findAll('button').find((b) => b.text().includes(label))
}

function runButton(wrapper) {
  return wrapper.find('.run-btn')
}

async function switchToZh(wrapper) {
  await wrapper.findComponent('.mode-switch').vm.$emit('update:value', 'zh')
  await flushPromises()
}

describe('SubtitleAlignPage：只对语音合成已采用的音频', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listAdoptedVoices.mockResolvedValue({ items: ADOPTED })
  })

  it('渲染出来：两种模式、已采用列表、日文+中文框、跨文字对齐、导出SRT；没有文件选择器', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(listAdoptedVoices).toHaveBeenCalled()
    const rows = wrapper.findAll('.audio-row')
    expect(rows.length).toBe(2)
    expect(rows[0].text()).toContain('20261120-120000-你好.wav')
    expect(rows[0].text()).toContain('2.00s')
    expect(rows[1].text()).toContain('3.50s')
    const modes = wrapper.findAll('.mode-card')
    expect(modes.length).toBe(2)
    expect(modes[0].text()).toContain('跨文字对齐')
    expect(modes[0].classes()).toContain('active')
    expect(modes[1].text()).toContain('中文语音识别')
    expect(wrapper.find('#align-zh').exists()).toBe(true)
    expect(wrapper.find('#align-jp').exists()).toBe(true)
    expect(runButton(wrapper).text()).toContain('跨文字对齐')
    // 第3步出了结果才出现，导出SRT按钮在后面的对齐用例里点
    // 任意文件入口已撤：没有“选择音频”按钮
    expect(findButton(wrapper, '选择音频')).toBeUndefined()
    // 跨文字对齐有「上传音频」+ 中文/日文两个「上传 txt」，都不是文件选择器。
    const fileInputs = wrapper.findAll('input[type="file"]')
    expect(fileInputs.length).toBe(3)
    expect(fileInputs[0].attributes('accept')).toContain('.wav')
    fileInputs.slice(1).forEach((input) => expect(input.attributes('accept')).toBe('.txt,text/plain'))
    expect(wrapper.text()).not.toContain('项目')
  })

  it('切到中文语音识别：日文框和日文上传收起，只留中文框和识别按钮', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchToZh(wrapper)
    expect(wrapper.findAll('.mode-card')[1].classes()).toContain('active')
    expect(wrapper.find('#align-zh').exists()).toBe(true)
    expect(wrapper.find('#align-jp').exists()).toBe(false)
    // 上传音频 + 中文 txt；日文 txt 没了
    expect(wrapper.findAll('input[type="file"]').length).toBe(2)
    expect(runButton(wrapper).text()).toContain('识别中文')
    expect(wrapper.text()).toContain('中文原稿，可留空')
  })

  it('上传列表排在已采用前面，并标出来源', async () => {
    listSubtitleUploads.mockResolvedValueOnce({
      items: [{
        name: '20261125-091000-我的配音.wav',
        path: 'F:\\data\\SubtitleAlign\\uploads\\20261125-091000-我的配音.wav',
        duration: 3.2,
        size: 21000,
        url: '/api/subtitle-align/upload-media?name=x',
        created: '2026-11-25T01:10:00+00:00',
        source: 'upload',
      }],
    })
    const wrapper = mountPage()
    await flushPromises()
    const rows = wrapper.findAll('.audio-row')
    expect(rows.length).toBe(3)
    expect(rows[0].text()).toContain('我的配音.wav')
    expect(rows[0].find('.source-chip').text()).toBe('上传')
    expect(rows[1].find('.source-chip').text()).toBe('已采用')
  })

  it('上传音频：调上传接口，成功后进列表并选中', async () => {
    uploadSubtitleAudio.mockResolvedValueOnce({
      name: '20261125-091052-我的配音.wav',
      path: 'F:\\data\\SubtitleAlign\\uploads\\20261125-091052-我的配音.wav',
      duration: 3.37,
      size: 323884,
      url: '/api/subtitle-align/upload-media?name=x',
      created: '2026-11-25T01:10:52+00:00',
    })
    const wrapper = mountPage()
    await flushPromises()
    const audioInput = wrapper.findAll('input[type="file"]')[0]
    const file = {
      name: '我的配音.mp3',
      size: 120000,
      arrayBuffer: async () => new ArrayBuffer(0),
    }
    Object.defineProperty(audioInput.element, 'files', { value: [file], configurable: true })
    await audioInput.trigger('change')
    await flushPromises()

    expect(uploadSubtitleAudio).toHaveBeenCalledWith(file)
    const rows = wrapper.findAll('.audio-row')
    expect(rows.length).toBe(3)
    expect(rows[0].text()).toContain('我的配音.wav')
    expect(rows[0].classes()).toContain('selected')
  })

  it('识别中文：自动填稿、列出ASR字幕、显示模型和原稿匹配度', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchToZh(wrapper)
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    expect(runButton(wrapper).attributes('disabled')).toBeUndefined()
    await runButton(wrapper).trigger('click')
    await flushPromises()

    expect(recognizeStandaloneSubtitles).toHaveBeenCalledWith(ADOPTED[0].path, '')
    expect(wrapper.find('#align-zh textarea').element.value).toBe('呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？')
    expect(wrapper.findAll('.cue-row').length).toBe(1)
    expect(wrapper.find('.cue-text input').element.value).toBe('呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？')
    expect(wrapper.findAll('.conf-chip').some((chip) => chip.text() === 'ASR')).toBe(true)
    expect(wrapper.text()).toContain('中文语音识别锚定原稿')
    expect(wrapper.text()).toContain('原稿匹配69%')
  })

  it('识别失败：报错但不把旧字幕清空', async () => {
    recognizeStandaloneSubtitles.mockRejectedValueOnce(new Error('中文识别模型未安装'))
    const wrapper = mountPage()
    await flushPromises()
    await switchToZh(wrapper)
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await runButton(wrapper).trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('识别失败：中文识别模型未安装')
    expect(wrapper.findAll('.cue-row').length).toBe(0)
  })

  it('返回按钮去 /more，不再去已不存在的 /workshop', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await findButton(wrapper, '返回更多功能').trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/more')
  })

  it('点列表选音频 → 填中文和日文 → 跨文字对齐：调新接口，cue列表按单条列表渲染', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.audio-row')[0].classes()).toContain('selected')

    await wrapper.find('#align-zh textarea').setValue('你好再见')
    await wrapper.find('#align-jp textarea').setValue('こんにちはさようなら')
    await runButton(wrapper).trigger('click')
    await flushPromises()

    expect(analyzeStandaloneSubtitles).toHaveBeenCalledWith(
      'C:\\data\\LocalTTS\\standalone\\20261120-120000-你好.wav',
      'こんにちはさようなら',
      '你好再见',
    )
    const rows = wrapper.findAll('.cue-row')
    expect(rows.length).toBe(2)
    expect(rows[0].find('.cue-text input').element.value).toBe('你好')
    expect(rows[1].find('.cue-text input').element.value).toBe('再见')
    expect(rows[0].findAll('.time-input input')[0].element.value).toBe('0:00.0')
    expect(rows[0].text()).toContain('SNAPPED')
  })

  it('跨文字对齐没选音频、没填中文或没填日文时按钮都是禁用的', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(runButton(wrapper).attributes('disabled')).toBeDefined()
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    // 选了音频但中文还是空的，依然禁用
    expect(runButton(wrapper).attributes('disabled')).toBeDefined()
    await wrapper.find('#align-zh textarea').setValue('你好再见')
    // 有中文但没日文，跨文字对齐也不该跑
    expect(runButton(wrapper).attributes('disabled')).toBeDefined()
    await wrapper.find('#align-jp textarea').setValue('こんにちはさようなら')
    expect(runButton(wrapper).attributes('disabled')).toBeUndefined()
    expect(analyzeStandaloneSubtitles).not.toHaveBeenCalled()
  })

  it('cue可改文字、改时间、合并、删除；导出SRT点了不报错', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    await wrapper.find('#align-zh textarea').setValue('你好再见')
    await wrapper.find('#align-jp textarea').setValue('こんにちはさようなら')
    await runButton(wrapper).trigger('click')
    await flushPromises()

    // 改文字
    const firstText = wrapper.findAll('.cue-text input')[0]
    await firstText.setValue('你好呀')
    await firstText.trigger('change')
    await flushPromises()
    expect(wrapper.findAll('.cue-text input')[0].element.value).toBe('你好呀')

    // 改起止时间
    const firstStart = wrapper.findAll('.cue-row')[0].findAll('.time-input input')[0]
    await firstStart.setValue('0:00.5')
    await firstStart.trigger('change')
    await flushPromises()
    expect(wrapper.findAll('.cue-row')[0].findAll('.time-input input')[0].element.value).toBe('0:00.5')

    // 合并：两条并成一条
    await wrapper.findAll('.cue-row')[0].findAll('button').find((b) => b.text() === '合并').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.cue-row').length).toBe(1)
    expect(wrapper.find('.cue-text input').element.value).toBe('你好呀再见')

    // 导出 SRT（jsdom 下走 data URI 兜底，不报错就行）
    await findButton(wrapper, '导出SRT').trigger('click')
    await flushPromises()

    // 删除：最后一条删掉，列表空了
    await wrapper.findAll('.cue-row')[0].findAll('button').find((b) => b.text() === '删除').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.cue-row').length).toBe(0)
  })

  it('语音库是空的：空态指去语音合成，点按钮进 /voice-synth', async () => {
    listAdoptedVoices.mockResolvedValueOnce({ items: [] })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.findAll('.audio-row').length).toBe(0)
    expect(wrapper.text()).toContain('还没有音频')
    expect(runButton(wrapper).attributes('disabled')).toBeDefined()
    await findButton(wrapper, '去语音合成').trigger('click')
    expect(mockPush).toHaveBeenCalledWith('/voice-synth')
  })

  it('读语音库失败：报出来，不崩', async () => {
    listAdoptedVoices.mockRejectedValueOnce(new Error('本地服务未响应'))
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('读语音库失败')
    expect(wrapper.findAll('.audio-row').length).toBe(0)
  })
})

// R41：用户提的 4 条 UI 问题里，落在本页的是「框太矮 / 空态太高 / 不能传 txt」。
describe('SubtitleAlignPage R41：输入框高度、空态瘦身、上传txt', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listAdoptedVoices.mockResolvedValue({ items: ADOPTED })
  })

  // jsdom 没有 DataTransfer，input.files 是只读的，只能 defineProperty 塞进去。
  function attachFile(inputWrapper, file) {
    Object.defineProperty(inputWrapper.element, 'files', {
      value: [file],
      configurable: true,
    })
    return inputWrapper.trigger('change')
  }

  function makeTxtFile(name, text, encoding = 'utf-8') {
    const bytes = new TextEncoder().encode(text)
    return {
      name,
      size: bytes.byteLength,
      arrayBuffer: async () => bytes.buffer,
      encoding,
    }
  }

  // R41：要喂「非 UTF-8」的字节（GBK / Shift-JIS），不能借 TextEncoder，只能写死字节。
  function makeBytesFile(name, values) {
    const bytes = new Uint8Array(values)
    return {
      name,
      size: bytes.byteLength,
      arrayBuffer: async () => bytes.buffer,
    }
  }

  function txtInputs(wrapper) {
    return wrapper.findAll('input[accept=".txt,text/plain"]')
  }

  it('两个textarea都是5行，中文/日文各有一个txt input，另有一个音频input', async () => {
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('#align-zh textarea').attributes('rows')).toBe('5')
    expect(wrapper.find('#align-jp textarea').attributes('rows')).toBe('5')
    expect(txtInputs(wrapper).length).toBe(2)
    expect(wrapper.findAll('input[type="file"]').length).toBe(3)
  })

  it('“上传txt”按钮点了会去点对应的隐藏file input', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const jpInput = txtInputs(wrapper)[0]
    const zhInput = txtInputs(wrapper)[1]
    const jpClick = vi.spyOn(jpInput.element, 'click')
    const zhClick = vi.spyOn(zhInput.element, 'click')

    const buttons = wrapper.findAll('button').filter((b) => b.text() === '上传txt')
    expect(buttons.length).toBe(2)
    await buttons[0].trigger('click')
    expect(jpClick).toHaveBeenCalled()
    expect(zhClick).not.toHaveBeenCalled()

    await buttons[1].trigger('click')
    expect(zhClick).toHaveBeenCalled()
  })

  it('中文txt读进中文框，显示“已读入 文件名”', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await attachFile(txtInputs(wrapper)[1], makeTxtFile('中文剧本.txt', '你好\n再见'))
    await flushPromises()

    expect(wrapper.find('#align-zh textarea').element.value).toBe('你好\n再见')
    expect(wrapper.find('#align-jp textarea').element.value).toBe('')
    const notes = wrapper.findAll('.file-note')
    expect(notes.length).toBe(1)
    // R41：提示里带上认出来的编码，认错时用户一眼能看见。
    expect(notes[0].text()).toContain('已读入中文剧本.txt（UTF-8）')
  })

  it('日文txt读进日文框，不串到中文框', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await attachFile(txtInputs(wrapper)[0], makeTxtFile('jp.txt', 'こんにちは'))
    await flushPromises()

    expect(wrapper.find('#align-jp textarea').element.value).toBe('こんにちは')
    expect(wrapper.find('#align-zh textarea').element.value).toBe('')
    expect(wrapper.findAll('.file-note')[0].text()).toContain('已读入jp.txt（UTF-8）')
  })

  // R41 真 bug 回归：Shift-JIS 的日文 txt 曾被 GBK「先解成功」蒙掉，正文变成
  // 「嵟弶偺僙儕僼丗…」这串乱码。这条用真实字节守住，别再退回旧实现。
  it('Shift-JIS日文txt读进日文框是正文而不是GBK乱码', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const sjisBytes = [
      0x8d, 0xc5, 0x8f, 0x89, 0x82, 0xcc, 0x83, 0x5a, 0x83, 0x8a, 0x83, 0x74, 0x81, 0x46, 0x8d,
      0xa1, 0x93, 0xfa, 0x82, 0xcd, 0x82, 0xa2, 0x82, 0xa2, 0x93, 0x56, 0x8b, 0x43, 0x82, 0xbe,
      0x82, 0xcb, 0x81, 0x41, 0x8a, 0x4f, 0x82, 0xc9, 0x8f, 0x6f, 0x82, 0xa9, 0x82, 0xaf, 0x82,
      0xe6, 0x82, 0xa4, 0x81, 0x42,
    ]
    await attachFile(txtInputs(wrapper)[0], makeBytesFile('sjis.txt', sjisBytes))
    await flushPromises()

    expect(wrapper.find('#align-jp textarea').element.value).toBe(
      '最初のセリフ：今日はいい天気だね、外に出かけよう。',
    )
    expect(wrapper.findAll('.file-note')[0].text()).toContain('已读入sjis.txt（shift_jis）')
  })

  // 反方向也要守住：GBK 中文不能因为「Shift-JIS 也可能解出来」被抢走。
  it('GBK中文txt读进中文框，不被Shift-JIS抢走', async () => {
    const wrapper = mountPage()
    await flushPromises()
    // 「你好，世界！」的 GBK 字节：Shift-JIS 解会得到一串半角片假名（低分乱码）。
    const gbkBytes = [
      0xc4, 0xe3, 0xba, 0xc3, 0xa3, 0xac, 0xca, 0xc0, 0xbd, 0xe7, 0xa3, 0xa1,
    ]
    await attachFile(txtInputs(wrapper)[1], makeBytesFile('gbk.txt', gbkBytes))
    await flushPromises()

    expect(wrapper.find('#align-zh textarea').element.value).toBe('你好，世界！')
    expect(wrapper.findAll('.file-note')[0].text()).toContain('已读入gbk.txt（gbk）')
  })

  it('读入的中文能直接拿去中文语音识别', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await switchToZh(wrapper)
    await attachFile(txtInputs(wrapper)[0], makeTxtFile('中文剧本.txt', '你好再见'))
    await flushPromises()
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    await runButton(wrapper).trigger('click')
    await flushPromises()

    expect(recognizeStandaloneSubtitles).toHaveBeenCalledWith(
      'C:\\data\\LocalTTS\\standalone\\20261120-120000-你好.wav',
      '你好再见',
    )
    expect(wrapper.findAll('.cue-row').length).toBe(1)
  })

  it('超过2 MB的txt不读，提示换个小一点的', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const big = {
      name: 'big.txt',
      size: 3 * 1024 * 1024,
      arrayBuffer: async () => new ArrayBuffer(0),
    }
    await attachFile(txtInputs(wrapper)[0], big)
    await flushPromises()

    expect(wrapper.find('#align-zh textarea').element.value).toBe('')
    expect(wrapper.findAll('.file-note').length).toBe(0)
  })

  it('空文件不读，也不留“已读入”', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await attachFile(txtInputs(wrapper)[0], makeTxtFile('empty.txt', '   \n  '))
    await flushPromises()

    expect(wrapper.find('#align-zh textarea').element.value).toBe('')
    expect(wrapper.findAll('.file-note').length).toBe(0)
  })

  it('同一个文件可以再选一次：读完就把input.value清掉', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const zhInput = txtInputs(wrapper)[1]
    // jsdom 不允许给 file input 赋非空 value，这里用访问器记录被赋过的值。
    const sets = []
    let stored = 'C:\\fake\\中文剧本.txt'
    Object.defineProperty(zhInput.element, 'value', {
      configurable: true,
      get: () => stored,
      set: (v) => {
        sets.push(v)
        stored = v
      },
    })
    Object.defineProperty(zhInput.element, 'files', {
      value: [makeTxtFile('中文剧本.txt', '你好')],
      configurable: true,
    })
    await zhInput.trigger('change')
    await flushPromises()

    // 读完立刻清空，否则同一个文件再选一次不会触发 change
    expect(sets).toContain('')
    expect(stored).toBe('')
    expect(wrapper.find('#align-zh textarea').element.value).toBe('你好')
  })

  it('第1步空态在 .step-box里，文案和按钮都还在', async () => {
    listAdoptedVoices.mockResolvedValueOnce({ items: [] })
    const wrapper = mountPage()
    await flushPromises()
    const empty = wrapper.find('.step-box .empty-state')
    expect(empty.exists()).toBe(true)
    expect(empty.find('.muted').text()).toContain('还没有音频')
    expect(empty.findAll('button').length).toBe(1)
  })
})

// 第 3 阶段（2026-11-22）：给了日文 + 中文，后端走新管线 subtitle_align2，
// 响应带 timingSource（MFA/EST）+ 耳检清单；cue 自带文字/时间/置信度，
// 页面直接用，不再按日文分句重配中文。没日文走旧路子，界面不显示这两样。
describe('SubtitleAlignPage第3阶段：新管线形状、置信度、耳检清单', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listAdoptedVoices.mockResolvedValue({ items: ADOPTED })
  })

  const NEW_SHAPE_EST = {
    cues: [
      { start: 0, end: 1.21, text: '主人', conf: 'LINE_START' },
      { start: 1.21, end: 3.91, text: '如果喜欢一个人很多年', conf: 'SNAPPED' },
      { start: 3.91, end: 5.94, text: '一直对她温柔', conf: 'EST' },
      { start: 5.94, end: 8.02, text: '总有一天能成为恋人吗？', conf: 'SNAPPED' },
    ],
    duration: 8.02,
    timingSource: 'EST',
    srt: '1\n00:00:00,000 --> 00:00:01,210\n主人\n',
    violations: [],
    earCheck: [
      {
        cue: 3, start: 3.91, end: 5.94, text: '一直对她温柔',
        reason: 'EST boundary (proportional, no pause)', kind: 'est', rank: 1,
      },
    ],
    mfaInfo: null,
    trim: { headTrimMs: 0, fullMs: 8020 },
    mediaUrl: '/api/subtitle-align/media?x=1',
  }

  const NEW_SHAPE_MFA = {
    cues: [
      { start: 0, end: 1.21, text: '主人', conf: 'MFA' },
      { start: 1.21, end: 3.91, text: '如果喜欢一个人很多年', conf: 'MFA' },
    ],
    duration: 3.91,
    timingSource: 'MFA',
    srt: '1\n00:00:00,000 --> 00:00:01,210\n主人\n',
    violations: [],
    earCheck: [],
    mfaInfo: { usable: true },
    trim: { headTrimMs: 0, fullMs: 3910 },
    mediaUrl: '/api/subtitle-align/media?x=1',
  }

  async function analyzeWith(wrapper, response) {
    await wrapper.findAll('.audio-row')[0].trigger('click')
    await flushPromises()
    await wrapper.find('#align-zh textarea').setValue('主人如果喜欢一个人很多年一直对她温柔总有一天能成为恋人吗？')
    await wrapper.find('#align-jp textarea').setValue('ご主人は、何年もひとりの人を好きでいて、ずっと優しくしていたら、いつか恋人になれると思う？')
    analyzeStandaloneSubtitles.mockResolvedValueOnce(response)
    await runButton(wrapper).trigger('click')
    await flushPromises()
  }

  it('新管线形状：cue直接用后端给的文字/时间/置信度，LINE_START显示成SNAPPED', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await analyzeWith(wrapper, NEW_SHAPE_EST)

    const rows = wrapper.findAll('.cue-row')
    expect(rows.length).toBe(4)
    expect(rows[0].find('.cue-text input').element.value).toBe('主人')
    expect(rows[3].find('.cue-text input').element.value).toBe('总有一天能成为恋人吗？')
    expect(rows[0].findAll('.time-input input')[0].element.value).toBe('0:00.0')
    expect(rows[0].findAll('.time-input input')[1].element.value).toBe('0:01.2')
    expect(rows[3].findAll('.time-input input')[1].element.value).toBe('0:08.0')
    // 第一条是 LINE_START（修过音的 0 点），显示成 SNAPPED，不是什么都不标。
    expect(rows[0].text()).toContain('SNAPPED')
    expect(rows[0].find('.conf-chip').classes()).toContain('snapped')
    // 第三条是 EST
    expect(rows[2].text()).toContain('EST')
    expect(rows[2].find('.conf-chip').classes()).toContain('est')
  })

  it('时间来源行：EST显示“EST比例估计”，带置信度计数', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await analyzeWith(wrapper, NEW_SHAPE_EST)

    expect(wrapper.text()).toContain('时间来源：比例估计，没给MFA时间戳')
    expect(wrapper.text()).toContain('SNAPPED 3条')
    expect(wrapper.text()).toContain('EST 1条')
  })

  it('耳检清单：列出来，先听这些，原因翻成中文', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await analyzeWith(wrapper, NEW_SHAPE_EST)

    const ear = wrapper.find('.ear-block')
    expect(ear.exists()).toBe(true)
    expect(ear.text()).toContain('耳检清单，先听这1条')
    expect(ear.text()).toContain('一直对她温柔')
    expect(ear.text()).toContain('0:03.9–0:05.9')
    expect(ear.text()).toContain('边界是比例估计，没贴上真停顿')
  })

  it('MFA形状：MFA芯片和“MFA强制对齐”，耳检清单不出现', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await analyzeWith(wrapper, NEW_SHAPE_MFA)

    const rows = wrapper.findAll('.cue-row')
    expect(rows.length).toBe(2)
    expect(rows[0].find('.conf-chip').classes()).toContain('mfa')
    expect(rows[0].text()).toContain('MFA')
    expect(wrapper.text()).toContain('时间来源：MFA强制对齐')
    expect(wrapper.text()).toContain('MFA 2条')
    expect(wrapper.find('.ear-block').exists()).toBe(false)
  })

  it('切模式会清掉上一模式的结果，不把跨文字 cue 当识别结果', async () => {
    const wrapper = mountPage()
    await flushPromises()
    await analyzeWith(wrapper, NEW_SHAPE_MFA)
    expect(wrapper.findAll('.cue-row').length).toBe(2)

    await switchToZh(wrapper)
    expect(wrapper.findAll('.cue-row').length).toBe(0)
    expect(wrapper.text()).not.toContain('时间来源')
    expect(wrapper.text()).toContain('还没识别。选中文配音')
  })
})
