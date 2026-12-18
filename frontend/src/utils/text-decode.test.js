// R41：解码纯函数单测。字节全部写死，不依赖宿主 ICU 之外的任何东西，
// 也不依赖「用 TextEncoder 编码再解回来」这种自我循环的断言。
// 唯一的环境依赖是 TextDecoder 认不认 'gbk' / 'shift_jis' 这两个 legacy 标签
// （Node 22 默认 full-ICU 认；万一 CI 用了 small-ICU，这几条自动跳过而不是红）。
import { describe, it, expect }from 'vitest'
import { decodeTextWithEncoding, scoreText, tryDecode }from './text-decode.js'

const HAS_LEGACY_DECODERS = (() => {
  try {
    // eslint-disable-next-line no-new
    new TextDecoder('gbk', { fatal: true })
    // eslint-disable-next-line no-new
    new TextDecoder('shift_jis', { fatal: true })
    return true
  }catch {
    return false
  }
})()

const bytes = (...values) => new Uint8Array(values)

// 「最初」的 Shift-JIS 字节
const SJIS_MINOKORO = bytes(0x8d, 0xc5, 0x8f, 0x89)
// 「第一句」的 GBK 字节
const GBK_DI_YI_JU = bytes(0xb5, 0xda, 0xd2, 0xbb, 0xbe, 0xe4)
// 「第一句」的 UTF-8 字节
const UTF8_DI_YI_JU = new TextEncoder().encode('第一句')

// R41 真 bug 的原始文件内容（Shift-JIS 编码的日文剧本一行）。
const SJIS_REAL_LINE = bytes(
  0x8d, 0xc5, 0x8f, 0x89, 0x82, 0xcc, 0x83, 0x5a, 0x83, 0x8a, 0x83, 0x74, 0x81, 0x46, 0x8d, 0xa1,
  0x93, 0xfa, 0x82, 0xcd, 0x82, 0xa2, 0x82, 0xa2, 0x93, 0x56, 0x8b, 0x43, 0x82, 0xbe, 0x82, 0xcb,
  0x81, 0x41, 0x8a, 0x4f, 0x82, 0xc9, 0x8f, 0x6f, 0x82, 0xa9, 0x82, 0xaf, 0x82, 0xe6, 0x82, 0xa4,
  0x81, 0x42,
)
const REAL_LINE_TEXT = '最初のセリフ：今日はいい天気だね、外に出かけよう。'
// 同一个文件被错当 GBK 解出来是什么样（这就是用户看到的乱码）。
const REAL_LINE_AS_GBK_GARBAGE = '嵟弶偺僙儕僼丗崱擔偼偄偄揤婥偩偹丄奜偵弌偐偗傛偆丅'

describe('scoreText：按语言特征打分', () => {
  it('日文正文（假名多）比同一段字节的GBK乱码分数高', () => {
    expect(scoreText(REAL_LINE_TEXT)).toBeGreaterThan(scoreText(REAL_LINE_AS_GBK_GARBAGE))
  })

  it('纯中文正常文本是正分，半角片假名乱码是负分', () => {
    expect(scoreText('第一句')).toBeGreaterThan(0)
    expect(scoreText('ﾄ羲ﾃ｣ｬﾊﾀｽ逎｡')).toBeLessThan(0)
  })

  it('空/undefined返回0，不抛错', () => {
    expect(scoreText('')).toBe(0)
    expect(scoreText(undefined)).toBe(0)
  })
})

describe('tryDecode：解不动就返回null', () => {
  it('编码对得上就有文字，对不上（或字节非法）返回null', () => {
    expect(tryDecode(UTF8_DI_YI_JU, 'utf-8')).toBe('第一句')
    expect(tryDecode(GBK_DI_YI_JU, 'utf-8')).toBeNull()
  })
})

describe('decodeTextWithEncoding：UTF-8 / GBK / Shift-JIS', () => {
  it('UTF-8字节 → encoding是UTF-8', () => {
    const { text, encoding } = decodeTextWithEncoding(UTF8_DI_YI_JU)
    expect(text).toBe('第一句')
    expect(encoding).toBe('UTF-8')
  })

  it.skipIf(!HAS_LEGACY_DECODERS)('Shift-JIS字节 → 解出日文，encoding是shift_jis', () => {
    // 关键回归：GBK 解这 4 个字节不会抛错（会得到「嵟弶」），
    // 旧实现「谁先解成功算谁」就在这里把 shift_jis 挡掉了。
    const { text, encoding } = decodeTextWithEncoding(SJIS_MINOKORO)
    expect(text).toBe('最初')
    expect(encoding).toBe('shift_jis')
  })

  it.skipIf(!HAS_LEGACY_DECODERS)('GBK字节 → 解出中文，encoding是gbk', () => {
    const { text, encoding } = decodeTextWithEncoding(GBK_DI_YI_JU)
    expect(text).toBe('第一句')
    expect(encoding).toBe('gbk')
  })

  it.skipIf(!HAS_LEGACY_DECODERS)('R41真bug：整行Shift-JIS日文不会变成GBK乱码', () => {
    const { text, encoding } = decodeTextWithEncoding(SJIS_REAL_LINE)
    expect(text).toBe(REAL_LINE_TEXT)
    expect(encoding).toBe('shift_jis')
    // 反向确认：被 GBK 蒙出来的那串绝对不是我们返回的东西
    expect(text).not.toBe(REAL_LINE_AS_GBK_GARBAGE)
  })

  it('两种legacy都解不动时退回UTF-8宽松解码，encoding标明“宽松”', () => {
    // 0xFF / 0xFE 在任何 legacy 编码里都不是合法的双字节起始组合。
    const { encoding, text } = decodeTextWithEncoding(bytes(0xff, 0xfe, 0xff))
    expect(encoding).toBe('UTF-8（宽松）')
    expect(typeof text).toBe('string')
  })
})
