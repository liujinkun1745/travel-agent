<template>
  <div class="page-container chat-page">
    <van-nav-bar title="AI 对话" :fixed="true" :placeholder="true">
      <template #left>
        <van-icon name="clock-o" size="22" @click="openHistory" />
      </template>
      <template #right>
        <van-icon name="add-o" size="22" @click="startNewSession" />
      </template>
    </van-nav-bar>

    <!-- 空状态 -->
    <div class="chat-container" v-if="chatStore.messages.length === 0 && !chatStore.isStreaming">
      <div class="chat-empty">
        <div class="empty-icon">💬</div>
        <p class="empty-text">有什么旅游问题，尽管问我</p>
        <div class="quick-questions" :key="quickPage">
          <div
            v-for="(q, idx) in displayedQuestions"
            :key="q"
            class="quick-card"
            :style="{ animationDelay: idx * 0.06 + 's' }"
            @click="sendMessage(q)"
          >
            <span class="quick-text">{{ q }}</span>
          </div>
          <div class="quick-dots">
            <span v-for="i in quickPages" :key="i"
                  class="quick-dot" :class="{ active: i === quickPage }"
                  @click="quickPage = i"></span>
          </div>
        </div>
      </div>
    </div>

    <!-- 消息列表 -->
    <div class="chat-container" v-else ref="messageList" id="message-list">
      <div class="message-list">
        <template v-for="msg in chatStore.messages" :key="msg.id">
          <ChatBubble :message="msg" :is-streaming="chatStore.isStreaming" @favorite="addFavorite" />
        </template>

        <!-- 流式接收指示器 -->
        <div v-if="chatStore.isStreaming" class="streaming-indicator">
          <van-loading size="16" type="spinner" />
          <span>AI 正在思考中</span>
        </div>
      </div>
    </div>

    <!-- 底部输入区域 -->
    <div class="chat-input-area">
      <div class="input-row">
        <input
          v-model="inputMessage"
          class="chat-input"
          placeholder="输入你的问题..."
          @keydown="onKeyDown"
          :disabled="chatStore.isStreaming"
          autocomplete="off"
        />
        <button
          class="send-btn"
          :disabled="!inputMessage.trim() || chatStore.isStreaming"
          @click="sendMessage()"
        >
          发送
        </button>
      </div>
    </div>

    <!-- 历史会话弹窗 -->
    <van-popup v-model:show="showHistory" position="right" :style="{ width: '80%', height: '100%' }">
      <div class="history-panel">
        <h3>历史会话</h3>
        <van-button size="small" type="primary" block @click="startNewSession" style="margin-bottom: 12px">
          新建对话
        </van-button>
        <van-loading v-if="historyLoading" class="loading-container" />
        <van-empty v-if="!historyLoading && sessions.length === 0" description="暂无历史会话" />
        <div v-for="s in sessions" :key="s.sessionId" class="history-item"
             @click="loadSession(s.sessionId)">
          <div class="history-text">{{ s.lastMessage }}</div>
          <div class="history-time">{{ s.lastTime?.substring(0, 16) }}</div>
          <span class="history-del" @click.stop="deleteSession(s.sessionId)">✕</span>
        </div>
        <van-button v-if="!chatStore.historyLast" block size="small" :loading="historyLoading"
                    @click="loadSessions(true)">加载更多</van-button>
      </div>
    </van-popup>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useChatStore } from '../stores/chat.js'
import { createRequestScope, isCancellation, onAuthInvalidated } from '../utils/authSession.js'
import { requestJson, requestStream } from '../utils/request.js'
import { showToast } from 'vant'
import ChatBubble from '../components/ChatBubble.vue'

const chatStore = useChatStore()
const inputMessage = ref('')
const messageList = ref(null)
const showHistory = ref(false)
const historyLoading = ref(false)
const sessions = computed(() => chatStore.sessions)
const streamScope = createRequestScope()
const messagesScope = createRequestScope()
const historyScope = createRequestScope()
const actionScope = createRequestScope()
let activeAI = null

const quickQuestions = [
  '🏯 北京三日游攻略', '🐼 成都必去景点推荐', '🌃 上海有哪些特色美食', '🏛️ 西安兵马俑怎么玩',
  '🌊 三亚适合几月份去', '🏔️ 丽江大理自由行路线', '🍜 重庆火锅哪家好', '🎒 一个人旅行注意事项'
]
const PAGE_SIZE = 4
const quickPage = ref(1)
const quickPages = Math.ceil(quickQuestions.length / PAGE_SIZE)
const displayedQuestions = computed(() => quickQuestions.slice((quickPage.value - 1) * PAGE_SIZE, quickPage.value * PAGE_SIZE))
let quickTimer

