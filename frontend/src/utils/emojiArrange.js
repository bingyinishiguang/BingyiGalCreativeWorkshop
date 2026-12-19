// AI 排表情的纯逻辑：挑哪些位置交给 AI、把 AI 的结果写回段落。
// 段落里的 aiPick 记着“这一格现在是 AI 排的那张”，aiReason 是它给的理由。
// 手动选过的格子不动；AI 排过的可以重排，因为台词可能改了。

export const unitKey = (rowIndex, slotIndex) => `${rowIndex}:${slotIndex}`

// 这一格对应的台词：多张表情时取落在这段时间里的字幕，没有就取整段。
export function slotText(row, slot) {
  const start = Number(slot?.start || 0)
  const end = Number(slot?.end || 0)
  const inside = (row.cues || []).filter((cue) => Number(cue.start) < end && Number(cue.end) > start && cue.text)
  const text = inside.map((cue) => cue.text).join('').trim()
  return text || String(row.text || '').trim()
}

export function buildArrangeUnits(rows, rowSlots) {
  const units = []
  rows.forEach((row, rowIndex) => {
    const slots = rowSlots(row)
    if (!slots.length) {
      if (!row.imageId || row.aiPick === row.imageId) {
        units.push({ id: unitKey(rowIndex, -1), rowIndex, slotIndex: -1, text: String(row.text || '').trim() })
      }
      return
    }
    slots.forEach((slot, slotIndex) => {
      if (slot.imageId && slot.aiPick !== slot.imageId) return
      units.push({ id: unitKey(rowIndex, slotIndex), rowIndex, slotIndex, text: slotText(row, slot) })
    })
  })
  return units.filter((unit) => unit.text)
}

export function targetOf(rows, id) {
  const parts = String(id).split(':').map(Number)
  const [rowIndex, slotIndex] = parts
  if (parts.length !== 2 || !Number.isInteger(rowIndex) || !Number.isInteger(slotIndex)) return null
  const row = rows[rowIndex]
  if (!row) return null
  const slots = rowSlotsOf(row)
  const slot = slotIndex >= 0 ? slots[slotIndex] : null
  if (slotIndex >= 0 && !slot) return null
  return { row, slot }
}

export function rowSlotsOf(row) {
  if (!row) return []
  if (Array.isArray(row.memeSlots) && row.memeSlots.length) return row.memeSlots
  return []
}

// 这一段的图都能交给 AI 重排：没手动锁过任何一张。
function planable(row) {
  const slots = rowSlotsOf(row)
  if (!slots.length) return !row.imageId || row.aiPick === row.imageId
  return slots.every((slot) => !slot.imageId || slot.aiPick === slot.imageId)
}

// AI 看完台词给的分镜：每段在这几句之后换图，按句号重建槽位。
export function applyBeats(rows, cuts = []) {
  const plan = new Map()
  for (const entry of cuts || []) {
    if (entry?.id) plan.set(String(entry.id), Array.isArray(entry.after) ? entry.after : [])
  }
  let changed = 0
  let total = 0
  for (const row of rows || []) {
    if (!planable(row)) continue
    const cues = row.cues || []
    if (cues.length < 2 || !plan.has(String(row.id))) continue
    const after = [...new Set(plan.get(String(row.id)).map(Number))]
      .filter((n) => Number.isInteger(n) && n >= 1 && n < cues.length)
      .sort((a, b) => a - b)
      .slice(0, 5)
    if (!after.length) continue
    const duration = Number(row.duration) || 0
    const bounds = [0, ...after, cues.length]
    const slots = []
    for (let index = 0; index < bounds.length - 1; index++) {
      const start = index === 0 ? 0 : Number(cues[bounds[index]].start) || 0
      const last = cues[bounds[index + 1] - 1]
      const end = index === bounds.length - 2 ? (duration || Number(last.end) || 0) : Number(last.end) || 0
      if (end - start < 0.15) continue
      slots.push({ imageId: '', aiPick: '', aiReason: '',
        start: Number(start.toFixed(3)), end: Number(end.toFixed(3)) })
    }
    if (!slots.length) continue
    row.memeSlots = slots
    row.imageId = ''
    row.aiPick = ''
    row.aiReason = ''
    changed += 1
    total += slots.length
  }
  return { rows: changed, slots: total }
}

export function applyAiPicks(rows, picks, excluded = {}) {
  let applied = 0
  for (const pick of picks || []) {
    if (!pick?.id || !pick.imageId) continue
    const target = targetOf(rows, pick.id)
    if (!target) continue
    const banned = excluded[pick.id] || []
    if (banned.includes(pick.imageId)) continue
    const holder = target.slot || target.row
    holder.imageId = pick.imageId
    holder.aiPick = pick.imageId
    holder.aiReason = String(pick.reason || '')
    const slots = rowSlotsOf(target.row)
    if (slots.length && slots[0].imageId) target.row.imageId = slots[0].imageId
    applied += 1
  }
  return applied
}

// 手动选图后这一格归人管：清掉 AI 的标记，并告诉后端这张被换掉了。
export function releaseAiPick(rows, id) {
  const target = targetOf(rows, id)
  if (!target) return ''
  const holder = target.slot || target.row
  const previous = holder.aiPick && holder.aiPick === holder.imageId ? holder.imageId : ''
  holder.aiPick = ''
  holder.aiReason = ''
  return previous
}

export function reasonFor(rows, rowIndex, slotIndex = 0) {
  const row = rows[rowIndex]
  if (!row) return ''
  const slots = rowSlotsOf(row)
  const slot = slots.length ? slots[slotIndex] : null
  if (slot) return slot.aiPick === slot.imageId && slot.imageId ? String(slot.aiReason || '') : ''
  return row.aiPick === row.imageId && row.imageId ? String(row.aiReason || '') : ''
}
