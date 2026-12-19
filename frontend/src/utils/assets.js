// 素材库页的纯逻辑（R2 G2）：tab 定义、列表过滤（只用在 BGM/音效 tab；
//   立绘/背景 tab 是服务端搜）、空态文案、立绘库行卡片文案、立绘文件名解析、
//   发现结果的作品/角色/组/表情推导。
// 不碰 fetch、不碰 DOM，方便 Vitest 直接测；页面只负责调后端和渲染。
//
// 伪作品名约定（方案 B 二期，纯前端约定，不进后端）：
//   背景/道具根下链接进来的行没有“作品”，统一记 game='背景' / game='道具'，
//   character=所在文件夹名（直接在根下就记 '未分组'），body='manual'，
//   face=文件主名。背景 tab = game 背景 + game 道具 两次查询拼起来。

export const ASSET_TABS = [
  { id: 'sprite', label: '立绘' },
  { id: 'background', label: '背景' },
  { id: 'emoji', label: '表情包' },
  { id: 'bgm', label: 'BGM' },
  { id: 'sfx', label: '音效' },
]

// forge-assets 的 kind 和 tab 的对应关系（立绘走 forge-cast，不走这里）。
export const TAB_KIND = {
  background: 'background',
  bgm: 'bgm',
  sfx: 'sfx',
}

// 按名字/分组/标签过滤（不区分大小写，去空格；空查询返回原列表）。
export function filterItems(items, query) {
  const q = String(query || '').trim().toLowerCase()
  if (!q) return items || []
  return (items || []).filter((item) => {
    const hay = [item.displayName, item.name, item.group, ...(item.tags || [])]
      .filter(Boolean)
      .join(' ')
      .toLowerCase()
    return hay.includes(q)
  })
}

// 立绘文件名里的组/表情后缀，和后端 forge_cast.parse_name 同一套规则：
//   <角色>_<组>_<表情>[_<变体后缀>...]，变体是 1-3 位数字（可带一个小写字母）或
//   字母 + 3 位以上数字（可带 h），只从尾部剥离。
const VARIANT_RE = /^(?:\d{1,3}[a-z]?|[a-z]\d{3,}h?)$/i

export function parseSpriteFilename(filename) {
  const stem = String(filename || '').replace(/\.[^.]*$/, '')
  const tokens = stem.split('_')
  if (tokens.length < 2) return null
  const rest = tokens.slice(1)
  while (rest.length > 2 && VARIANT_RE.test(rest[rest.length - 1])) rest.pop()
  if (rest.length < 2) return null
  return { group: rest.slice(0, -1).join('_'), expression: rest[rest.length - 1] }
}

// 把 discover 回来的 roots 数组按尾文件夹认出来：立绘根尾巴是 Galgame角色，
//   背景根尾巴是 背景，道具根尾巴是 道具。认不出的根留空，推导时走“未知根”分支。
export function classifyDiscoverRoots(roots) {
  const found = { spriteRoot: '', backgroundRoot: '', propRoot: '' }
  for (const root of roots || []) {
    const tail = String(root || '').split(/[\\/]/).filter(Boolean).pop() || ''
    if (tail === 'Galgame角色') found.spriteRoot = root
    else if (tail === '背景') found.backgroundRoot = root
    else if (tail === '道具') found.propRoot = root
  }
  return found
}

function splitPath(path) {
  return String(path || '').split(/[\\/]/).filter(Boolean)
}

function underRoot(parts, root) {
  const rootParts = splitPath(root)
  return rootParts.length > 0 && rootParts.every((part, i) => parts[i] === part)
}

// 从发现结果的文件路径推导链接时要填的作品/角色/组/表情：
//   立绘根下：<作品>/<角色>/…，组/表情从文件名解析（解析不出就 body='manual'、face=文件主名）；
//   背景/道具根下：伪作品名 + 所在文件夹名当角色（直接在根下就记 '未分组'）；
//   哪个根都不在：作品/角色留空，链接面板里由用户补。
export function deriveLinkFields(candidatePath, roots = {}) {
  const parts = splitPath(candidatePath)
  const name = parts[parts.length - 1] || ''
  const stem = name.replace(/\.[^.]*$/, '')
  if (underRoot(parts, roots.spriteRoot)) {
    const rel = parts.slice(splitPath(roots.spriteRoot).length)
    const parsed = parseSpriteFilename(name)
    return {
      game: rel[0] || '',
      character: rel[1] || '',
      body: parsed ? parsed.group : 'manual',
      face: parsed ? parsed.expression : stem,
    }
  }
  for (const [root, game] of [
    [roots.backgroundRoot, '背景'],
    [roots.propRoot, '道具'],
  ]) {
    if (underRoot(parts, root)) {
      const rel = parts.slice(splitPath(root).length)
      return {
        game,
        character: rel.length >= 2 ? rel[rel.length - 2] : '未分组',
        body: 'manual',
        face: stem,
      }
    }
  }
  return { game: '', character: '', body: 'manual', face: stem }
}

// 背景/道具不是真作品，是伪作品名（见文件头约定）；立绘 tab 的作品下拉要把它们排掉。
export const BACKGROUND_GAMES = ['背景', '道具']
export const isBackgroundGame = (game) => BACKGROUND_GAMES.includes(game)

// 立绘库行在卡片/预览里显示的名字：
//   手动改过 displayName 就用它；组是真组名就「组 / 表情」；手动导入的
//   行（body='manual'）只显示表情（也就是文件主名）。
export function stripCharPrefix(text, character) {
  if (!text || !character) return text || ''
  const prefix = `${character}_`
  return text.startsWith(prefix) ? text.slice(prefix.length) : text
}

export function libraryCardLabel(item) {
  if (!item) return ''
  if (item.displayName) return item.displayName
  const strip = !isBackgroundGame(item.game)
  const face = strip ? stripCharPrefix(item.face || '', item.character) : (item.face || '')
  if (item.body && item.body !== 'manual') {
    const body = strip ? stripCharPrefix(item.body, item.character) : item.body
    return face ? `${body} / ${face}` : body
  }
  return face || item.character || ''
}

// 空态文案：库没连上（后端报错）和库是空的（0 条）分开说，
// 页面永远有字可看，不白屏、不把裸错误堆给用户。
export function emptyText(tabId, error) {
  if (error) {
    if (tabId === 'sprite') return `立绘库没连上：${error}`
    if (tabId === 'background') return `背景库没连上：${error}`
    if (tabId === 'bgm') return `BGM库没连上：${error}`
    return `音效库没连上：${error}`
  }
  if (tabId === 'sprite') return '立绘库是空的。点“发现新素材”或导入图片'
  if (tabId === 'background') return '背景库是空的。点“发现新素材”'
  if (tabId === 'bgm') return 'BGM库是空的。往“音频素材/背景音乐”里放几段'
  return '音效库是空的。往“音频素材/音效”里放几段'
}

// 搜不到时的文案（库里有东西，只是这一搜没命中）。
export function noMatchText(query) {
  return `没找到和“${query}”有关的素材，换个词试试`
}
