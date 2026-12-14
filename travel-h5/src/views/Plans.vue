<template>
  <div class="page-container">
    <van-nav-bar title="我的行程" left-text="返回" left-arrow @click-left="goBack" />
    <div class="page-content">
      <article v-for="plan in plans" :key="plan.id" class="card">
        <button type="button" class="plan-summary" :disabled="!!busy" @click="openPlan(plan.id)">
          <span class="destination">
            <strong>{{ plan.city }}</strong>
            <span class="trip-meta">{{ plan.days }} 天 · 保存时合计 ¥{{ plan.totalBudget }}</span>
          </span>
          <van-loading v-if="busy === 'open-' + plan.id" size="18" />
          <van-icon v-else name="arrow" color="#969799" />
        </button>
        <div class="plan-footer">
          <span>更新于 {{ plan.updatedAt?.slice(0, 16).replace('T', ' ') }}</span>
          <van-button type="danger" plain size="small" :disabled="!!busy"
                      :loading="busy === 'delete-' + plan.id" @click="deleting = plan">删除</van-button>
        </div>
      </article>
      <van-loading v-if="busy === 'list'" class="loading-container" />
      <div v-else-if="error" class="load-error" role="alert">
        <p>{{ error }}</p>
        <van-button plain type="primary" :disabled="!!busy" @click="loadPlans">重试</van-button>
      </div>
      <van-empty v-else-if="!plans.length" description="还没有保存的行程">
        <van-button type="primary" round @click="router.push('/')">去规划</van-button>
      </van-empty>
      <van-button v-else-if="!last" block :disabled="!!busy" @click="loadPlans">加载更多</van-button>
    </div>
    <van-dialog v-if="deleting" show title="删除行程" show-cancel-button
                :message="'确定删除“' + deleting.city + ' · ' + deleting.days + '天”吗？删除后无法恢复。'"
                confirm-button-text="确认删除" confirm-button-color="#ee0a24"
                @update:show="deleting = null" @confirm="removePlan(deleting.id)" />
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter, onBeforeRouteLeave } from 'vue-router'
import { showToast } from 'vant'
import { createRequestScope, isCancellation, onAuthInvalidated } from '../utils/authSession.js'
import { requestJson } from '../utils/request.js'

const router = useRouter()
const plans = ref([])
const busy = ref('')
const error = ref('')
const last = ref(true)
const deleting = ref(null)
const scope = createRequestScope()
const PAGE_SIZE = 20
let nextPage = 0

function goBack() {
  if (window.history.state?.back) router.back()
  else router.replace('/profile')
}

async function loadPlans() {
  if (busy.value) return
  const operation = scope.start()
  busy.value = 'list'
  error.value = ''
  try {
    const { data } = await requestJson('/plans?page=' + nextPage + '&size=' + PAGE_SIZE, { signal: operation.signal })
    if (!operation.isCurrent()) return
    if (!Array.isArray(data?.content)) throw new Error('行程列表格式错误')
    const rows = new Map(plans.value.map(plan => [plan.id, plan]))
    for (const plan of data.content) rows.set(plan.id, plan)
    plans.value = [...rows.values()]
    nextPage = data.number + 1
    last.value = data.last
  } catch (e) {
    if (operation.isCurrent() && !isCancellation(e)) error.value = e.message || '行程加载失败'
  } finally {
    if (operation.isCurrent()) busy.value = ''
  }
}

async function openPlan(id) {
  if (busy.value) return
  const operation = scope.start()
  busy.value = 'open-' + id
  try {
    const { data } = await requestJson('/plans/' + id, { signal: operation.signal })
    if (!operation.isCurrent()) return
    if (data?.id !== id || !data.plan?.success) throw new Error('行程数据格式错误')
    sessionStorage.setItem('travelPlan', JSON.stringify({ ...data.plan, _savedId: data.id }))
    router.push('/detail')
  } catch (e) {
    if (operation.isCurrent() && !isCancellation(e)) showToast(e.message || '打开行程失败')
  } finally {
    if (operation.isCurrent()) busy.value = ''
  }
}

async function removePlan(id) {
  if (busy.value) return
  const operation = scope.start()
  busy.value = 'delete-' + id
  try {
    await requestJson('/plans/' + id, { method: 'DELETE', signal: operation.signal })
    if (!operation.isCurrent()) return
    plans.value = plans.value.filter(plan => plan.id !== id)
    let draft
    try { draft = JSON.parse(sessionStorage.getItem('travelPlan')) } catch { /* Unknown draft, leave it intact. */ }
    if (draft?._savedId === id) sessionStorage.removeItem('travelPlan')
    // Refill the partial page, including any gaps left by a previous failed refresh.
    if (!last.value) {
      nextPage = Math.floor(plans.value.length / PAGE_SIZE)
      busy.value = ''
      await loadPlans()
    }
  } catch (e) {
    if (operation.isCurrent() && !isCancellation(e)) showToast(e.message || '删除失败')
  } finally {
    if (operation.isCurrent()) busy.value = ''
  }
}

const unsubscribe = onAuthInvalidated(() => {
  plans.value = []
  deleting.value = null
  error.value = busy.value = ''
  last.value = true
  nextPage = 0
})
onBeforeRouteLeave(() => scope.cancel())
onUnmounted(() => { scope.dispose(); unsubscribe() })
onMounted(loadPlans)
</script>

<style scoped>
.plan-summary, .plan-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.plan-summary {
  width: 100%;
  background: none;
  border: none;
  padding: 0 0 12px;
  text-align: left;
  cursor: pointer;
}
.destination { font-size: 18px; color: #323233; overflow-wrap: anywhere; }
.trip-meta { display: block; margin-top: 6px; font-size: 14px; color: #1989fa; }
.plan-footer { border-top: 1px solid #f2f3f5; padding-top: 10px; font-size: 12px; color: #646566; }
.load-error { text-align: center; padding: 16px; color: #646566; }
</style>