function cancelPending() {
  streamScope.cancel()
  messagesScope.cancel()
  historyScope.cancel()
  actionScope.cancel()
  if (activeAI) chatStore.updateMessage(activeAI, { status: 'cancelled' })
  activeAI = null
  chatStore.isStreaming = false
  historyLoading.value = false
}
const unsubscribe = onAuthInvalidated(() => {
  cancelPending()
  inputMessage.value = ''
  showHistory.value = false
})
onBeforeRouteLeave(cancelPending)
onUnmounted(() => {
  clearInterval(quickTimer)
  cancelPending()
  for (const scope of [streamScope, messagesScope, historyScope, actionScope]) scope.dispose()
  unsubscribe()
})
onMounted(() => {
  loadSessions()
  quickTimer = setInterval(() => { quickPage.value = quickPage.value >= quickPages ? 1 : quickPage.value + 1 }, 4000)
  const context = sessionStorage.getItem('chatContext')
  if (context) {
    sessionStorage.removeItem('chatContext')
    chatStore.startSession()
    sendMessage(context)
  }
})

async function loadSessions(loadMore = false) {
  if (loadMore && (historyLoading.value || chatStore.historyLast)) return
  const operation = historyScope.start()
  const page = loadMore ? chatStore.historyPage + 1 : 0
  historyLoading.value = true
  try {
    const result = await requestJson('/chat/sessions?page=' + page + '&size=20', { signal: operation.signal })
    if (!operation.isCurrent()) return
    const data = result.data
    if (!Array.isArray(data?.content)) throw new Error('历史会话格式错误')
    chatStore.sessions = loadMore ? [...chatStore.sessions, ...data.content.filter(row => !chatStore.sessions.some(old => old.sessionId === row.sessionId))] : data.content
    chatStore.historyPage = data.number
    chatStore.historyLast = data.last
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '加载历史失败')
  } finally {
    if (operation.isCurrent()) historyLoading.value = false
  }
}

async function loadSession(sessionId) {
  cancelPending()
  chatStore.startSession(sessionId)
  const operation = messagesScope.start()
  try {
    const result = await requestJson('/chat/sessions/' + encodeURIComponent(sessionId) + '/messages', { signal: operation.signal })
    if (!operation.isCurrent()) return
    for (const message of result.data || []) {
      chatStore.addMessage(message.role, message.content, Date.parse(message.createdAt))
    }
    showHistory.value = false
    scrollToBottom()
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '加载历史失败')
  }
}

function openHistory() { loadSessions(); showHistory.value = true }
async function deleteSession(sessionId) {
  const operation = actionScope.start()
  try {
    await requestJson('/chat/sessions/' + encodeURIComponent(sessionId), { method: 'DELETE', signal: operation.signal })
    if (!operation.isCurrent()) return
    if (chatStore.sessionId === sessionId) startNewSession()
    loadSessions()
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '删除失败')
  }
}
function startNewSession() {
  cancelPending()
  chatStore.startSession()
  showHistory.value = false
}
async function addFavorite(message) {
  if (message.status && message.status !== 'complete') return
  const index = chatStore.messages.findIndex(m => m.id === message.id)
  const question = index > 0 && chatStore.messages[index - 1].role === 'user' ? chatStore.messages[index - 1].content : ''
  const operation = actionScope.start()
  try {
    await requestJson('/favorites', { method: 'POST', body: JSON.stringify({ question, answer: message.content }), signal: operation.signal })
    if (operation.isCurrent()) showToast('已收藏')
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '收藏失败')
  }
}
async function scrollToBottom() {
  await nextTick()
  const el = messageList.value
  if (el) el.scrollTop = el.scrollHeight
}
async function sendMessage(message) {
  const text = (typeof message === 'string' ? message : inputMessage.value).trim()
  if (!text || chatStore.isStreaming) return
  messagesScope.cancel()
  const operation = streamScope.start()
  const sessionId = chatStore.sessionId
  inputMessage.value = ''
  chatStore.addMessage('user', text)
  const id = chatStore.addMessage('ai', '')
  activeAI = id
  chatStore.updateMessage(id, { status: 'streaming' })
  chatStore.isStreaming = true
  scrollToBottom()
  let answer = ''
  try {
    await requestStream('/travel/chat', {
      method: 'POST', body: JSON.stringify({ message: text, sessionId }), signal: operation.signal
    }, { mode: 'chat', onEvent: event => {
      if (!operation.isCurrent()) return
      if (event.type === 'chunk' && typeof event.content === 'string') {
        answer += event.content
        chatStore.updateMessage(id, { content: answer })
        scrollToBottom()
      }
    } })
    if (!operation.isCurrent()) return
    chatStore.updateMessage(id, { status: 'complete' })
    loadSessions()
  } catch (error) {
    if (!operation.isCurrent()) return
    chatStore.updateMessage(id, { status: 'failed', error: error.message || '回复失败，请重试' })
    if (!isCancellation(error)) showToast(error.message || '回复失败，请重试')
  } finally {
    if (operation.isCurrent()) {
      activeAI = null
      chatStore.isStreaming = false
      scrollToBottom()
    }
  }
}
function onKeyDown(event) {
  if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); sendMessage() }
}
</script>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  padding-bottom: 50px;
}

