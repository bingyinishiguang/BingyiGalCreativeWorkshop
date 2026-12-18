import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发时：先起 Python 服务（它会打印随机端口），再 BGCW_PORT=<端口> npm run dev。
// 生产时：Python 服务直接发 dist/，同源，不用代理。
const apiPort = process.env.BGCW_PORT || '8080'

export default defineConfig({
  plugins: [vue()],
  test: {
    include: ['src/**/*.test.js'],
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': `http://127.0.0.1:${apiPort}`,
    },
  },
})
