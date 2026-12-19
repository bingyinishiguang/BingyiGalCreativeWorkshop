import { describe, expect, it }from 'vitest'
import {
  addCue,
  buildRowCues,
  clampCues,
  classifyBoundary,
  deleteCue,
  formatSrt,
  formatTime,
  formatTimecode,
  hasJapanese,
  makeContiguous,
  mergeCueWithNext,
  pairCuesWithChinese,
  parseSrt,
  parseTimeToMs,
  sortCues,
  splitChineseClauses,
  splitCueAt,
  splitTextToCount,
}from './subtitle.js'

// 丛雨那句的真实 analyze 输出（修过音的 wav 上从 0 计时，见 draft-test 实验记录）。
const CONGYU_ANALYZE = {
  jpCues: [
    { start: 0, end: 1.07, text: 'ご主人は、' },
    { start: 1.18, end: 3.79, text: '何年もひとりの人を好きでいて、' },
    { start: 3.89, end: 5.68, text: 'ずっと優しくしていたら、' },
    { start: 5.89, end: 8.02, text: 'いつか恋人になれると思う？' },
  ],
  segmentSpans: [[0, 0.9], [1.21, 3.58], [3.91, 5.54], [5.94, 8.02]],
  finePauses: [[0.9, 1.21], [3.58, 3.91], [5.54, 5.94]],
  duration: 8.04,
  trim: { headTrimMs: 1000, trimmedMs: 8040, fullMs: 9107 },
}
const CONGYU_ZH = '主人，如果喜欢一个人很多年，一直对她温柔，总有一天能成为恋人吗？'

// 妃爱信件第 1 行（alignment.json v2 表）：4 条 cue，边界与 v2 一致。
// segmentSpans / finePauses 是行内相对时间（fine_segments.json 的停顿减去行头 0.34 秒）。
const LETTER_LINE1 = {
  jpCues: [
    { start: 0, end: 0.407, text: 'オーニー、' },
    { start: 0.407, end: 3.67, text: 'この手紙は、ずっと考えてきた。' },
    { start: 3.67, end: 5.33, text: '消しては書いて、' },
    { start: 5.33, end: 6.54, text: '書いては消して。' },
  ],
  segmentSpans: [[0, 3.34], [3.67, 6.54]],
  finePauses: [[0.86, 1.08], [2.21, 2.48], [3.34, 3.67], [3.82, 4.08], [5.17, 5.33]],
  duration: 6.54,
  trim: { headTrimMs: 340, trimmedMs: 6540, fullMs: 6880 },
}
const LETTER_LINE1_ZH = '欧尼，这封信我想了很久，删了又写，写了又删。'

const V6_SRT = `1
00:00:00,000 --> 00:00:01,210
主人，

2
00:00:01,210 --> 00:00:03,910
如果喜欢一个人很多年，

3
00:00:03,910 --> 00:00:05,940
一直对她温柔，

4
00:00:05,940 --> 00:00:08,030
总有一天能成为恋人吗？
`

describe('buildRowCues（丛雨标准答案）', () => {
  it('4条cue的时间与文字一个字不差，边界取下一段语音的开口', () => {
    const out = buildRowCues(CONGYU_ANALYZE, CONGYU_ZH)
    expect(out.mismatch).toBe(false)
    expect(out.trimmedMs).toBe(8040)
    expect(out.headTrimMs).toBe(1000)
    expect(out.cues).toEqual([
      { startMs: 0, endMs: 1210, text: '主人，', jp: 'ご主人は、', conf: 'SNAPPED' },
      { startMs: 1210, endMs: 3910, text: '如果喜欢一个人很多年，', jp: '何年もひとりの人を好きでいて、', conf: 'SNAPPED' },
      { startMs: 3910, endMs: 5940, text: '一直对她温柔，', jp: 'ずっと優しくしていたら、', conf: 'SNAPPED' },
      { startMs: 5940, endMs: 8040, text: '总有一天能成为恋人吗？', jp: 'いつか恋人になれると思う？', conf: 'SNAPPED' },
    ])
  })

  it('首尾两条一定是SNAPPED，中间边界贴上真停顿才标SNAPPED', () => {
    expect(classifyBoundary(1210, [[900, 1210]])).toBe('SNAPPED')
    expect(classifyBoundary(1210 + 250, [[900, 1210]])).toBe('SNAPPED')
    expect(classifyBoundary(1210 + 251, [[900, 1210]])).toBe('EST')
    expect(classifyBoundary(2000, [[900, 1210]])).toBe('EST')
  })
})

describe('buildRowCues（妃爱信件第1行v2表）', () => {
  it('文字与可信度对上v2：首尾SNAPPED，第二条EST', () => {
    const out = buildRowCues(LETTER_LINE1, LETTER_LINE1_ZH)
    expect(out.mismatch).toBe(false)
    expect(out.cues.map((c) => c.text)).toEqual(['欧尼，', '这封信我想了很久，', '删了又写，', '写了又删。'])
    expect(out.cues.map((c) => c.conf)).toEqual(['SNAPPED', 'EST', 'SNAPPED', 'SNAPPED'])
    expect(out.cues.map((c) => [c.startMs, c.endMs])).toEqual([
      [0, 407], [407, 3670], [3670, 5330], [5330, 6540],
    ])
  })
})

