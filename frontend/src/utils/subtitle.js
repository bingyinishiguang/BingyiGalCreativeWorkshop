// 字幕纯逻辑：cue 重排、SNAPPED/EST 判定、SRT 解析/生成、中文分句配对。
// 全部用毫秒（前端域）；后端 analyze 返回的是秒，api 层进 buildRowCues 之前不用换算，
// buildRowCues 自己把秒转毫秒。

// 边界离停顿多近算"贴上真停顿"（v2 对齐表的做法：0.25 秒内）。
export const SNAP_WINDOW_MS = 250
// 一条字幕最短 100 毫秒（改时间时钳制用）。
export const MIN_CUE_MS = 100

// 断句标点：中日文共用，标点留在句尾。
const CLAUSE_PUNCT = new Set([
  '，', '。', '、', '？', '！', '；', '：', '…', '～', '〜', '~',
  ',', '.', '!', '?', ';', ':',
])

// 日文假名：用来提示"这句还是日文，填一下中文"。
const KANA_RE = /[\u3040-\u30ff]/

export function hasJapanese(text) {
  return KANA_RE.test(String(text || ''))
}

/** 按标点把一段中文切成短句，标点留在句尾。没标点就是一整句。 */
export function splitChineseClauses(text) {
  const out = []
  let cur = ''
  for (const ch of String(text || '')) {
    cur += ch
    if (CLAUSE_PUNCT.has(ch)) {
      out.push(cur)
      cur = ''
    }
  }
  if (cur) out.push(cur)
  return out.filter((s) => s.trim())
}

/** 把一段文字按字数比例切成 count 段（后端 forge_subtitle.split_text 的移植）。 */
export function splitTextToCount(text, count) {
  const pieces = splitChineseClauses(text)
  if (count <= 0) return []
  if (!pieces.length) return Array.from({ length: count }, () => '')
  // 句数比目标多：反复把最短的一句并进较短的邻居，直到够数。
  while (pieces.length > count) {
    let i = 0
    for (let k = 1; k < pieces.length; k++) {
      if (pieces[k].length < pieces[i].length) i = k
    }
    if (i === 0) pieces.splice(0, 2, pieces[0] + pieces[1])
    else if (i === pieces.length - 1) pieces.splice(i - 1, 2, pieces[i - 1] + pieces[i])
    else if (pieces[i - 1].length <= pieces[i + 1].length) pieces.splice(i - 1, 2, pieces[i - 1] + pieces[i])
    else pieces.splice(i, 2, pieces[i] + pieces[i + 1])
  }
  // 句数比目标少：反复把最长的一句从中间劈开，直到够数。
  while (pieces.length < count) {
    let i = 0
    for (let k = 1; k < pieces.length; k++) {
      if (pieces[k].length > pieces[i].length) i = k
    }
    const s = pieces[i]
    if (s.length <= 1) break
    const half = Math.ceil(s.length / 2)
    pieces.splice(i, 1, s.slice(0, half), s.slice(half))
  }
  return pieces
}

/**
 * 中文配日语 cue：一一对应就按顺序贴；句数对不上就按比例切，并打 mismatch 标记，
 * 让界面提醒一句"中文分句数和日语对不上，按比例分的，检查一下"。
 * 绝不因为一句中文短就把它并进下一句（align_cues 的 MIN_ZH_CHARS=6 就是这么错的，
 * "主人，"会被并进"如果喜欢一个人很多年，"）。
 */
export function pairCuesWithChinese(jpCues, zhText) {
  const clauses = splitChineseClauses(zhText)
  if (clauses.length === jpCues.length) {
    return { texts: clauses, mismatch: false }
  }
  return { texts: splitTextToCount(zhText, jpCues.length), mismatch: true }
}

/** 一条边界（毫秒）是不是贴上了真停顿：落在停顿里，或离停顿不到 0.25 秒。 */
export function classifyBoundary(ms, finePausesMs) {
  for (const [a, b] of finePausesMs || []) {
    if (ms >= a - SNAP_WINDOW_MS && ms <= b + SNAP_WINDOW_MS) return 'SNAPPED'
  }
  return 'EST'
}

/**
 * 把 cue 拼成"一条接一条"：第一条从 0 开始，最后一条收到修过音的 wav 末尾，
 * 中间边界优先取下一段语音的开口（segmentSpans 和 cue 数一样时），
 * 否则取下一条的开始。最后单调钳制，不重叠、不倒挂。
 */
