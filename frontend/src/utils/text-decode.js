// 本地 txt 上传的文字解码（R41）。
//
// 为什么需要这个模块：浏览器只保证 UTF-8，中文老剧本常见 GBK、日文老剧本常见 Shift-JIS，
// 只靠 TextDecoder 的「谁先解成功算谁」会认错编码。R41 的真 bug 就是：
// Shift-JIS 的字节用 GBK 硬解**不会抛错**（解成一堆汉字），于是排在前面的 gbk 一级
// 永远「成功」，shift_jis 轮不到，日文正文直接变乱码：
//   最初のセリフ：今日はいい天気だね、外に出かけよう。
//   → 嵟弶偺僙儕僼丗崱擔偼偄偄揤婥偩偹丄奜偵弌偐偗傛偆丅
//
// 所以改成：两个 legacy 候选各解一次，**打分取胜者**，不靠尝试顺序。
// 抽成独立模块（而不是留在 SFC 的 <script setup> 里），测试才能直接 import 纯函数，
// 不用为了测试去 hack 单文件组件。

// 打分用的字符区间，提前编译成正则常量，避免每次调用重新构造。
const RE_KANA = /[\u3040-\u30ff]/g // 平假名 + 片假名（日文正文骨架）
const RE_HAN = /[\u4e00-\u9fff]/g // CJK统一汉字（中文正文骨架，日文汉字也算）
const RE_HALF_KANA = /[\uff61-\uff9f]/g // 半角片假名 ｱｲｳ…：日文正文几乎不用，乱码常客
const RE_RARE_HAN = /[\u3400-\u4dbf]/g // CJK扩展A：中文日常剧本几乎不出现

/**
 * 给解码结果打分，分数越高越像「这门语言的正文」。
 *
 * 判据：
 * - 日文正文假名占比高 → 假名每个 +3；汉字也常见 → 每个 +1；
 * - 中文被错当 Shift-JIS 解时，会冒出一大串半角片假名 → 每个 -3；
 * - GBK/Shift-JIS 互相错解时容易落到 CJK 扩展 A 生僻字 → 每个 -2。
 *
 * @param {string} text 已解码的文字
 * @returns {number} 可信度分数，可为负
 */
export function scoreText(text) {
  if (!text) return 0
  const count = (re) => (text.match(re) || []).length
  return (
    count(RE_KANA) * 3 +
    count(RE_HAN) +
    count(RE_HALF_KANA) * -3 +
    count(RE_RARE_HAN) * -2
  )
}

/**
 * 用指定编码严格解码；解不动就返回 null（而不是抛错）。
 *
 * @param {ArrayBuffer|Uint8Array} buffer 原始字节
 * @param {string} encoding TextDecoder 支持的编码名，如 'utf-8' / 'gbk' / 'shift_jis'
 * @returns {string|null} 解码结果；该编码下有非法字节序列时返回 null
 */
export function tryDecode(buffer, encoding) {
  try {
    return new TextDecoder(encoding, { fatal: true }).decode(buffer)
  }catch {
    return null
  }
}

// 平手时的优先级：数字小的优先。
// 为什么是 shift_jis 优先——两个方向并不对称：
//   GBK 解任意 Shift-JIS 字节几乎从不抛错（总能把双字节凑成一个汉字），
//   而 Shift-JIS 解 GBK 中文通常直接 fatal，或解出一串半角片假名被扣到负分。
// 所以「打平」基本只发生在 Shift-JIS 被 GBK 蒙对的情况（正文短到只有两三个汉字、
// 一个假名都没有时，如「最初」这 4 个字节：gbk→嵟弶 2 分，shift_jis→最初 2 分）。
// 这种时候押 Shift-JIS 更可能押中真身。实测中文剧本（几百字节）不会走到这里。
const TIE_BREAK_RANK = { shift_jis: 0, gbk: 1 }

// 两个 legacy 候选，顺序只影响平手时的兜底（已被 TIE_BREAK_RANK 覆盖）。
const LEGACY_ENCODINGS = ['gbk', 'shift_jis']

/**
 * 解码本地 txt，并给出「用了哪种编码」，后者只用于展示给用户判断有没有认错。
 *
 * 顺序：UTF-8 严格解成功就用它（现代 txt 的绝对主流，且 UTF-8 误判率最低）；
 * 否则 GBK / Shift-JIS 各解一次，按 {@link scoreText} 打分取胜者；
 * 都解不出来就退回 UTF-8 宽松解码，至少让用户看到内容，别整块失败。
 *
 * @param {ArrayBuffer|Uint8Array} buffer 文件原始字节
 * @returns {{text: string, encoding: string}} text 为正文，encoding 为给用户看的编码名
 */
export function decodeTextWithEncoding(buffer) {
  const utf8 = tryDecode(buffer, 'utf-8')
  if (utf8 !== null) return { text: utf8, encoding: 'UTF-8' }

  const candidates = []
  for (const encoding of LEGACY_ENCODINGS) {
    const text = tryDecode(buffer, encoding)
    if (text !== null) candidates.push({ text, encoding, score: scoreText(text) })
  }
  if (!candidates.length) {
    return {
      text: new TextDecoder('utf-8').decode(buffer),
      encoding: 'UTF-8（宽松）',
    }
  }
  candidates.sort(
    (a, b) => b.score - a.score || TIE_BREAK_RANK[a.encoding] - TIE_BREAK_RANK[b.encoding],
  )
  return { text: candidates[0].text, encoding: candidates[0].encoding }
}
