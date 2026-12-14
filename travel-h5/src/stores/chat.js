import { defineStore } from 'pinia'
import { ref, onScopeDispose } from 'vue'
import { onAuthInvalidated } from '../utils/authSession.js'

const newSessionId = () => 'chat_' + (globalThis.crypto?.randomUUID?.() || Date.now() + '_' + Math.random().toString(36).slice(2, 11))

export const useChatStore = defineStore('chat', () => {
  const messages = ref([])
  const isStreaming = ref(false)
  const userAvatar = ref('https://img.yzcdn.cn/vant/cat.jpeg')
  const userName = ref('游客')
  const sessionId = ref(newSessionId())
  const sessions = ref([])
  const historyPage = ref(-1)
  const historyLast = ref(true)
  let messageSequence = 0

  function addMessage(role, content, timestamp = Date.now()) {
    const id = Date.now() + '_' + messageSequence++
    messages.value.push({ id, role, content, timestamp })
    return id
  }
  function updateMessage(id, update) {
    const index = messages.value.findIndex(message => message.id === id)
    if (index !== -1) messages.value[index] = { ...messages.value[index], ...update }
  }
  function clearMessages() { messages.value = [] }
  function startSession(id = newSessionId()) {
    clearMessages()
    isStreaming.value = false
    sessionId.value = id
  }
  function clearPrivateState() {
    startSession()
    sessions.value = []
    historyPage.value = -1
    historyLast.value = true
    userName.value = '游客'
  }
  onScopeDispose(onAuthInvalidated(clearPrivateState))
  return { messages, isStreaming, userAvatar, userName, sessionId, sessions, historyPage, historyLast,
    addMessage, updateMessage, clearMessages, startSession, clearPrivateState }
})
