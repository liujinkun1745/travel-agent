import { authGeneration, onAuthInvalidated } from './authSession.js'
import { useAuthStore } from '../stores/auth.js'
import { consumeSSE } from './sse.js'

export const REQUEST_TIMEOUT = 190000

async function perform(path, options = {}, streamOptions) {
  const { signal, auth = true, timeout = REQUEST_TIMEOUT, ...init } = options
  const controller = new AbortController()
  const epoch = authGeneration()
  const authStore = useAuthStore()
  const token = authStore.token
  const abort = () => controller.abort(signal?.reason)
  if (signal?.aborted) abort()
  signal?.addEventListener('abort', abort, { once: true })
  const unsubscribe = onAuthInvalidated(() => controller.abort())
  const timer = setTimeout(() => controller.abort(new DOMException('AI 响应超时，请重试', 'TimeoutError')), timeout)
  const headers = new Headers(init.headers)
  if (auth && token) headers.set('Authorization', 'Bearer ' + token)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const checkCurrent = () => {
    if (controller.signal.aborted) throw controller.signal.reason || new DOMException('请求已取消', 'AbortError')
    if (epoch !== authGeneration() || token !== authStore.token || !authStore.checkSession()) throw new DOMException('身份已变更', 'AbortError')
  }
  try {
    checkCurrent()
    const response = await fetch('/api' + path, { ...init, headers, signal: controller.signal })
    checkCurrent()
    if (response.status === 401 && auth) {
      authStore.logout()
      if (globalThis.window) window.location.hash = '#/login'
      throw new DOMException('登录已过期，请重新登录', 'AbortError')
    }
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}))
      checkCurrent()
      const error = new Error(payload.error || payload.message || '请求失败: HTTP ' + response.status)
      error.code = payload.code || response.status
      throw error
    }
    if (streamOptions) {
      if (!response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('服务器未返回 SSE 数据流')
      const result = await consumeSSE(response.body, { ...streamOptions, signal: controller.signal, onEvent: async event => {
        checkCurrent()
        await streamOptions.onEvent?.(event)
        checkCurrent()
      } })
      checkCurrent()
      return result
    }
    const result = await response.json()
    checkCurrent()
    if (result.code === 401 && auth) {
      authStore.logout()
      if (globalThis.window) window.location.hash = '#/login'
      throw new DOMException('登录已过期，请重新登录', 'AbortError')
    }
    if (result.code && result.code !== 200) {
      const error = new Error(result.error || result.message || '请求失败')
      error.code = result.code
      throw error
    }
    return result
  } catch (error) {
    if (controller.signal.aborted) throw controller.signal.reason || new DOMException('请求已取消', 'AbortError')
    throw error
  } finally {
    clearTimeout(timer)
    unsubscribe()
    signal?.removeEventListener('abort', abort)
  }
}

export const requestJson = (path, options) => perform(path, options)
export const requestStream = (path, options, streamOptions) => perform(path, options, streamOptions)
