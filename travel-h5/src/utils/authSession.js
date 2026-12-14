let generation = 0
const listeners = new Set()

export const authGeneration = () => generation
export function onAuthInvalidated(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function clearDrafts() {
  globalThis.sessionStorage?.removeItem('travelPlan')
  globalThis.sessionStorage?.removeItem('chatContext')
  globalThis.sessionStorage?.removeItem('travelDraftOwner')
}

export function bindDraftOwner(userId) {
  const owner = userId == null ? '' : String(userId)
  if (!owner || sessionStorage.getItem('travelDraftOwner') !== owner) clearDrafts()
  if (owner) sessionStorage.setItem('travelDraftOwner', owner)
}

export function invalidateAuth() {
  generation++
  clearDrafts()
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
