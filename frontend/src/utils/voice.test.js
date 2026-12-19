import { describe, it, expect }from 'vitest'
import {
  TOKEN_MS,
  durationMsToTokens,
  findVoiceByName,
  formatDuration,
  formatStamp,
  lineStatus,
  missingRows,
  wholeTextFromRows,
}from './voice.js'

describe('时长/token换算（v4：40ms/token）', () => {
  it('9.04s = 226 token（CapCut实测过的那句）', () => {
    expect(durationMsToTokens(9040)).toBe(226)
  })
  it('空/零时长是0 token', () => {
    expect(durationMsToTokens(0)).toBe(0)
    expect(durationMsToTokens(null)).toBe(0)
  })
  it('TOKEN_MS是40', () => {
    expect(TOKEN_MS).toBe(40)
  })
})

describe('formatDuration', () => {
  it('60秒以下显示xx.xx s', () => {
    expect(formatDuration(9.04)).toBe('9.04s')
    expect(formatDuration(0)).toBe('0.00s')
  })
  it('60秒以上显示m:ss', () => {
    expect(formatDuration(83)).toBe('1:23')
    expect(formatDuration(175.27)).toBe('2:55')
  })
})

describe('formatStamp', () => {
  it('UTC ISO 转本地 YYYY-MM-DD HH:mm', () => {
    const local = new Date(2026, 0, 2, 3, 4)
    expect(formatStamp(local.toISOString())).toBe('2026-01-02 03:04')
  })
  it('空值或坏值不显示', () => {
    expect(formatStamp('')).toBe('')
    expect(formatStamp('not-a-date')).toBe('')
  })
})

describe('lineStatus', () => {
  it('没有wav就是todo', () => {
    expect(lineStatus(undefined, '你好')).toBe('todo')
    expect(lineStatus({}, '你好')).toBe('todo')
    expect(lineStatus({ wav: '' }, '你好')).toBe('todo')
  })
  it('有wav且文字没变就是done', () => {
    expect(lineStatus({ wav: 'abc', text: '你好' }, '你好')).toBe('done')
  })
  it('有wav但台词改过了就是stale', () => {
    expect(lineStatus({ wav: 'abc', text: '你好' }, '你好呀')).toBe('stale')
  })
  it('没存过文字的旧行不算stale', () => {
    expect(lineStatus({ wav: 'abc' }, '你好')).toBe('done')
  })
})

describe('missingRows', () => {
  const rows = [
    { id: 'a', text: '一' },
    { id: 'b', text: '二' },
    { id: 'c', text: '三' },
  ]
  it('缺的行都算上：没生成的 + 台词改过的', () => {
    const lines = {
      a: { wav: 't1', text: '一' },
      b: { wav: 't2', text: '二改' },
    }
    expect(missingRows(rows, lines).map((r) => r.id)).toEqual(['b', 'c'])
  })
  it('空项目没有缺失行', () => {
    expect(missingRows([], {})).toEqual([])
  })
})

describe('wholeTextFromRows', () => {
  it('台词行按行拼回文案，空行跳过', () => {
    expect(
      wholeTextFromRows([{ text: '第一段' }, { text: '' }, { text: '第二段' }]),
    ).toBe('第一段\n第二段')
    expect(wholeTextFromRows([])).toBe('')
  })
})

describe('findVoiceByName', () => {
  const voices = [
    { id: 'v1', name: '丛雨' },
    { id: 'v2', name: '天音' },
  ]
  it('角色名和音色名一样就配上', () => {
    expect(findVoiceByName('丛雨', voices)).toEqual({ id: 'v1', name: '丛雨' })
  })
  it('名字对不上就返回undefined，留空让用户选', () => {
    expect(findVoiceByName('七海', voices)).toBeUndefined()
    expect(findVoiceByName('', voices)).toBeUndefined()
    expect(findVoiceByName('丛雨', [])).toBeUndefined()
  })
})