/* 固定导航栏对齐页面宽度 */
.chat-page :deep(.van-nav-bar) {
  max-width: 480px;
  margin: 0 auto;
}

.chat-container {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  padding-bottom: 60px;
}

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
}

.empty-icon {
  font-size: 64px;
  margin-bottom: 12px;
}

.empty-text {
  color: #999;
  font-size: 15px;
  margin-bottom: 28px;
}

/* 快捷提问卡片 */
.quick-questions {
  width: 100%;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 0 4px;
}

.quick-card {
  padding: 12px 10px;
  background: #fff;
  border-radius: 10px;
  border: 1px solid #ebedf0;
  cursor: pointer;
  transition: all 0.2s ease;
  animation: fade-in-up 0.35s ease forwards;
  opacity: 0;
  text-align: center;
}

.quick-card:active {
  background: #f0f8ff;
  border-color: #1989fa;
  transform: scale(0.97);
}

.quick-text {
  font-size: 13px;
  color: #323233;
  line-height: 1.4;
}

/* 快捷提问分页圆点 */
.quick-dots {
  grid-column: 1 / -1;
  display: flex;
  justify-content: center;
  gap: 6px;
  margin-top: 4px;
}

.quick-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #ddd;
  cursor: pointer;
  transition: all 0.2s;
}

.quick-dot.active {
  background: #1989fa;
  width: 16px;
  border-radius: 3px;
}

.message-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.streaming-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  color: #999;
  font-size: 14px;
}

/* 输入区域 */
.chat-input-area {
  position: fixed;
  bottom: 50px;
  left: max(0px, calc((100% - 480px) / 2));
  right: max(0px, calc((100% - 480px) / 2));
  background: #fff;
  padding: 10px 12px;
  padding-bottom: max(10px, env(safe-area-inset-bottom));
  box-shadow: 0 -2px 12px rgba(0, 0, 0, 0.06);
  border-radius: 16px 16px 0 0;
}

.input-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.chat-input {
  flex: 1;
  height: 38px;
  padding: 0 14px;
  border: 1.5px solid #e0e0e0;
  border-radius: 19px;
  font-size: 14px;
  outline: none;
  background: #f5f5f5;
  transition: border-color 0.2s, background 0.2s;
  color: #323233;
}

.chat-input:focus {
  border-color: #1989fa;
  background: #fff;
}

.chat-input::placeholder {
  color: #bbb;
}

.chat-input:disabled {
  opacity: 0.5;
}

.send-btn {
  flex-shrink: 0;
  height: 38px;
  padding: 0 18px;
  border: none;
  border-radius: 19px;
  background: #1989fa;
  color: #fff;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: opacity 0.2s, transform 0.1s;
}

.send-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.send-btn:not(:disabled):active {
  transform: scale(0.95);
  opacity: 0.8;
}

/* 历史会话面板 */
.history-panel {
  padding: 16px;
}

.history-panel h3 {
  font-size: 18px;
  margin-bottom: 16px;
}

.history-item {
  padding: 14px 12px;
  border-bottom: 1px solid #f5f5f5;
  cursor: pointer;
  position: relative;
}

.history-item:hover {
  background: #f7f8fa;
}

.history-del {
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  width: 22px;
  height: 22px;
  line-height: 22px;
  text-align: center;
  font-size: 12px;
  color: #ccc;
  border-radius: 50%;
  background: #f5f5f5;
  transition: all 0.2s;
}

.history-del:hover {
  color: #fff;
  background: #ee0a24;
}

.history-text {
  font-size: 14px;
  color: #323233;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-time {
  font-size: 12px;
  color: #999;
  margin-top: 4px;
}
</style>
