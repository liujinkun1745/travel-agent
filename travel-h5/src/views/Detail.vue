<template>
  <div class="page-container">
    <van-nav-bar title="行程规划" left-text="返回" left-arrow @click-left="$router.back()"
                 right-text="我的行程" @click-right="router.push('/plans')" />

    <div class="page-content">
      <!-- 加载中 -->
      <div v-if="!planData" class="loading-container">
        <van-loading size="40" vertical>正在生成行程...</van-loading>
      </div>

      <!-- 错误状态 -->
      <div v-else-if="!planData.success" class="card error-card">
        <van-empty description="行程生成失败">
          <template #description>
            <p>{{ planData.error || '未知错误' }}</p>
          </template>
        </van-empty>
        <van-button type="primary" block @click="$router.back()">返回重试</van-button>
      </div>

      <!-- 行程内容 -->
      <template v-else>
        <!-- 行程概览 -->
        <div class="card overview-card">
          <div class="trip-header">
            <h2>{{ planData.city }}</h2>
            <button v-if="report" type="button" class="trip-budget" @click="budgetCard?.scrollIntoView()">
              {{ pricing ? '更新中…' : (report.budgetEstimate.pending ? '已估 ' : '预计 ') + '¥' + report.totalBudget }}
              <van-icon name="arrow-down" />
            </button>
          </div>
          <div class="trip-meta">
            <van-tag type="primary" size="medium">{{ planData.days }}天行程</van-tag>
            <span v-if="planData._dirty">修改尚未保存</span>
            <span v-else-if="planData._savedId">已保存到我的行程</span>
          </div>
          <p v-if="planData.preferences" class="preferences">{{ planData.preferences }}</p>
        </div>

        <!-- 每日行程 -->
        <div class="route-header">
          <h3>每日路线</h3>
          <button v-if="amap.enabled" class="route-switch" type="button" :disabled="!!editing || saving"
                  @click="automatic = !automatic">{{ automatic ? '比较全天顺序' : '逐段推荐 · 高德' }}</button>
          <label v-else>交通方式
            <select v-model="mode" class="route-mode" aria-label="出行方式">
              <option value="transit">公交</option>
              <option value="walking">步行</option>
              <option value="driving">驾车</option>
            </select>
          </label>
        </div>
        <div v-if="amap.enabled && !automatic" class="manual-mode">
          <span>按同一种方式比较全天顺序</span>
          <select v-model="mode" class="route-mode" aria-label="出行方式">
            <option value="walking">步行</option>
            <option value="driving">驾车</option>
            <option value="transit">公交（需百度服务）</option>
          </select>
        </div>
        <p v-if="automatic" class="travel-note">高德地图按天查询路线。保存时记住你选的出行方式，重新打开时会更新路线。</p>
        <div class="trip-collapse">
          <van-collapse v-model="activeDays" accordion>
            <van-collapse-item
              v-for="day in planData.dailyItinerary"
              :key="day.day"
              :name="day.day"
              :readonly="!!editing"
              :title="`第${day.day}天`"
            >
              <div class="day-schedule">
                <DayRouteReview v-if="!automatic && !editing && activeDays === day.day" :day="day"
                                :city="planData.city" :mode="mode" :saving="saving"
                                :settings="routeInputs[day.day]" @settings="updateSettings(day, $event)"
                                @checked="recordRoute(day, $event)" @apply="adoptRoute(day, $event)" />
                <div v-for="([key, label], i) in slots" :key="key" class="schedule-section">
                  <div class="slot-header">
                    <span class="section-label" :class="key">{{ label }}</span>
                  <button v-if="!editing" class="edit-slot" :disabled="saving || !!budgetDraft"
                            @click="editing = { day, key }">调整</button>
                  </div>
                  <SlotEditor v-if="editing?.day === day && editing.key === key" :slot-data="day[key]"
                              @apply="applySlot" @cancel="editing = null" />
                  <SpotItem v-else :data="automatic && summaries[day.day]?.[i - 1] ?
                      { ...day[key], transportation: '' } : slotWithTravel(day, key, automatic ? 'auto' : mode)" />
                  <label v-if="automatic && !editing && places[day.day]?.[i]" class="branch-picker">
                    选择场馆 · 仅用于本次查路线
                    <select v-model="places[day.day][i].selected" :disabled="saving">
                      <option disabled value="">请选择具体场馆</option>
                      <option v-for="name in places[day.day][i].names" :key="name" :value="name">{{ name }}</option>
                    </select>
                  </label>
                  <TripRoute v-if="i < slots.length - 1" v-show="!editing" :city="planData.city" :mode="mode"
                             :automatic="automatic" :active="activeDays === day.day && !editing" :saving="saving"
                             :preferred="day.travelModes?.[key]"
                             @select="rememberMode(day, key, $event)" @summary="updateSummary(day.day, i, $event)"
                             @places="offerPlaces(day.day, i, $event)"
                             :origin="placeName(day, i)" :destination="placeName(day, i + 1)"
                             :start-point="currentRoute(day, mode)?.points?.[i]"
                             :end-point="currentRoute(day, mode)?.points?.[i + 1]"
                             :first-stop="planData.dailyItinerary[0].morning.spot" />
                </div>
                <p v-if="automatic && !editing && dayTotal(day)" class="trip-total">{{ dayTotal(day) }}</p>
              </div>
            </van-collapse-item>
          </van-collapse>
        </div>

        <!-- 预算明细 -->
        <div ref="budgetCard" id="budget" class="card budget-card">
          <form v-if="budgetDraft" @submit.prevent="applyBudget">
            <h3 class="section-title">调整全团预算</h3>
            <van-field v-model="budgetDraft.limit" class="budget-limit" type="number" label="预算上限" placeholder="所有人合计（元）" />
            <BudgetOptions v-model="budgetDraft.options" :days="planData.days" />
            <p class="travel-note">仅重算费用，行程安排保持不变。</p>
            <div class="budget-actions">
              <van-button round native-type="button" @click="budgetDraft = null">取消</van-button>
              <van-button round class="apply-budget" type="primary" native-type="submit">更新估算</van-button>
            </div>
          </form>
          <BudgetTable v-else-if="report" :report="report" :busy="pricing" :disabled="!!editing || saving"
                       :legacy="planData.budgetLimit == null" @edit="editBudget" />
          <div v-else-if="pricingError" role="alert" class="pricing-error">
            <p>{{ pricingError }}</p>
            <van-button size="small" round @click="refreshBudget">重新估算</van-button>
          </div>
          <van-loading v-else size="18">正在按行程核算费用…</van-loading>
        </div>

        <div v-if="reminders.length" class="card tips-card">
          <h3 class="section-title">出行提醒</h3>
          <ul id="trip-reminders" class="tips-list">
            <li v-for="(tip, i) in reminders" :key="tip.text" :hidden="i >= 3 && !showAllReminders">
              <span v-if="tip.day" class="tip-day">第{{ tip.day }}天</span>{{ tip.body }}
            </li>
          </ul>
          <button v-if="reminders.length > 3" type="button" class="more-tips" aria-controls="trip-reminders"
                  :aria-expanded="showAllReminders" @click="showAllReminders = !showAllReminders">
            {{ showAllReminders ? '收起' : '展开其余 ' + (reminders.length - 3) + ' 条提醒' }}
            <van-icon :name="showAllReminders ? 'arrow-up' : 'arrow-down'" />
          </button>
        </div>
      </template>
    </div>

    <!-- 底部按钮 -->
    <div class="detail-footer" v-if="planData && planData.success">
      <van-button class="save-plan" type="primary" plain round :loading="saving"
                  :disabled="!priceReady || alreadySaved" @click="savePlan">
        {{ alreadySaved ? '已保存' : planData._savedId ? '保存修改' : '保存行程' }}
      </van-button>
      <van-button class="consult-plan" type="primary" round :disabled="!priceReady" @click="handleConsult">
        咨询 AI 助手
      </van-button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter, onBeforeRouteLeave } from 'vue-router'
