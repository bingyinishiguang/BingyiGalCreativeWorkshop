import { describe, expect, it }from 'vitest'
import {
  BATCH_LIMIT,
  batchIsDone,
  batchProgressPercent,
  batchQueueAdd,
  batchQueueFromStorage,
  batchQueueRemove,
  batchResultText,
  bodiesOf,
  cascadeSelection,
  charactersOf,
  exportFileName,
  facesOf,
  filterFaces,
  gamesOf,
  isSelectionComplete,
}from './sprite.js'

const catalog = {
  测试作品: {
    characters: {
      测试角色: {
        bodies: {
          'pose1｜制服｜动作01': ['笑脸', '害羞'],
          'pose2｜便服｜动作02': ['笑脸'],
        },
        bodyCategories: {
          'pose1｜制服｜动作01': 'normal',
          'pose2｜便服｜动作02': 'normal',
        },
        isolatedBodies: [],
      },
      另一角色: {
        bodies: { 'poseA｜制服': ['平静'] },
        bodyCategories: { 'poseA｜制服': 'normal' },
        isolatedBodies: [],
      },
    },
  },
  空作品: { characters: {} },
}

describe('目录级联', () => {
  it('games / characters / bodies / faces逐级取', () => {
    expect(gamesOf(catalog)).toEqual(['测试作品', '空作品'])
    expect(charactersOf(catalog, '测试作品')).toEqual(['测试角色', '另一角色'])
    expect(bodiesOf(catalog, '测试作品', '测试角色')).toEqual(['pose1｜制服｜动作01', 'pose2｜便服｜动作02'])
    expect(facesOf(catalog, '测试作品', '测试角色', 'pose1｜制服｜动作01')).toEqual(['笑脸', '害羞'])
  })

  it('不存在的层级回空数组，不抛错', () => {
    expect(charactersOf(catalog, '没有这个作品')).toEqual([])
    expect(bodiesOf(null, '测试作品', '测试角色')).toEqual([])
    expect(facesOf(catalog, '测试作品', '测试角色', '没有这个姿势')).toEqual([])
  })

  it('cascadeSelection：全合法就原样保留', () => {
    const selection = { game: '测试作品', character: '测试角色', body: 'pose2｜便服｜动作02', face: '笑脸' }
    expect(cascadeSelection(catalog, selection)).toEqual(selection)
  })

  it('cascadeSelection：上一级变了，下一级不合法就取第一个', () => {
    expect(cascadeSelection(catalog, { game: '测试作品', character: '不存在', body: 'x', face: 'y' }))
      .toEqual({ game: '测试作品', character: '测试角色', body: 'pose1｜制服｜动作01', face: '笑脸' })
    expect(cascadeSelection(catalog, { game: '测试作品', character: '测试角色', body: 'pose2｜便服｜动作02', face: '害羞' }))
      .toEqual({ game: '测试作品', character: '测试角色', body: 'pose2｜便服｜动作02', face: '笑脸' })
  })

  it('cascadeSelection：空目录全回空串', () => {
    expect(cascadeSelection({}, { game: '', character: '', body: '', face: '' }))
      .toEqual({ game: '', character: '', body: '', face: '' })
    expect(cascadeSelection(null, {})).toEqual({ game: '', character: '', body: '', face: '' })
  })

  it('isSelectionComplete：四项齐了才算完', () => {
    expect(isSelectionComplete({ game: 'a', character: 'b', body: 'c', face: 'd' })).toBe(true)
    expect(isSelectionComplete({ game: 'a', character: 'b', body: 'c', face: '' })).toBe(false)
    expect(isSelectionComplete({})).toBe(false)
  })
})

