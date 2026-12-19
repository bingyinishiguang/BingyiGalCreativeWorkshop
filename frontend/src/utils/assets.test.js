import { describe, expect, it }from 'vitest'
import {
  ASSET_TABS,
  BACKGROUND_GAMES,
  TAB_KIND,
  classifyDiscoverRoots,
  deriveLinkFields,
  emptyText,
  filterItems,
  isBackgroundGame,
  libraryCardLabel,
  noMatchText,
  parseSpriteFilename,
}from './assets.js'

describe('ASSET_TABS', () => {
  it('5个tab：立绘 / 背景 / 表情包 / BGM / 音效，顺序固定', () => {
    expect(ASSET_TABS.map((t) => t.id)).toEqual(['sprite', 'background', 'emoji', 'bgm', 'sfx'])
    expect(ASSET_TABS.map((t) => t.label)).toEqual(['立绘', '背景', '表情包', 'BGM', '音效'])
  })

  it('背景 / BGM / 音效走forge-assets的kind，立绘不走这里', () => {
    expect(TAB_KIND).toEqual({ background: 'background', bgm: 'bgm', sfx: 'sfx' })
    expect(TAB_KIND.sprite).toBeUndefined()
  })
})

describe('filterItems', () => {
  const items = [
    { name: 'BG-01_教室', group: '教室', tags: ['白天'] },
    { name: '测试音', group: '音乐', displayName: '测试音.wav' },
    { name: 'rain', group: '天气' },
  ]

  it('空查询返回原列表', () => {
    expect(filterItems(items, '')).toEqual(items)
    expect(filterItems(items, '   ')).toEqual(items)
  })

  it('按名字 / 显示名 / 分组 / 标签命中，不区分大小写', () => {
    expect(filterItems(items, '教室').map((i) => i.name)).toEqual(['BG-01_教室'])
    expect(filterItems(items, '测试音.wav')).toHaveLength(1)
    expect(filterItems(items, '白天')).toHaveLength(1)
    expect(filterItems(items, 'RAIN')).toHaveLength(1)
  })

  it('搜不到返回空表，不抛错', () => {
    expect(filterItems(items, '不存在的词')).toEqual([])
    expect(filterItems(null, 'x')).toEqual([])
  })
})

describe('parseSpriteFilename', () => {
  it('角色_组_表情：去前缀，组和表情分开', () => {
    expect(parseSpriteFilename('丛雨_姿势A_微笑.png')).toEqual({ group: '姿势A', expression: '微笑' })
  })

  it('尾部的变体后缀剥掉（数字、字母+数字、带h的）', () => {
    expect(parseSpriteFilename('白羽_侧身_011101_001.png')).toEqual({ group: '侧身', expression: '011101' })
    expect(parseSpriteFilename('白羽_侧身_011101_a123h.png')).toEqual({ group: '侧身', expression: '011101' })
  })

  it('组名里带下划线时整段保留', () => {
    expect(parseSpriteFilename('丛雨_姿势_A_微笑.png')).toEqual({ group: '姿势_A', expression: '微笑' })
  })

  it('没有下划线 / 只有两段时解析不出', () => {
    expect(parseSpriteFilename('单张.png')).toBeNull()
    expect(parseSpriteFilename('角色_微笑.png')).toBeNull()
  })
})

describe('classifyDiscoverRoots', () => {
  it('按尾文件夹认立绘根 / 背景根 / 道具根', () => {
    expect(
      classifyDiscoverRoots([
        'F:\\Assets\\人物立绘\\Galgame角色',
        'F:\\Assets\\通用素材\\背景',
        'F:\\Assets\\通用素材\\道具',
      ]),
    ).toEqual({
      spriteRoot: 'F:\\Assets\\人物立绘\\Galgame角色',
      backgroundRoot: 'F:\\Assets\\通用素材\\背景',
      propRoot: 'F:\\Assets\\通用素材\\道具',
    })
  })

  it('认不出的根留空', () => {
    expect(classifyDiscoverRoots(['D:\\别的\\地方'])).toEqual({
      spriteRoot: '',
      backgroundRoot: '',
      propRoot: '',
    })
  })
})