import SpotItem from '../components/SpotItem.vue'
import SlotEditor from '../components/SlotEditor.vue'
import TripRoute from '../components/TripRoute.vue'
import DayRouteReview from '../components/DayRouteReview.vue'
import { currentRoute, slotWithTravel, applyOrder, validOrder, labels, timeText } from '../utils/dayRoute.js'
import { amap } from '../utils/amap.js'
import BudgetTable from '../components/BudgetTable.vue'
import BudgetOptions from '../components/BudgetOptions.vue'
import { useTripBudget } from '../utils/tripBudget.js'
import { buildPlanContext, planReminders, slots } from '../utils/planContext.js'
import { createRequestScope, isCancellation, onAuthInvalidated } from '../utils/authSession.js'
import { requestJson } from '../utils/request.js'
import { showToast } from 'vant'

const router = useRouter()

const planData = ref(null)
const activeDays = ref(1)
const mode = ref('transit')
const automatic = ref(false)
const summaries = ref({})
const places = ref({})
const routeInputs = ref({})
const editing = ref(null)
const saving = ref(false)
const budgetCard = ref(null)
const budgetDraft = ref(null)
const { report, busy: pricing, error: pricingError, refresh: refreshBudget } =
  useTripBudget(planData, summaries, automatic, mode)