describe('filterFaces', () => {
  it('空关键词回全部', () => {
    expect(filterFaces(['笑脸', '害羞', '平静'], '')).toEqual(['笑脸', '害羞', '平静'])
  })

  it('按子串筛，忽略大小写、前后空格', () => {
    expect(filterFaces(['笑脸', '害羞', '微笑'], '笑')).toEqual(['笑脸', '微笑'])
    expect(filterFaces(['Smile', 'Angry'], 'smile')).toEqual(['Smile'])
  })

  it('没有匹配回空数组', () => {
    expect(filterFaces(['笑脸'], '哭')).toEqual([])
  })
})

describe('批量队列', () => {
  const base = { game: '测试作品', character: '测试角色', body: 'pose1｜制服｜动作01' }

  it('加入勾选的表情，返回加了几张', () => {
    const { queue, added } = batchQueueAdd([], base, ['笑脸', '害羞'])
    expect(added).toBe(2)
    expect(queue).toEqual([
      { ...base, face: '笑脸' },
      { ...base, face: '害羞' },
    ])
  })

  it('重复组合只加一次', () => {
    const first = batchQueueAdd([], base, ['笑脸'])
    const second = batchQueueAdd(first.queue, base, ['笑脸', '害羞'])
    expect(second.added).toBe(1)
    expect(second.queue).toHaveLength(2)
  })

  it('500张上限：满了就停', () => {
    const full = Array.from({ length: BATCH_LIMIT }, (_, i) => ({ ...base, face: `表情${i}` }))
    const { queue, added } = batchQueueAdd(full, base, ['再来一张'])
    expect(added).toBe(0)
    expect(queue).toHaveLength(BATCH_LIMIT)
  })

  it('按下标移除一行', () => {
    const { queue } = batchQueueAdd([], base, ['笑脸', '害羞'])
    expect(batchQueueRemove(queue, 0)).toEqual([{ ...base, face: '害羞' }])
    expect(batchQueueRemove(queue, 5)).toHaveLength(2)
  })

  it('从sessionStorage恢复：坏JSON / 非数组都回空队列', () => {
    expect(batchQueueFromStorage('[{"game":"a"}]')).toEqual([{ game: 'a' }])
    expect(batchQueueFromStorage('不是JSON')).toEqual([])
    expect(batchQueueFromStorage('{"a":1}')).toEqual([])
    expect(batchQueueFromStorage(null)).toEqual([])
  })
})

describe('批量进度', () => {
  it('百分比按completed / total算，上限100', () => {
    expect(batchProgressPercent({ total: 4, completed: 1 })).toBe(25)
    expect(batchProgressPercent({ total: 3, completed: 3 })).toBe(100)
    expect(batchProgressPercent({ total: 3, completed: 9 })).toBe(100)
    expect(batchProgressPercent({ total: 0, completed: 0 })).toBe(0)
    expect(batchProgressPercent(null)).toBe(0)
  })

  it('finished / failed算做完，running不算', () => {
    expect(batchIsDone({ state: 'finished' })).toBe(true)
    expect(batchIsDone({ state: 'failed' })).toBe(true)
    expect(batchIsDone({ state: 'running' })).toBe(false)
    expect(batchIsDone(null)).toBe(false)
  })

  it('完成文案：成功数 + 失败数', () => {
    expect(batchResultText({ state: 'finished', total: 5, succeeded: 4 })).toBe('批量合成完成：成功4张，失败1张')
    expect(batchResultText({ state: 'finished', total: 2, succeeded: 2 })).toBe('批量合成完成：成功2张')
    expect(batchResultText({ state: 'failed', errors: ['第1张炸了'] })).toBe('批量合成失败：第1张炸了')
    expect(batchResultText({ state: 'failed', errors: [] })).toBe('批量合成失败：未知原因')
    expect(batchResultText({ state: 'running' })).toBe('')
  })
})

describe('exportFileName', () => {
  it('角色_表情.png', () => {
    expect(exportFileName('测试角色', '笑脸')).toBe('测试角色_笑脸.png')
  })

  it('非法字符换成下划线', () => {
    expect(exportFileName('角色/名', '笑脸:1')).toBe('角色_名_笑脸_1.png')
  })
})