describe('中文配对', () => {
  it('句数一样就一一对应，不因为短就合并（"主人，"不能并进下一句）', () => {
    const jp = [{ start: 0, end: 1 }, { start: 1, end: 2 }, { start: 2, end: 3 }, { start: 3, end: 4 }]
    const { texts, mismatch } = pairCuesWithChinese(jp, CONGYU_ZH)
    expect(mismatch).toBe(false)
    expect(texts).toEqual(['主人，', '如果喜欢一个人很多年，', '一直对她温柔，', '总有一天能成为恋人吗？'])
  })

  it('句数对不上就按比例切，打mismatch，不丢字', () => {
    const jp = [{ start: 0, end: 1 }, { start: 1, end: 2 }, { start: 2, end: 3 }, { start: 3, end: 4 }]
    const zh = '主人如果喜欢一个人很多年，一直对她温柔，总有一天能成为恋人吗？'
    const { texts, mismatch } = pairCuesWithChinese(jp, zh)
    expect(mismatch).toBe(true)
    expect(texts).toHaveLength(4)
    expect(texts.join('')).toBe(zh)
  })

  it('splitTextToCount：句多并短句，句少劈长句', () => {
    expect(splitTextToCount('甲，乙，丙，丁，戊。', 3)).toHaveLength(3)
    expect(splitTextToCount('甲乙丙丁戊己庚辛。', 2)).toHaveLength(2)
    expect(splitTextToCount('甲乙丙丁戊己庚辛。', 2).join('')).toBe('甲乙丙丁戊己庚辛。')
  })

  it('splitChineseClauses：标点留在句尾，没标点是一整句', () => {
    expect(splitChineseClauses('主人，如果喜欢一个人很多年，')).toEqual(['主人，', '如果喜欢一个人很多年，'])
    expect(splitChineseClauses('没有标点的一句')).toEqual(['没有标点的一句'])
    expect(splitChineseClauses('')).toEqual([])
  })

  it('hasJapanese只认假名', () => {
    expect(hasJapanese('ご主人は、')).toBe(true)
    expect(hasJapanese('主人，')).toBe(false)
  })
})

describe('makeContiguous', () => {
  it('段数和cue数一样时边界取下一段开口，否则取下一条的开始', () => {
    const cues = [
      { startMs: 0, endMs: 1070, text: 'a' },
      { startMs: 1180, endMs: 3790, text: 'b' },
    ]
    makeContiguous(cues, 4000, [[0, 900], [1210, 3580]])
    expect(cues).toEqual([
      { startMs: 0, endMs: 1210, text: 'a' },
      { startMs: 1210, endMs: 4000, text: 'b' },
    ])
    const cues2 = [
      { startMs: 10, endMs: 1000, text: 'a' },
      { startMs: 1200, endMs: 2000, text: 'b' },
    ]
    makeContiguous(cues2, 2500, [[0, 900]])
    expect(cues2[0]).toEqual({ startMs: 0, endMs: 1200, text: 'a' })
    expect(cues2[1].endMs).toBe(2500)
  })

  it('空列表不报错', () => {
    expect(makeContiguous([], 1000, [])).toEqual([])
  })
})

describe('cue编辑', () => {
  const base = () => [
    { startMs: 0, endMs: 1210, text: '主人，', jp: 'ご主人は、', conf: 'SNAPPED' },
    { startMs: 1210, endMs: 3910, text: '如果喜欢一个人很多年，', jp: '何年もひとりの人を好きでいて、', conf: 'SNAPPED' },
    { startMs: 3910, endMs: 5940, text: '一直对她温柔，', jp: 'ずっと優しくしていたら、', conf: 'EST' },
  ]

  it('splitCueAt：前半留conf，后半标EST，文字按时间比例分', () => {
    const out = splitCueAt(base(), 1, 2000)
    expect(out).toHaveLength(4)
    expect(out[1]).toMatchObject({ startMs: 1210, endMs: 2000, conf: 'SNAPPED' })
    expect(out[2]).toMatchObject({ startMs: 2000, endMs: 3910, conf: 'EST' })
    expect(out[1].text + out[2].text).toBe('如果喜欢一个人很多年，')
  })

  it('splitCueAt：在边界上拆返回null', () => {
    expect(splitCueAt(base(), 1, 1210)).toBeNull()
    expect(splitCueAt(base(), 1, 3910)).toBeNull()
  })

  it('mergeCueWithNext：文字连上，conf留第一条的', () => {
    const out = mergeCueWithNext(base(), 1)
    expect(out).toHaveLength(2)
    expect(out[1]).toMatchObject({
      startMs: 1210, endMs: 5940,
      text: '如果喜欢一个人很多年，一直对她温柔，',
      conf: 'SNAPPED',
    })
    expect(mergeCueWithNext(base(), 2)).toBeNull()
  })

  it('addCue：在播放头处加1秒空cue，原有字幕让位', () => {
    const out = addCue(base(), 2000, 8000)
    expect(out).toHaveLength(4)
    const added = out.find((c) => c.text === '')
    expect(added).toMatchObject({ startMs: 2000, endMs: 3000, conf: 'EST' })
    expect(out[1].endMs).toBe(2000)
    expect(addCue(base(), 8000, 8000)).toBeNull()
  })

  it('deleteCue：删掉一条，其余不动', () => {
    const out = deleteCue(base(), 0)
    expect(out).toHaveLength(2)
    expect(out[0].text).toBe('如果喜欢一个人很多年，')
    expect(deleteCue(base(), 5)).toBeNull()
  })

  it('clampCues：时间不出界，结束晚于开始', () => {
    const out = clampCues([
      { startMs: -50, endMs: 9000, text: 'a' },
      { startMs: 5000, endMs: 5000, text: 'b' },
    ], 8000)
    expect(out[0]).toMatchObject({ startMs: 0, endMs: 8000 })
    expect(out[1].endMs).toBeGreaterThan(out[1].startMs)
  })

  it('sortCues按开始时间排', () => {
    const out = sortCues([
      { startMs: 3000, endMs: 4000, text: 'b' },
      { startMs: 0, endMs: 1000, text: 'a' },
    ])
    expect(out.map((c) => c.text)).toEqual(['a', 'b'])
  })
})

