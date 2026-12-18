import { describe, it, expect }from 'vitest'
import { applyAiPicks, applyBeats, buildArrangeUnits, reasonFor, releaseAiPick, slotText, targetOf }from './emojiArrange.js'

const rowSlots = (row) => {
  if (Array.isArray(row.memeSlots) && row.memeSlots.length) return row.memeSlots
  return row.imageId ? [{ imageId: row.imageId, start: 0, end: Number(row.duration) || 0 }] : []
}

function story() {
  return [
    { id: 'r0', text: '你好呀', cues: [{ start: 0, end: 1, text: '你好呀' }], imageId: '', memeSlots: [] },
    { id: 'r1', text: '', cues: [], imageId: '', memeSlots: [] },
    {
      id: 'r2', text: '今天也要加油哦',
      cues: [{ start: 0, end: 1, text: '今天也要' }, { start: 1, end: 2, text: '加油哦' }],
      imageId: '手动选的', memeSlots: [
        { imageId: '手动选的', start: 0, end: 1 },
        { imageId: '旧的AI图', aiPick: '旧的AI图', aiReason: '旧理由', start: 1, end: 2 },
      ],
    },
  ]
}

describe('emojiArrange：挑哪些格交给AI', () => {
  it('空格和AI排过的格交给AI，手动选的不动，没台词的不交', () => {
    const rows = story()
    const units = buildArrangeUnits(rows, rowSlots)
    expect(units.map((unit) => unit.id)).toEqual(['0:-1', '2:1'])
    expect(units[1]).toMatchObject({ rowIndex: 2, slotIndex: 1, text: '加油哦' })
  })

  it('整段一张时取整段台词，多张时只取落在这一格里的字幕', () => {
    const rows = story()
    expect(slotText(rows[0], { start: 0, end: 2 })).toBe('你好呀')
    expect(slotText(rows[2], { start: 0.5, end: 1.5 })).toBe('今天也要加油哦')
    expect(slotText(rows[2], { start: 9, end: 10 })).toBe('今天也要加油哦')
  })
})

describe('emojiArrange：按内容分镜', () => {
  it('按模型给的句号重建槽位，切点落在字幕换句处', () => {
    const rows = story()
    rows[2].duration = 2
    rows[2].imageId = ''
    rows[2].memeSlots = [{ imageId: '', aiPick: '', start: 0, end: 1 },
      { imageId: '', aiPick: '', start: 1, end: 2 }]
    const result = applyBeats(rows, [{ id: 'r2', after: [1] }])
    expect(result.slots).toBe(2)
    const slots = rows[2].memeSlots
    expect(slots).toHaveLength(2)
    expect(slots[0]).toMatchObject({ start: 0, end: 1, imageId: '' })
    expect(slots[1]).toMatchObject({ start: 1, end: 2 })
  })

  it('手动锁过图的段不动，坏句号和只有一句的段都跳过', () => {
    const rows = story()
    rows[2].duration = 2
    rows[2].memeSlots[0] = { imageId: '手动选的', aiPick: '', start: 0, end: 1 }
    expect(applyBeats(rows, [{ id: 'r2', after: [1] }]).slots).toBe(0)
    expect(rows[2].memeSlots).toHaveLength(2)
    const single = story()[0]
    single.duration = 1
    expect(applyBeats([single], [{ id: 'r0', after: [1] }]).slots).toBe(0)
    expect(applyBeats(rows, [{ id: 'r2', after: [0, 9, 'x'] }]).slots).toBe(0)
  })

  it('没有分镜结果时什么都不改', () => {
    const rows = story()
    expect(applyBeats(rows, []).slots).toBe(0)
    expect(applyBeats(rows, null).slots).toBe(0)
  })
})

describe('emojiArrange：把AI结果写回段落', () => {
  it('写回整段一张和多张的格子，记下 aiPick 和理由', () => {
    const rows = story()
    const applied = applyAiPicks(rows, [
      { id: '0:-1', imageId: '带字的问号', reason: '在打招呼' },
      { id: '2:1', imageId: '加油的图', reason: '台词在鼓劲' },
    ])
    expect(applied).toBe(2)
    expect(rows[0]).toMatchObject({ imageId: '带字的问号', aiPick: '带字的问号', aiReason: '在打招呼' })
    expect(rows[2].memeSlots[1]).toMatchObject({ imageId: '加油的图', aiPick: '加油的图', aiReason: '台词在鼓劲' })
    expect(rows[2].memeSlots[0]).toMatchObject({ imageId: '手动选的' })
    expect(rows[2].memeSlots[0].aiPick).toBeUndefined()
  })

  it('排到第一格时整段的 imageId 跟着走，排除项和坏 id 跳过', () => {
    const rows = story()
    rows[2].memeSlots[0] = { imageId: '', aiPick: '', start: 0, end: 1 }
    const applied = applyAiPicks(rows, [
      { id: '2:0', imageId: '新的首图', reason: '开头' },
      { id: '0:-1', imageId: '不要这张', reason: '被排除' },
      { id: '9:-1', imageId: '不存在的段', reason: '' },
    ], { '0:-1': ['不要这张'] })
    expect(applied).toBe(1)
    expect(rows[2].imageId).toBe('新的首图')
    expect(rows[0].imageId).toBe('')
    expect(targetOf(rows, 'x')).toBeNull()
    expect(targetOf(rows, '2:7')).toBeNull()
  })

  it('手动选图后这一格交还给人管，并报出被换掉的那张', () => {
    const rows = story()
    expect(releaseAiPick(rows, '2:1')).toBe('旧的AI图')
    expect(rows[2].memeSlots[1]).toMatchObject({ imageId: '旧的AI图', aiPick: '', aiReason: '' })
    expect(releaseAiPick(rows, '2:0')).toBe('')
  })

  it('只有当前这张还是AI选的，才给出理由', () => {
    const rows = story()
    expect(reasonFor(rows, 2, 1)).toBe('旧理由')
    expect(reasonFor(rows, 2, 0)).toBe('')
    expect(reasonFor(rows, 0, 0)).toBe('')
    expect(reasonFor(rows, 7, 0)).toBe('')
  })
})