const priceReady = computed(() => report.value && !pricing.value && !editing.value && !saving.value && !budgetDraft.value)
const alreadySaved = computed(() => !!planData.value?._savedId && !planData.value._dirty)
const showAllReminders = ref(false)
const reminders = computed(() => {
  const { tips, warnings } = planReminders(planData.value)
  const days = planData.value?.dailyItinerary || []
  return [...tips, ...warnings].map(text => {
    const prefix = text.match(/^第\s*(\d+)\s*天[：:\s]*(.+)$/)
    if (prefix && days.some(d => d.day === Number(prefix[1]))) {
      return { text, body: prefix[2], day: Number(prefix[1]), specific: true }
    }
    const dated = /第\s*[\d一二三四五六七八九十]+\s*天/.test(text)
    const matches = days.filter(day => slots.some(([key]) => {
      const spot = day[key]?.spot
      return spot?.length >= 2 && text.includes(spot)
    }))
    // Don't infer a day for shared stops, or add a second label to a dated reminder.
    const day = !dated && matches.length === 1 ? matches[0].day : null
    return { text, body: text, day, specific: dated || matches.length > 0 }
  }).sort((a, b) => Number(b.specific) - Number(a.specific))
})
const saveScope = createRequestScope()
const unsubscribe = onAuthInvalidated(() => {
  saving.value = false
  planData.value = editing.value = null
})
onBeforeRouteLeave(() => {
  if (saving.value) {
    showToast('行程保存中，请稍候')
    return false
  }
})
onUnmounted(() => { saveScope.dispose(); unsubscribe() })

onMounted(() => {
  // 从 sessionStorage 获取行程数据
  const stored = sessionStorage.getItem('travelPlan')
  if (stored) {
    try {
      planData.value = JSON.parse(stored)
      automatic.value = amap.enabled && planData.value.routeMode === 'auto'
      if (labels[planData.value.routeMode]) mode.value = planData.value.routeMode
      else if (amap.enabled) mode.value = 'walking'
    } catch {
      planData.value = { success: false, error: '数据解析失败' }
    }
  } else {
    planData.value = { success: false, error: '未找到行程数据' }
  }
})

function offerPlaces(number, leg, {index, names}) {
  if (![0, 1].includes(index) || !Array.isArray(names)) return
  places.value[number] ||= {}
  places.value[number][leg + index] ||= {names, selected: ''}
}

function placeName(day, i) {
  const selection = automatic.value && places.value[day.day]?.[i]?.selected
  return selection || day[slots[i][0]].spot
}

function updateSummary(day, index, summary) {
  summaries.value[day] ||= {}
  summaries.value[day][index] = summary
}

function editBudget() {
  budgetDraft.value = { limit: String(report.value.budgetLimit), options: { ...report.value.budgetOptions } }
}

function applyBudget() {
  const {limit, options} = budgetDraft.value
  if (!/^\d+(\.\d{1,2})?$/.test(limit) || +limit < 100 || +limit > 1000000) {
    showToast('请输入100至100万元的预算，最多两位小数')
    return
  }
  Object.assign(planData.value, {budgetLimit: +limit, budgetOptions: options, _dirty: true})
  budgetDraft.value = null
  sessionStorage.setItem('travelPlan', JSON.stringify(planData.value))
}