describe('SRT', () => {
  it('parseSrt：真实v6文件解析出4条，时间与文字都对', () => {
    const { cues, error } = parseSrt(V6_SRT)
    expect(error).toBeUndefined()
    expect(cues).toEqual([
      { startMs: 0, endMs: 1210, text: '主人，' },
      { startMs: 1210, endMs: 3910, text: '如果喜欢一个人很多年，' },
      { startMs: 3910, endMs: 5940, text: '一直对她温柔，' },
      { startMs: 5940, endMs: 8030, text: '总有一天能成为恋人吗？' },
    ])
  })

  it('parseSrt：序号行可有可无，毫秒分隔符 . 也认，多行文字拼一句', () => {
    const { cues } = parseSrt('00:00:01.000 --> 00:00:02.500\n第一行\n第二行\n')
    expect(cues).toEqual([{ startMs: 1000, endMs: 2500, text: '第一行第二行' }])
  })

  it('parseSrt：时间格式不对返回中文错误', () => {
    const { error } = parseSrt('1\n01:02 --> 03:04\n你好\n')
    expect(error).toMatch(/时间格式不对/)
  })

  it('formatSrt：v6解析完再导出，一字不差', () => {
    const { cues } = parseSrt(V6_SRT)
    expect(formatSrt(cues)).toBe(V6_SRT)
  })

  it('formatSrt：空列表导出空串', () => {
    expect(formatSrt([])).toBe('')
  })

  // 第 3 阶段（2026-11-22）：新管线出的 丛雨 4 条 cue（句尾 。/， 已去掉），
  // 页面导出（formatSrt）就是后端 srt 的逐字复现——导出的是用户看到的 cue，
  // 没改过就和后端给的 SRT 一字不差。
  it('formatSrt：新管线 丛雨4条导出就是标准答案SRT', () => {
    const cues = [
      { startMs: 0, endMs: 1210, text: '主人' },
      { startMs: 1210, endMs: 3910, text: '如果喜欢一个人很多年' },
      { startMs: 3910, endMs: 5940, text: '一直对她温柔' },
      { startMs: 5940, endMs: 8020, text: '总有一天能成为恋人吗？' },
    ]
    expect(formatSrt(cues)).toBe(
      '1\n00:00:00,000 --> 00:00:01,210\n主人\n\n'
      + '2\n00:00:01,210 --> 00:00:03,910\n如果喜欢一个人很多年\n\n'
      + '3\n00:00:03,910 --> 00:00:05,940\n一直对她温柔\n\n'
      + '4\n00:00:05,940 --> 00:00:08,020\n总有一天能成为恋人吗？\n',
    )
  })
})

describe('时间格式', () => {
  it('formatTimecode', () => {
    expect(formatTimecode(0)).toBe('00:00:00,000')
    expect(formatTimecode(3723456)).toBe('01:02:03,456')
  })

  it('formatTime', () => {
    expect(formatTime(0)).toBe('0:00.0')
    expect(formatTime(1210)).toBe('0:01.2')
    expect(formatTime(65300)).toBe('1:05.3')
  })

  it('parseTimeToMs', () => {
    expect(parseTimeToMs('1:23.4')).toBe(83400)
    expect(parseTimeToMs('83.4')).toBe(83400)
    expect(parseTimeToMs('1:23')).toBe(83000)
    expect(parseTimeToMs('1:23,456')).toBe(83456)
    expect(parseTimeToMs('不是时间')).toBeNull()
    expect(parseTimeToMs('')).toBeNull()
  })
})
