import { describe, expect, it } from 'vitest'
import { MAX_CHARS, MIN_CHARS, splitStory, storyStats } from './storySplit.js'

const STORY = `大家在玩Galgame的时候，都会有这种感觉。看完一段剧情，屏幕黑了，你坐在那儿半天没动。明明知道她不是真人，还是会为一句告别难受很久。耳机还没摘，房间里很安静，你盯着黑掉的屏幕，好像刚才那个人还在。

故事是假的，这点谁都知道。角色是画出来的，台词是写出来的，结局早就写好了。可你难受的那一下，不是装的。她走的时候你舍不得，她哭的时候你跟着难受，她说下次见的时候，你明明知道没有下次，还是会点点头。`

describe('splitStory', () => {
  it('按句切，不按换行切', () => {
    const rows = splitStory(STORY)
    expect(rows.length).toBeGreaterThan(6)
    expect(rows.join('')).toContain('大家在玩Galgame的时候，都会有这种感觉。')
    expect(rows.some((row) => row.includes('\n'))).toBe(false)
  })

  it('每段落在能读的长度里', () => {
    const rows = splitStory(STORY)
    for (const row of rows) {
      expect(row.length).toBeLessThanOrEqual(MAX_CHARS + 8)
    }
    expect(rows.filter((row) => row.length < MIN_CHARS).length).toBeLessThanOrEqual(1)
  })

  it('拆出来的字不丢', () => {
    const rows = splitStory(STORY)
    const merged = rows.join('').replace(/\s/g, '')
    const source = STORY.replace(/\s/g, '')
    expect(merged).toBe(source)
  })

  it('超长单句按标点硬切', () => {
    const long = '他走了以后你才发现那些没说出口的话全都堵在喉咙里，怎么也吐不出来，只能一个人坐在那里反复想，想到最后连自己都被自己弄烦了。'
    const rows = splitStory(long)
    expect(rows.length).toBeGreaterThan(1)
    for (const row of rows) expect(row.length).toBeLessThanOrEqual(MAX_CHARS + 8)
  })

  it('空稿子返回空', () => {
    expect(splitStory('')).toEqual([])
    expect(splitStory('   \n\n ')).toEqual([])
    expect(storyStats([])).toEqual({ rows: 0, chars: 0 })
  })

  it('粘贴什么就切什么，不猜哪一行是标题', () => {
    const story = '纸片人心事03｜故事是假的，情绪是真的\n大家在玩Galgame的时候，都会有这种感觉。'
    const rows = splitStory(story)
    expect(rows[0]).toBe('纸片人心事03｜故事是假的，情绪是真的')
    expect(rows.join('')).toBe(story.replace(/\n/g, ''))
  })
})