export function makeContiguous(cues, durationMs, segmentSpans) {
  if (!cues.length) return cues
  cues[0].startMs = 0
  cues[cues.length - 1].endMs = durationMs
  const spans = segmentSpans || []
  for (let i = 0; i < cues.length - 1; i++) {
    const next = cues[i + 1]
    if (spans.length === cues.length && spans[i + 1]) {
      cues[i].endMs = Math.round(spans[i + 1][0])
      next.startMs = Math.round(spans[i + 1][0])
    }else {
      cues[i].endMs = next.startMs
    }
  }
  for (let i = 0; i < cues.length; i++) {
    if (cues[i].endMs < cues[i].startMs) cues[i].endMs = cues[i].startMs
    if (i > 0 && cues[i].startMs < cues[i - 1].endMs) cues[i].startMs = cues[i - 1].endMs
    if (cues[i].endMs < cues[i].startMs) cues[i].endMs = cues[i].startMs
  }
  return cues
}

/**
 * 把后端 analyze 的结果拼成可直接存进 project.subtitle.lines[rowId] 的数据。
 * result 是后端原样（秒）：{jpCues | cues, segmentSpans, finePauses, duration, trim}。
 * zhText 为空时直接用后端 cue 自带的文字（非双语路子本来就是中文）。
 * 返回 {cues: [{startMs, endMs, text, conf, jp}], trimmedMs, headTrimMs, fullMs,
 *        source: 'generated', mismatch}。
 * conf 的规矩：首尾两条一定是 SNAPPED（修过音的 wav 两端是确定的），
 * 中间按边界是不是贴上真停顿标。
 */
export function buildRowCues(result, zhText) {
  const jp = result.jpCues || null
  const timing = jp || result.cues || []
  const durationMs = Math.round((result.duration ?? 0) * 1000)
  const spans = (result.segmentSpans || []).map(([a, b]) => [a * 1000, b * 1000])
  const pauses = (result.finePauses || []).map(([a, b]) => [a * 1000, b * 1000])
  let texts
  let mismatch = false
  if (jp) {
    const paired = pairCuesWithChinese(timing, zhText)
    texts = paired.texts
    mismatch = paired.mismatch
  }else {
    texts = timing.map((c) => c.text || '')
  }
  const cues = timing.map((c, i) => ({
    startMs: Math.round(c.start * 1000),
    endMs: Math.round(c.end * 1000),
    text: texts[i] ?? '',
    jp: c.jp || c.text || '',
    conf: 'EST',
  }))
  makeContiguous(cues, durationMs, spans)
  cues.forEach((c, i) => {
    c.conf = (i === 0 || i === cues.length - 1)
      ? 'SNAPPED'
      : classifyBoundary(c.startMs, pauses)
  })
  return {
    cues,
    trimmedMs: durationMs,
    headTrimMs: result.trim?.headTrimMs ?? 0,
    fullMs: result.trim?.fullMs ?? durationMs,
    source: 'generated',
    mismatch,
  }
}

/** 按开始时间排序（不改原数组）。 */
export function sortCues(cues) {
  return [...cues].sort((a, b) => a.startMs - b.startMs)
}

/** 手改时间后钳制：不出 [0, durationMs]，结束晚于开始（至少 100 毫秒）。 */
export function clampCues(cues, durationMs) {
  return sortCues(cues).map((c) => {
    const startMs = Math.max(0, Math.min(Math.round(c.startMs), durationMs))
    let endMs = Math.max(0, Math.min(Math.round(c.endMs), durationMs))
    if (endMs < startMs + MIN_CUE_MS) endMs = Math.min(startMs + MIN_CUE_MS, durationMs)
    if (endMs < startMs) endMs = startMs
    return { ...c, startMs, endMs }
  })
}

/** 在 atMs 处把第 index 条拆成两条：前半留原 conf，后半标 EST，文字按时间比例分。 */
export function splitCueAt(cues, index, atMs) {
  const cue = cues[index]
  if (!cue || atMs <= cue.startMs || atMs >= cue.endMs) return null
  const ratio = (atMs - cue.startMs) / (cue.endMs - cue.startMs)
  const cut = Math.max(0, Math.min(cue.text.length, Math.round(cue.text.length * ratio)))
  const first = { ...cue, endMs: atMs, text: cue.text.slice(0, cut), jp: (cue.jp || '').slice(0, cut) }
  const second = {
    ...cue,
    startMs: atMs,
    text: cue.text.slice(cut),
    jp: (cue.jp || '').slice(cut),
    conf: 'EST',
  }
  const out = [...cues]
  out.splice(index, 1, first, second)
  return out
}

/** 把第 index 条和下一条并成一条：文字直接连上，conf 留第一条的。 */
export function mergeCueWithNext(cues, index) {
  if (index < 0 || index >= cues.length - 1) return null
  const a = cues[index]
  const b = cues[index + 1]
  const merged = {
    ...a,
    endMs: b.endMs,
    text: a.text + b.text,
    jp: (a.jp || '') + (b.jp || ''),
  }
  const out = [...cues]
  out.splice(index, 2, merged)
  return out
}

