import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../src/stores/auth.js'
import { useChatStore } from '../src/stores/chat.js'

function storage() {
  const values = new Map()
  return { getItem: key => values.get(key) ?? null, setItem: (k, v) => values.set(k, String(v)), removeItem: k => values.delete(k) }
}
function setup() {
  globalThis.localStorage = storage()
  globalThis.sessionStorage = storage()
  setActivePinia(createPinia())
}

test('corrupt persisted user JSON cannot prevent app initialization', () => {
  setup()
  localStorage.setItem('user', '{broken')
  assert.doesNotThrow(() => useAuthStore())
})

test('account transition and logout clear private chat and plan state', () => {
  setup()
  const auth = useAuthStore()
  const chat = useChatStore()
  auth.setAuth('a', { userId: 1 })
  chat.addMessage('ai', 'private')
  sessionStorage.setItem('travelPlan', 'private')
  sessionStorage.setItem('chatContext', 'private')
  auth.setAuth('b', { userId: 2 })
  assert.deepEqual(chat.messages, [])
  assert.equal(sessionStorage.getItem('travelPlan'), null)
  assert.equal(sessionStorage.getItem('chatContext'), null)
  chat.addMessage('user', 'another private message')
  auth.logout()
  assert.deepEqual(chat.messages, [])
  assert.equal(auth.isLoggedIn, false)
})

test('initial chat state also works on HTTP browsers without randomUUID', () => {
  setup()
  const original = crypto.randomUUID
  crypto.randomUUID = undefined
  try { assert.doesNotThrow(() => useChatStore()) }
  finally { crypto.randomUUID = original }
})
