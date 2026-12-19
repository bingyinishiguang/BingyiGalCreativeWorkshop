// 配音的纯逻辑：时长/token 换算、每行状态、进度、整段文案拼接。
// 时长是唯一真凭据（从 wav 文件实测）；token 数是按已验证的 v4 公式
// （40ms/token，9.04s = 226 token，CapCut 实测对得上）由时长反推的，
// 真 token 数只在 api_v2 服务日志的 "T2S Decoding EOS ... -> N" 里，
// 后端 /tts 只回 wav 字节，不回 token 数——所以这里的 tokens 是估计值，
// 字幕页以 durationMs 为准，不以它为准。

export const TOKEN_MS = 40

export function durationMsToTokens(durationMs) {
  const ms = Number(durationMs) || 0
  return Math.max(0, Math.round(ms / TOKEN_MS))
}

// 秒数 → "9.04s" / "1:23"（>=60 秒用分:秒）。
export function formatDuration(seconds) {
  const total = Number(seconds) || 0
  if (total < 60) return `${total.toFixed(2)}s`
  const m = Math.floor(total / 60)
  const s = Math.floor(total % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

// 文件时间（后端给的是 UTC ISO）→ 本地 "2026-10-27 20:16"。
// 认不出来就返回空，不要把这串 ISO 原样塞进界面。
export function formatStamp(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} `
    + `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

// 每行配音状态：todo 未生成 / done 已生成 / stale 台词改过要重生成。
// failed 是生成中的瞬时状态，不存项目里，这里不判。
export function lineStatus(line, rowText) {
  if (!line || !line.wav) return 'todo'
  if (line.text !== undefined && line.text !== (rowText || '')) return 'stale'
  return 'done'
}

// 还没生成语音的行（台词改过、要重生成的也算缺）。
export function missingRows(rows, lines) {
  return (rows || []).filter((r) => lineStatus((lines || {})[r.id], r.text) !== 'done')
}

// 口播整段文案：台词行按行拼回来（一行一段，和剧本页口播文案同一格式）。
export function wholeTextFromRows(rows) {
  return (rows || []).map((r) => r.text || '').filter(Boolean).join('\n')
}

// 角色没绑音色时按名字自动配对（角色名 = 音色名，如 丛雨→丛雨）。
// 名字对不上的返回 undefined，留空让用户自己在下拉里选。
export function findVoiceByName(name, voices) {
  if (!name) return undefined
  return (voices || []).find((v) => v.name === name)
}