function dayTotal(day) {
  const parts = summaries.value[day.day]
  if (!parts?.[0] || !parts?.[1]) return ''
  const time = timeText(parts[0].seconds + parts[1].seconds)
  const costs = [parts[0], parts[1]].map(leg => leg.mode === 'walking' ? 0 : leg.cost)
  const fare = planData.value.budgetOptions?.people > 1 ? ' · 全团费用见预算明细'
    : costs.every(Number.isFinite) ? ' · 参考费用 ¥' + +(costs[0] + costs[1]).toFixed(2) : ''
  return '站间交通约 ' + time + fare + '（不含酒店往返）'
}

function rememberMode(day, key, value) {
  if (saving.value || editing.value) return
  day.travelModes = { ...day.travelModes, [key]: value }
  planData.value.routeMode = 'auto'
  planData.value._dirty = true
  sessionStorage.setItem('travelPlan', JSON.stringify(planData.value))
}

function duplicateWarning(day) {
  const stops = slots.map(([key]) => day[key].spot)
  const repeated = stops.find((stop, i) => stops.indexOf(stop) !== i)
  return repeated && `第${day.day}天的多个时段安排了「${repeated}」，请确认是否需要连续游览或再次前往。`
}

function updateSettings(day, settings) {
  routeInputs.value[day.day] = settings
  const route = currentRoute(day)
  if (!route || ((route.base || '') === settings.base && route.locked.join() === settings.locked.join())) return
  delete day.route
  planData.value._dirty = true
  sessionStorage.setItem('travelPlan', JSON.stringify(planData.value))
}

function recordRoute(day, route) {
  if (saving.value || editing.value) return
  day.route = route
  planData.value.routeMode = mode.value
  planData.value._dirty = true
  sessionStorage.setItem('travelPlan', JSON.stringify(planData.value))
}

function adoptRoute(day, route) {
  if (saving.value || editing.value || route !== currentRoute(day, mode.value) || !validOrder(route)) return
  applyOrder(day, route)
  delete day.travelModes
  delete summaries.value[day.day]
  delete places.value[day.day]
  recordRoute(day, day.route)
}

function applySlot(slot) {
  const { day, key } = editing.value
  const plan = planData.value
  const previous = duplicateWarning(day)
  if (day.route && (slot.spot !== day[key].spot || slot.description !== day[key].description)) {
    routeInputs.value[day.day] = { base: day.route.base, locked: day.route.locked }
    delete day.route
  }
  if (slot.spot !== day[key].spot) {
    const index = slots.findIndex(([name]) => name === key)
    delete places.value[day.day]?.[index]
    for (const i of [index - 1, index]) {
      if (i < 0 || i >= slots.length - 1) continue
      delete day.travelModes?.[slots[i][0]]
      delete summaries.value[day.day]?.[i]
    }
    const next = slots[slots.findIndex(([name]) => name === key) + 1]
    if (next) day[next[0]].transportation = '出发地点已变更，请重新查路线'
  }
  day[key] = slot
  plan._dirty = true
  plan.warnings = (plan.warnings || []).filter(text => text !== previous)
  editing.value = null
  sessionStorage.setItem('travelPlan', JSON.stringify(plan))
}

async function savePlan() {
  if (!priceReady.value || alreadySaved.value) return
  // Save the aggregate and preferences only. Reopening obtains fresh route estimates.
  const { _savedId, _dirty, budgetEstimate, ...plan } = { ...planData.value, ...report.value }
  const operation = saveScope.start()
  saving.value = true
  try {
    const { data } = await requestJson(_savedId ? '/plans/' + _savedId : '/plans', {
      method: _savedId ? 'PUT' : 'POST', body: JSON.stringify({ plan }), signal: operation.signal, timeout: 15000
    })
    if (!operation.isCurrent()) return
    planData.value = { ...plan, _savedId: data.id }
    sessionStorage.setItem('travelPlan', JSON.stringify(planData.value))
    showToast('已保存到我的行程')
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '保存失败，请重试')
  } finally {
    if (operation.isCurrent()) saving.value = false
  }
}

