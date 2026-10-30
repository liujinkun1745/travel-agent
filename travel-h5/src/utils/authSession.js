let generation = 0
const listeners = new Set()

export const authGeneration = () => generation
export function onAuthInvalidated(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function invalidateAuth() {
  generation++
  globalThis.sessionStorage?.removeItem('travelPlan')
  globalThis.sessionStorage?.removeItem('chatContext')
  for (const listener of [...listeners]) listener()
}

export function createRequestScope() {
  let current = 0
  let controller
  let disposed = false
  function cancel() {
    current++
    controller?.abort()
  }
  const unsubscribe = onAuthInvalidated(cancel)
  return {
    start() {
      cancel()
      controller = new AbortController()
      const captured = current
      const epoch = generation
      const ownController = controller
      if (disposed) ownController.abort()
      return {
        signal: ownController.signal,
        isCurrent: () => !disposed && captured === current && epoch === generation && !ownController.signal.aborted
      }
    },
    cancel,
    dispose() { cancel(); disposed = true; unsubscribe() }
  }
}

export function isCancellation(error) {
  return error?.name === 'AbortError'
}
