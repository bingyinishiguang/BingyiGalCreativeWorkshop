// r35：布局改造（设置入口归位 / 分段控件收归全局 / 页面留白统一）的源码级契约。
// 照 r25-design.test.js 的做法：jsdom 不做布局，量不到像素，所以用 readFileSync
// 读源码做样式断言，把这一轮的结构决定钉住，防止以后又长出第二个设置齿轮、
// 或者某页把本地 .tab 规则抄回来。
import { describe, it, expect }from 'vitest'
import { readFileSync }from 'node:fs'
import { dirname, join }from 'node:path'
import { fileURLToPath }from 'node:url'

const src = join(dirname(fileURLToPath(import.meta.url)), '../..')
const read = (rel) => readFileSync(join(src, rel), 'utf8')

const titlebar = read('components/TitleBar.vue')
const sidebar = read('components/Sidebar.vue')
const components = read('styles/components.css')
const sprite = read('pages/SpriteComposePage.vue')
const assets = read('pages/AssetsPage.vue')

// 取某个规则块的内容（从 `选择器 {` 到该块第一个 `}`；本仓样式没有嵌套规则）。
function ruleBlock(css, selector) {
  const match = css.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\{([^}]*)\\}`))
  return match ? match[1] : ''
}

describe('r35 TitleBar：设置入口只剩侧边栏一处', () => {
  it('顶栏不再有设置齿轮（去重：之前顶栏和侧栏各一个，用户分不清点哪个）', () => {
    expect(titlebar).not.toContain('to="/settings"')
    expect(titlebar).not.toContain('class="gear"')
  })

  it('顶栏常驻面包屑和铃铛，窗口三键只在桌面壳渲染', () => {
    expect(titlebar).toContain('NoticeBell')
    expect(titlebar).toContain('class="crumb"')
    expect(titlebar).not.toContain('to="/settings"')
    expect(titlebar).toContain('class="drag-zone"')
    expect(titlebar).toContain('<div v-if="isDesktop" class="winbtns">')
  })

  // R36 补充锁：标题栏组件内部有没有 v-if 只是半个契约，
  // 真正决定"常驻"的是 App.vue 里那一行有没有被 v-if 包住。
  // 少了这条，把 <TitleBar /> 改回 <TitleBar v-if="isDesktop" /> 全套测试都不会红。
  it('App.vue里 <TitleBar /> 是常驻的（没被v-if包住），窗口三键才按桌面壳显隐', () => {
    const app = read('App.vue')
    expect(app).toMatch(/<TitleBar\s*\/>/)
    expect(app).not.toMatch(/<TitleBar\s+v-if/)
  })
})

describe('r35 Sidebar：唯一的设置入口 + 新选中态', () => {
  it('设置入口在侧边栏里，且全文件只有1处', () => {
    expect(sidebar.match(/key:\s*'\/settings'/g)?.length).toBe(1)
  })

  it('有“工具”分组标签', () => {
    expect(sidebar).toContain("type: 'group'")
    expect(sidebar).toContain("label: '工具'")
  })

  it('品牌图标走动态绑定（静态src会让sidebar测试在收集阶段崩）', () => {
    expect(sidebar).toContain(':src="appIcon"')
    expect(sidebar).not.toMatch(/<img\s+src="\/app-icon\.png"/)
  })

  it('品牌图标没有常驻圆角描边或光晕，hover展开钮逻辑仍保留', () => {
    const icon = ruleBlock(sidebar, '.brand-icon')
    expect(icon).not.toContain('box-shadow')
    expect(sidebar).toContain('.sidebar.collapsed .brand:hover .brand-toggle')
    expect(sidebar).toContain('.sidebar.collapsed .brand:focus-visible .brand-toggle')
  })
})

// ===== R44：侧边栏对齐网格（图标列 18px / 文字列 54px / 收起态 32px 轨道）=====
// 上一版四条左缘各自为政、收起态图标被裁，根因是 NMenu 度量没锁死 +
// 一批写给 naive 内层的 scoped 规则根本没生效。这套数字就是回归锁：
// 改动任何一条都会把「一条左竖线」破坏掉。
describe('R44 Sidebar 对齐网格：两列左缘锁死', () => {
  const menus = sidebar.match(/<n-menu[\s\S]*?\/>/g) || []

  it('两个 NMenu（主导航 + 底部设置）用同一套度量', () => {
    expect(menus.length).toBe(2)
    for (const menu of menus) {
      // 收起 32px = 48px 轨道减掉左右 8px 边距，图标不再被裁出轨道
      expect(menu).toContain(':collapsed-width="32"')
      expect(menu).toContain(':collapsed-icon-size="16"')
      // 28px 图标格 = 品牌图标同宽，文字列才和品牌字同一条竖线
      expect(menu).toContain(':icon-size="28"')
      // rootIndent 10 = 品牌行内边距 10，图标列和品牌图标左缘同线
      expect(menu).toContain(':root-indent="10"')
      // indent 归零：naive 默认分组子项多缩 indent/2，四列就是这么乱掉的
      expect(menu).toContain(':indent="0"')
    }
  })

  it('品牌行 padding 左10右4 / gap 8px，与菜单度量对齐', () => {
    const brand = ruleBlock(sidebar, '.brand')
    // 左10对齐菜单左竖线；右收到4给全名让宽（R35 对齐要求的是左竖线，右侧可让）
    expect(brand).toContain('padding: 0 4px 0 10px')
    expect(brand).toContain('gap: 8px')
  })

  it('naive 内层规则都走 :deep（scoped 落不到 h() 建的节点上）', () => {
    expect(sidebar).toContain('.sidebar :deep(.nav-icon)')
    expect(sidebar).toContain('.sidebar :deep(.nav-link)')
    // 展开态图标格左对齐，收起态保持居中
    expect(sidebar).toContain('.sidebar:not(.collapsed) :deep(.n-menu-item-content__icon)')
  })

  it('收起态藏掉分组标题（48px 里会被挤成竖排）', () => {
    expect(sidebar).toContain('.sidebar.collapsed .nav :deep(.n-menu-item-group-title)')
  })
})

describe('r35 components.css：全局分段控件与页面骨架', () => {
  it('页面骨架 .page-pane横向留白走tokens的页面节奏（28px）', () => {
    expect(components).toContain('.page-pane {')
    const pane = ruleBlock(components, '.page-pane')
    expect(pane).toContain('var(--pad-page-x)')
    expect(pane).toContain('overflow-y: auto')
  })

  it('分段控件 .tabs 容器和 .tab-count 角标收归全局（tab 本体交给 NTabs）', () => {
    expect(components).toContain('.tabs {')
    expect(components).toContain('.tab-count {')
  })

})

describe('r35页面：立绘合成不再贴边、素材库不抄本地tab', () => {
  it('立绘合成根元素同时有sprite-pane和page-pane', () => {
    expect(sprite).toMatch(/<div class="sprite-pane page-pane">/)
  })

  it('立绘合成根规则里没有padding: 0（留白交给 .page-pane）', () => {
    const rootRule = ruleBlock(sprite, '.sprite-pane')
    expect(rootRule).not.toMatch(/padding:\s*0\b/)
    expect(rootRule).not.toMatch(/padding:\s*0;/)
  })

  it('素材库不再自己写 .tab规则，统一用全局分段控件', () => {
    expect(assets).not.toMatch(/^\.tab\s*\{/m)
    expect(assets).not.toMatch(/^\.tabs\s*\{/m)
    expect(assets).not.toMatch(/^\.tab-count\s*\{/m)
  })
})

// 回归锁：App.vue 的 .main 是 overflow:hidden 的 flex 列，所以"会不会滚"取决于
// 每个 live 路由的页面根。下面这条是 B6 挖出的裁切 Bug 的防复发断言——
// 语音合成 / 字幕对齐两页的根一度缺 flex:1 + overflow-y:auto，超过一屏的
// 候选列表和 cue 列表会被 .main 直接裁掉且全链路没有滚动条。
describe('r35滚动可用性：每个live路由的根都能自己滚', () => {
  const voiceSynth = read('pages/VoiceSynthPage.vue')
  const subtitleAlign = read('pages/SubtitleAlignPage.vue')

  it('App.vue的 .main仍是overflow:hidden（前提不变，否则这条契约失去意义）', () => {
    expect(ruleBlock(read('App.vue'), '.main')).toContain('overflow: hidden')
  })

  it('语音合成 / 字幕对齐的页面根自备flex:1 + overflow-y:auto（不靠内滚容器）', () => {
    for (const [css, selector] of [
      [voiceSynth, '.voice-synth-pane'],
      [subtitleAlign, '.subtitle-align-pane'],
    ]) {
      const root = ruleBlock(css, selector)
      expect(root).toContain('flex: 1')
      expect(root).toContain('overflow-y: auto')
    }
  })

  it('立绘合成 / 更多功能的页面根挂page-pane（自带滚动）', () => {
    expect(sprite).toMatch(/<div class="sprite-pane page-pane">/)
    expect(read('pages/MoreFeaturesPage.vue')).toMatch(/<div class="more-features-pane page-pane">/)
    expect(ruleBlock(components, '.page-pane')).toContain('overflow-y: auto')
  })

  it('素材库走三栏内滚：.list-col / .preview-col各自overflow-y:auto', () => {
    expect(ruleBlock(assets, '.list-col')).toContain('overflow-y: auto')
    expect(ruleBlock(assets, '.preview-col')).toContain('overflow-y: auto')
  })
})

// ===== R40：全局滚动条跟深色 UI 对齐 =====
// 用户截图反馈系统默认浅色宽条（还带上下箭头方块）和深蓝 UI 完全不搭。
// jsdom 不渲染滚动条，所以只能做源码级契约：钉住"用了 ::-webkit-scrollbar 全家桶"，
// 并且钉住"Chromium 看不见标准属性"——这是最容易踩的回归点。
describe('R40全局滚动条：Chromium下用 ::-webkit-scrollbar覆盖所有滚动容器', () => {
  it('components.css有全局滚动条改造', () => {
    expect(components).toContain('::-webkit-scrollbar-thumb')
    // 上下箭头方块是用户反馈里最丑的部分，必须显式去掉。
    expect(components).toContain('::-webkit-scrollbar-button')
    // 拇指靠 border + background-clip 收窄：视觉 4px、可抓宽度仍 10px。
    expect(components).toContain('background-clip: content-box')
    // 用 `*::-webkit-scrollbar` 才是"全局"：页面根 .page-pane、素材库三栏、
    // 通知弹层 .pop-list、textarea 都得盖到；只写裸伪元素会漏掉部分容器。
    expect(components).toContain('*::-webkit-scrollbar-thumb')
    expect(components).toContain('*::-webkit-scrollbar-thumb:hover')

    // ⚠️ 防回归关键：Chromium 121+ 只要规则里出现 scrollbar-width / scrollbar-color，
    // 就会整段忽略 ::-webkit-scrollbar，直接退回系统滚动条（等于这一轮白改）。
    // 标准属性只允许待在 @supports not selector(::-webkit-scrollbar) 兜底块里
    //（Firefox 用），所以把兜底块切掉、再剥掉注释（注释里会写"别用 scrollbar-width"
    // 这种说明文字，不算声明），断言剩下的主体部分干净。
    const FALLBACK_MARK = '@supports not selector(::-webkit-scrollbar)'
    const parts = components.split(FALLBACK_MARK)
    expect(parts.length, '兜底块标记重复出现，无法判定哪段是主体').toBeLessThanOrEqual(2)
    const mainDeclarations = parts[0].replace(/\/\*[\s\S]*?\*\//g, '')
    expect(mainDeclarations).not.toContain('scrollbar-width: thin')
    expect(mainDeclarations).not.toContain('scrollbar-width')
    expect(mainDeclarations).not.toContain('scrollbar-color')
  })
})

// ===== R46：全站一套字，标题用真粗体 =====
// 用户反馈“字体没有统一”。根因是原来那张 297KB 的子集只有 1329 个字，
// 「草」「创」「坊」「绘」「材」都在外面，浏览器只能逐字退回雅黑，同一行里两种字体。
// 现在换成整字库分片（unicode-range），这里把“别再退回子集”钉死。
describe('R46全站字体：霞鹜文楷整字库分片，一个字都不许退回系统字体', () => {
  const fontCss = readFileSync(join(src, 'styles/lxgw-wenkai.css'), 'utf8')
  const tokens = read('styles/tokens.css')
  const mainJs = read('main.js')

  function coveredCodepoints(css) {
    const covered = new Set()
    for (const face of css.match(/@font-face\s*\{[\s\S]*?\}/g) || []) {
      const range = face.match(/unicode-range:([^;}]+)/)
      if (!range) continue
      for (const part of range[1].split(',')) {
        const body = part.trim().toUpperCase().replace('U+', '')
        if (!/^[0-9A-F?]+(-[0-9A-F]+)?$/.test(body)) continue
        if (body.includes('-')) {
          const [lo, hi] = body.split('-')
          for (let cp = parseInt(lo, 16); cp <= parseInt(hi, 16); cp += 1) covered.add(cp)
        }else {
          covered.add(parseInt(body, 16))
        }
      }
    }
    return covered
  }

  it('字库分片够全：190 片以上、400 和 700 两档、每片都带 unicode-range', () => {
    const faces = fontCss.match(/@font-face\s*\{[\s\S]*?\}/g) || []
    expect(faces.length).toBeGreaterThan(190)
    expect(fontCss).toContain('font-weight: 400')
    expect(fontCss).toContain('font-weight: 700')
    expect(faces.every((face) => face.includes('unicode-range'))).toBe(true)
    expect(faces.every((face) => face.includes("/fonts/lxgw/"))).toBe(true)
  })

  it('旧子集缺的字现在都在覆盖范围里（草创坊绘材妃栞假名）', () => {
    const covered = coveredCodepoints(fontCss)
    const must = '草创坊绘材妃栞明月あいう'
    const missing = [...must].filter((ch) => !covered.has(ch.codePointAt(0)))
    expect(missing, `这些字没被任何分片覆盖：${missing.join('')}`).toEqual([])
  })

  it('旧的单文件子集和它的引用都清干净了', () => {
    // 注释里会写“以前的 @font-face 挪走了”，不算声明，先剥注释再断言。
    const tokensCode = tokens.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(tokensCode).not.toContain('@font-face')
    expect(tokensCode).not.toContain('lxgw-ui.woff2')
    expect(fontCss).not.toContain('lxgw-ui.woff2')
    // 字体要先于 tokens 加载，不然首屏会闪一下系统字体
    expect(mainJs.indexOf("styles/lxgw-wenkai.css")).toBeLessThan(mainJs.indexOf("styles/tokens.css"))
  })

  it('品牌写全名「冰翼Gal创作工坊」，196px 里靠 12px 品牌字放下，不撑省略号', () => {
    const brandLine = sidebar.split('\n').find((line) => line.includes('class="brand-text"'))
    expect(brandLine).toContain('创作工坊')
    expect(sidebar).toContain("'冰翼Gal创作工坊'")
    // 放下全名靠的是字号 12 + 右内边距收到 4，不是砍名字
    expect(sidebar).toMatch(/\.brand-text \{[^}]*font-size: 12px/)
    expect(sidebar).toContain('padding: 0 4px 0 10px')
  })
})

// ===== R49：侧边栏横向固定 196，不再给拖拽 =====
// 用户看过 196 的样子说“那个最小值就刚刚好”，于是把拖动改宽整个撤掉，
// 连 R47 那套焦点提示线也一起没了（没有分隔条就不需要提示线）。
describe('R49侧边栏宽度固定：196 写死，右沿没有拖拽条', () => {
  it('宽度常量固定 196，收起态仍是 48', () => {
    expect(sidebar).toContain('const WIDTH_FIXED = 196')
    expect(sidebar).toContain('const WIDTH_COLLAPSED = 48')
    expect(sidebar).not.toMatch(/WIDTH_(MIN|MAX|DEFAULT)\s*=/)
  })

  it('模板里没有 drag-handle，也没有宽度相关的 role=separator', () => {
    expect(sidebar).not.toContain('drag-handle')
    expect(sidebar).not.toContain('role="separator"')
    expect(sidebar).not.toContain('cursor: ew-resize')
  })

  it('不再读写宽度键，旧的 216/288 存档不会把栏撑宽', () => {
    expect(sidebar).not.toContain('bgcw.sidebar.width')
    expect(sidebar).not.toContain('onDragStart')
    expect(sidebar).not.toContain('onResizeKey')
  })
})
