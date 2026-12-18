// R34 简化版路由（2026-11-20），启动首页现为导出草稿（2026-11-23）。
// 下线的页（5 步流程 / 剧情生成器 / 草稿修改 / 工作台）只下路由，
// .vue 文件全留在 pages/ 里，以后再接；旧地址进来一律回首页，不留死路由。
import { createRouter, createWebHistory }from 'vue-router'
import ExportPage from '../pages/ExportPage.vue'

// 启动页照旧打包进主文件，其余七页点进去才加载：首页不用等立绘合成和素材库那几千行。
const routes = [
  { path: '/', redirect: '/export' },
  // 核心工作流：表情包讲故事，独立导出，不依赖旧五步项目。
  { path: '/export', component: ExportPage },
  // 立绘合成（R4 G4）：独立工具页，单张 + 批量两个 tab，不依赖项目。
  { path: '/sprite-compose', component: () => import('../pages/SpriteComposePage.vue') },
  { path: '/assets', component: () => import('../pages/AssetsPage.vue') },
  // 更多功能（R34）：独立小工具入口。
  { path: '/more', component: () => import('../pages/MoreFeaturesPage.vue') },
  // 表情下载：登录抖音，下载账号里最近的自定义表情。
  { path: '/douyin-emoji', component: () => import('../pages/DouyinEmojiPage.vue') },
  // 语音合成：独立工具页，不依赖项目。
  { path: '/voice-synth', component: () => import('../pages/VoiceSynthPage.vue') },
  // 字幕识别：独立工具页，不依赖项目；R34 起只接本站语音合成出的音频。
  // 旧地址 /subtitle-align 保留为 alias，老书签还能打开。
  { path: '/subtitle-recognize', alias: '/subtitle-align', component: () => import('../pages/SubtitleAlignPage.vue') },
  { path: '/settings', component: () => import('../pages/SettingsPage.vue') },
  // 旧入口：工具箱旧址回更多功能，其余下线页回首页。
  { path: '/tools', redirect: '/more' },
  { path: '/workshop', redirect: '/export' },
  { path: '/story-generator', redirect: '/export' },
  { path: '/draft-edit', redirect: '/export' },
  { path: '/project/:pathMatch(.*)*', redirect: '/export' },
  // 未知地址不留白屏：老书签、手敲错的路径都回导出草稿。
  { path: '/:pathMatch(.*)*', redirect: '/export' },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
