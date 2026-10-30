import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { invalidateAuth } from '../utils/authSession.js'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('token') || '')
  let persisted = null
  try { persisted = JSON.parse(localStorage.getItem('user') || 'null') }
  catch { localStorage.removeItem('user') }
  const user = ref(persisted && typeof persisted === 'object' && !Array.isArray(persisted) ? persisted : null)
  const isLoggedIn = computed(() => !!token.value)
  const identity = u => u?.userId ?? u?.username ?? null

  function setAuth(t, u) {
    if (!token.value || identity(user.value) !== identity(u)) invalidateAuth()
    token.value = t
    user.value = u
    localStorage.setItem('token', t)
    localStorage.setItem('user', JSON.stringify(u))
  }

  function logout() {
    token.value = ''
    user.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    invalidateAuth()
  }

  return { token, user, isLoggedIn, setAuth, logout }
})
