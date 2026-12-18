import { apiGet, apiPost }from './client.js'

// 三处素材根目录（表情包库、素材库、立绘库），存在后端 工作数据/素材目录.json。
// 换台电脑选一次就好，不用再改代码里的默认路径。

export function getMediaPaths() {
  return apiGet('/api/media-paths')
}

// 只传改动的键，空串表示回到原位置；目录不存在后端会报中文错。
export function saveMediaPaths(values) {
  return apiPost('/api/media-paths', values)
}

// 服务端原生目录框，取消返回空串；signal 用来取消等待。
export function chooseMediaPath(key, title, initial, signal) {
  return apiPost('/api/media-paths/choose', { key, title, initial }, { signal })
}