describe('deriveLinkFields', () => {
  const roots = {
    spriteRoot: 'F:\\Assets\\人物立绘\\Galgame角色',
    backgroundRoot: 'F:\\Assets\\通用素材\\背景',
    propRoot: 'F:\\Assets\\通用素材\\道具',
  }

  it('立绘根下：作品/角色按目录，组/表情按文件名', () => {
    expect(
      deriveLinkFields(
        'F:\\Assets\\人物立绘\\Galgame角色\\千恋万花\\丛雨\\丛雨_姿势A_微笑.png',
        roots,
      ),
    ).toEqual({ game: '千恋万花', character: '丛雨', body: '姿势A', face: '微笑' })
  })

  it('立绘文件名解析不出时body=manual、face=文件主名', () => {
    expect(
      deriveLinkFields('F:\\Assets\\人物立绘\\Galgame角色\\千恋万花\\丛雨\\随便一张.png', roots),
    ).toEqual({ game: '千恋万花', character: '丛雨', body: 'manual', face: '随便一张' })
  })

  it('背景/道具根下：伪作品名 + 所在文件夹当角色', () => {
    expect(deriveLinkFields('F:\\Assets\\通用素材\\背景\\教室\\教室_白天.png', roots)).toEqual({
      game: '背景',
      character: '教室',
      body: 'manual',
      face: '教室_白天',
    })
    expect(deriveLinkFields('F:\\Assets\\通用素材\\道具\\小物\\雨伞.png', roots)).toEqual({
      game: '道具',
      character: '小物',
      body: 'manual',
      face: '雨伞',
    })
  })

  it('直接在背景根下：角色记“未分组”', () => {
    expect(deriveLinkFields('F:\\Assets\\通用素材\\背景\\散图.png', roots)).toEqual({
      game: '背景',
      character: '未分组',
      body: 'manual',
      face: '散图',
    })
  })

  it('哪个根都不在：作品/角色留空，等用户补', () => {
    expect(deriveLinkFields('D:\\别的\\地方\\图.png', roots)).toEqual({
      game: '',
      character: '',
      body: 'manual',
      face: '图',
    })
  })
})

describe('libraryCardLabel', () => {
  it('displayName优先；真组名显示“组 / 表情”；手动行只显示表情', () => {
    expect(libraryCardLabel({ displayName: '主角立绘', body: '姿势A', face: '微笑' })).toBe('主角立绘')
    expect(libraryCardLabel({ body: '姿势A', face: '微笑' })).toBe('姿势A / 微笑')
    expect(libraryCardLabel({ body: 'manual', face: '随便一张', character: '丛雨' })).toBe('随便一张')
    expect(libraryCardLabel({ body: 'manual', face: '丛雨_姿势A_微笑', character: '丛雨' })).toBe('姿势A_微笑')
    expect(libraryCardLabel({ body: 'manual', face: '', character: '丛雨' })).toBe('丛雨')
  })
})

describe('isBackgroundGame', () => {
  it('背景/道具是伪作品名，真作品名不是', () => {
    expect(BACKGROUND_GAMES).toEqual(['背景', '道具'])
    expect(isBackgroundGame('背景')).toBe(true)
    expect(isBackgroundGame('道具')).toBe(true)
    expect(isBackgroundGame('千恋万花')).toBe(false)
  })
})

describe('emptyText', () => {
  it('库没连上和库是空的文案分开说，四个tab各有各的', () => {
    expect(emptyText('sprite', '连不上')).toContain('立绘库没连上')
    expect(emptyText('background', '连不上')).toContain('背景库没连上')
    expect(emptyText('bgm', '连不上')).toContain('BGM库没连上')
    expect(emptyText('sfx', '连不上')).toContain('音效库没连上')
    expect(emptyText('sprite', '')).toContain('立绘库是空的')
    expect(emptyText('background', '')).toContain('背景库是空的')
    expect(emptyText('bgm', '')).toContain('BGM库是空的')
    expect(emptyText('sfx', '')).toContain('音效库是空的')
  })

  it('搜不到的文案带上搜的词', () => {
    expect(noMatchText('教室')).toBe('没找到和“教室”有关的素材，换个词试试')
  })
})
