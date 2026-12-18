// 同源 fetch 封装：前端只和本机 Python 服务说话。
// 错了以后端返回的中文错为准（body.error），不把裸英文堆栈甩给用户。
export async function apiGet(path) {
  const res = await fetch(path)
  return read(res)
}

export async function apiPost(path, payload = {}, options = {}) {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal: options.signal,
  })
  return read(res)
}

// 表单上传（multipart）：浏览器 file input 选出来的文件直接发给后端，
// 不要再走服务端原生文件框。Content-Type 由浏览器带 boundary，不用手写。
export async function apiUpload(path, formData, options = {}) {
  const res = await fetch(path, { method: 'POST', body: formData, signal: options.signal })
  return read(res)
}

async function read(res) {
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  }catch {
    data = null
  }
  if (!res.ok) {
    const message = (data && data.error) || `服务器返回${res.status}`
    throw new Error(message)
  }
  return data
}