function handleConsult() {
  try {
    sessionStorage.setItem('chatContext', buildPlanContext({ ...planData.value, ...report.value }))
    router.push('/chat')
  } catch (error) { showToast(error.message) }
}
</script>

<style scoped>
.overview-card {
  margin-bottom: 16px;
}

.trip-header {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
  justify-content: space-between;
  align-items: center;
}

.trip-header h2 {
  font-size: 20px;
  color: #323233;
  margin: 0;
}

.trip-budget {
  border: 0;
  background: none;
  padding: 8px 0;
  cursor: pointer;
  font-size: 15px;
  color: #086bc1;
  font-weight: 600;
}
.budget-card { scroll-margin-top: 60px; }
.budget-actions { display: flex; gap: 12px; }
.budget-actions button { flex: 1; }
.pricing-error { font-size: 14px; line-height: 1.6; color: #915207; }

.trip-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: #646566;
  margin-top: 8px;
}

.preferences {
  margin: 12px 0 0;
  color: #646566;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.route-header, .slot-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.route-header { color: #646566; font-size: 13px; margin: 18px 0 10px; }
.route-header h3 { margin: 0; color: #323233; font-size: 17px; }
.route-switch { color: #086bc1; background: none; border: 0; padding: 12px 0 12px 12px; }
.travel-note, .manual-mode, .trip-total { font-size: 12px; color: #536a7b; line-height: 1.6; margin: 0 0 12px; }
.manual-mode { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 4px; }
.trip-total { background: #f1f7fb; border-radius: 10px; padding: 10px 12px; color: #22506d; font-size: 13px; }
.branch-picker { display: block; margin: 0 0 12px; color: #42586b; font-size: 13px; }
.branch-picker select { margin-top: 6px; width: 100%; padding: 8px; min-height: 44px; border: 1px solid #b5d7f6;
  color: #086bc1; background: white; border-radius: 8px; }
.route-mode, .edit-slot {
  padding: 6px 10px;
  color: #086bc1;
  border: none;
  background: white;
  border-radius: 6px;
}
.day-schedule, .trip-header { overflow-wrap: anywhere; }

.trip-collapse {
  margin-bottom: 16px;
}

.day-schedule {
  padding: 8px 0;
}

.schedule-section {
  margin-bottom: 16px;
}

.schedule-section:last-child {
  margin-bottom: 0;
}

.section-label {
  font-size: 14px;
  font-weight: 600;
  padding: 4px 8px;
  border-radius: 4px;
  display: inline-block;
  margin-bottom: 8px;
}

.section-label.morning {
  background: #fff7e6;
  color: #fa8c16;
}

.section-label.afternoon {
  background: #e6f7ff;
  color: #1890ff;
}

.section-label.evening {
  background: #f6ffed;
  color: #52c41a;
}

.budget-card,
.tips-card {
  margin-bottom: 16px;
}

.tips-list {
  list-style: none;
  padding: 0;
  margin: 0;
}

.tips-list li {
  padding: 8px 0;
  color: #42586b;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  border-bottom: 1px solid #f5f5f5;
}

.tips-list li:last-child {
  border-bottom: none;
}

.tip-day {
  display: inline-block;
  margin-right: 6px;
  padding: 0 6px;
  border-radius: 4px;
  background: #edf6ff;
  color: #086bc1;
  font-size: 13px;
  font-weight: 600;
}

.more-tips {
  width: 100%;
  min-height: 44px;
  background: none;
  border: 0;
  color: #086bc1;
  font-size: 14px;
  cursor: pointer;
}

.detail-footer {
  display: flex;
  box-sizing: border-box;
  gap: 12px;
  position: fixed;
  bottom: 0;
  left: 50%;
  transform: translateX(-50%);
  padding: 12px 16px;
  background: #fff;
  box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.05);
  max-width: 480px;
  width: 100%;
}
.detail-footer .van-button { flex: 1; }

.error-card {
  text-align: center;
  padding: 40px 16px;
}
</style>
