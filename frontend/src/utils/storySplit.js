/**
 * 故事稿拆段：按句切，凑成一条读得完的字幕段。
 *
 * 原来是「一行一段」，稿子一段写一大坨就只拆出几段，配音一段两三百字、
 * 表情也只有一个槽位。改成按句末标点切，再合并到 MIN_CHARS~MAX_CHARS，
 * 每段正好落在一两句、十几到三十几个字，字幕一条一段。
 */

export const MIN_CHARS = 12
export const MAX_CHARS = 34
const SENTENCE_END = '。！？!?…；;'
const CLAUSE_END = '，、,：:'

/** 只按句末标点切，标点跟着前一句走。 */
function sentences(line) {
  const result = []
  let buffer = ''
  for (const char of line) {
    buffer += char
    if (SENTENCE_END.includes(char)) {
      result.push(buffer)
      buffer = ''
    }
  }
  if (buffer.trim()) result.push(buffer)
  return result.map((item) => item.trim()).filter(Boolean)
}

/** 单句超长：先在逗号处断，实在断不开才按字数硬切。
 *  断点优先靠后，但避开「的时候，」「因为，」这类没说完就断的接缝。 */
const BAD_BREAK_TAIL = ['的时候', '以后', '之后', '因为', '所以', '如果', '虽然', '但是', '然后', '而且', '还是']

function hardSplit(text, limit = MAX_CHARS) {
  const result = []
  let rest = text
  while (rest.length > limit) {
    let cut = -1
    for (const char of CLAUSE_END) {
      let at = rest.lastIndexOf(char, limit - 1)
      while (at >= limit / 2) {
        const head = rest.slice(0, at + 1)
        if (!BAD_BREAK_TAIL.some((word) => head.endsWith(word + '，') || head.endsWith(word + ','))) {
          cut = Math.max(cut, at)
          break
        }
        at = rest.lastIndexOf(char, at - 1)
      }
    }
    if (cut < limit / 2) cut = limit - 1
    result.push(rest.slice(0, cut + 1).trim())
    rest = rest.slice(cut + 1).trim()
  }
  if (rest) result.push(rest)
  return result
}

/**
 * @param {string} story 整篇稿子，换行只代表作者分段，切段时按句重新组织
 * @returns {string[]} 每段一条字幕
 */
export function splitStory(story) {
  const paragraphs = String(story || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  if (!paragraphs.length) return []

  const all = []
  for (const paragraph of paragraphs) {
    const pieces = []
    for (const sentence of sentences(paragraph)) {
      if (sentence.length > MAX_CHARS) pieces.push(...hardSplit(sentence))
      else pieces.push(sentence)
    }
    // 作者用换行分出来的自然段不跨段合并，只在本段内部凑长度
    const rows = []
    let current = ''
    for (const piece of pieces) {
      if (!current) {
        current = piece
        continue
      }
      if (current.length + piece.length <= MAX_CHARS) {
        current += piece
      } else {
        rows.push(current)
        current = piece
      }
    }
    if (current) rows.push(current)
    // 段尾太短就并回本段上一块，不跨到下一自然段
    if (rows.length > 1 && rows[rows.length - 1].length < MIN_CHARS
        && rows[rows.length - 2].length + rows[rows.length - 1].length <= MAX_CHARS + 8) {
      rows[rows.length - 2] += rows.pop()
    }
    all.push(...rows)
  }
  return all
}

/** 拆段后每段的字数，界面上给个提示用。 */
export function storyStats(rows) {
  const list = Array.isArray(rows) ? rows : []
  const total = list.reduce((sum, row) => sum + String(row || '').length, 0)
  return { rows: list.length, chars: total }
}