/**
 * 在 atMs 处新增一条 1 秒的字幕：占住的位置上原有的字幕往两边让一让
 * （在它之前开始的收到 atMs 为止，在它里面开始的推到它结束之后）。
 * 没地方放（atMs 已到末尾）返回 null。
 */
export function addCue(cues, atMs, durationMs) {
  const startMs = Math.round(atMs)
  if (startMs >= durationMs) return null
  const endMs = Math.min(startMs + 1000, durationMs)
  const out = cues.map((c) => {
    if (c.endMs > startMs && c.startMs < endMs) {
      if (c.startMs < startMs && c.endMs > startMs) return { ...c, endMs: startMs }
      if (c.startMs >= startMs && c.startMs < endMs) return { ...c, startMs: endMs }
    }
    return c
  }).filter((c) => c.endMs > c.startMs)
  out.push({ startMs, endMs, text: '', jp: '', conf: 'EST' })
  return sortCues(out)
}

/** 删掉第 index 条（不自动补位：删了就是那段时间没字幕）。 */
export function deleteCue(cues, index) {
  if (index < 0 || index >= cues.length) return null
  const out = [...cues]
  out.splice(index, 1)
  return out
}

/** 毫秒 → 00:00:01,000（SRT 时间码）。 */
export function formatTimecode(ms) {
  const total = Math.max(0, Math.round(ms))
  const h = String(Math.floor(total / 3600000)).padStart(2, '0')
  const m = String(Math.floor(total / 60000) % 60).padStart(2, '0')
  const s = String(Math.floor(total / 1000) % 60).padStart(2, '0')
  const mm = String(total % 1000).padStart(3, '0')
  return `${h}:${m}:${s},${mm}`
}

/** 毫秒 → 0:01.2（界面上显示的起止时间）。 */
export function formatTime(ms) {
  const s = Math.max(0, ms) / 1000
  const m = Math.floor(s / 60)
  return m + ':' + (s % 60).toFixed(1).padStart(4, '0')
}

/** "1:23.4" / "83.4" / "1:23" → 毫秒；格式不对返回 null。 */
export function parseTimeToMs(str) {
  const m = String(str || '').trim().match(/^(?:(\d+):)?(\d{1,2})(?:[.,](\d{1,3}))?$/)
  if (!m) return null
  const min = m[1] ? Number(m[1]) : 0
  const sec = Number(m[2])
  const frac = m[3] ? Number((m[3] + '000').slice(0, 3)) : 0
  return (min * 60 + sec) * 1000 + frac
}

/**
 * 解析 SRT：序号行可有可无，毫秒分隔符 , 或 . 都认，多行文字拼成一句。
 * 出错返回 {error}（中文说明第几段出了什么问题），成功返回 {cues}。
 */
export function parseSrt(text) {
  const blocks = String(text || '').replace(/\r\n?/g, '\n').split(/\n\s*\n/)
  const cues = []
  for (const block of blocks) {
    const lines = block.split('\n').map((l) => l.trim()).filter(Boolean)
    if (!lines.length) continue
    let i = 0
    if (/^\d+$/.test(lines[0])) i = 1
    if (i >= lines.length) continue
    const m = lines[i].match(/(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)/)
    if (!m) {
      return { error: `第${cues.length + 1}段的时间格式不对，应为00:00:01,000 --> 00:00:03,000` }
    }
    const toMs = (h, mi, s, f) => ((Number(h) * 3600 + Number(mi) * 60 + Number(s)) * 1000
      + Number((f + '000').slice(0, 3)))
    const startMs = toMs(m[1], m[2], m[3], m[4])
    const endMs = toMs(m[5], m[6], m[7], m[8])
    const body = lines.slice(i + 1).join('')
    if (!body) return { error: `第${cues.length + 1}段没有字幕文字` }
    cues.push({ startMs, endMs, text: body })
  }
  cues.sort((a, b) => a.startMs - b.startMs)
  for (const c of cues) {
    if (c.endMs <= c.startMs) return { error: '有一段字幕结束时间不晚于开始时间' }
  }
  return { cues }
}

/** 生成标准 SRT（序号从 1 开始，毫秒用逗号）。 */
export function formatSrt(cues) {
  if (!cues || !cues.length) return ''
  return cues.map((c, i) => `${i + 1}\n${formatTimecode(c.startMs)} --> ${formatTimecode(c.endMs)}\n${c.text}`)
    .join('\n\n') + '\n'
}
