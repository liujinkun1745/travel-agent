import { defineStore } from 'pinia'
import { ref, computed, onScopeDispose } from 'vue'
import { bindDraftOwner, invalidateAuth } from '../utils/authSession.js'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('token') || '')
  let persisted = null
  try { persisted = JSON.parse(localStorage.getItem('user') || 'null') }
  catch { localStorage.removeItem('user') }
  const user = ref(persisted && typeof persisted === 'object' && !Array.isArray(persisted) ? persisted : null)
  const isLoggedIn = computed(() => !!token.value)
  const identity = u => u?.userId ?? u?.username ?? null
  bindDraftOwner(token.value && identity(user.value))

  // Never adopt a different tab's credentials while displaying this tab's private data.
  let stale = false
  function checkSession() {
    if (stale) return false
    const sharedToken = localStorage.getItem('token') || ''
    if (token.value === sharedToken) return true
    stale = true
    token.value = ''
    user.value = null
    invalidateAuth()
    window.history.replaceState(null, '', sharedToken ? '#/' : '#/login')
    window.location.reload()
    return false
  }
  if (globalThis.window) {
    window.addEventListener('storage', checkSession)
    window.addEventListener('pageshow', checkSession)
    onScopeDispose(() => {
      window.removeEventListener('storage', checkSession)
      window.removeEventListener('pageshow', checkSession)
    })
  }

  function setAuth(t, u) {
    if (!checkSession()) return
    if (!token.value || identity(user.value) !== identity(u)) invalidateAuth()
    token.value = t
    user.value = u
    localStorage.setItem('user', JSON.stringify(u))
    localStorage.setItem('token', t)
    bindDraftOwner(identity(u))
  }

  function logout() {
    if (!checkSession()) return
    token.value = ''
    user.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    invalidateAuth()
  }

  return { token, user, isLoggedIn, setAuth, logout, checkSession }
})
