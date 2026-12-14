<template>
  <div class="page-container">
    <van-nav-bar title="智能旅游助手" :fixed="true" right-text="我的行程" @click-right="router.push('/plans')" />

    <div class="page-content" style="padding-top: 56px">
      <!-- 规划表单 -->
      <div class="card">
        <h2 class="section-title">规划你的旅行</h2>

        <div class="city-field-wrapper">
          <van-field
            v-model="form.city"
            label="目的地"
            placeholder="输入城市名称（如：张家界、黄山）"
            @focus="onCityFocus"
            @input="onCityInput"
            @blur="onCityBlur"
          />
          <!-- 城市联想下拉框 -->
          <div class="city-suggestions" v-show="showSuggestions && suggestions.length > 0">
            <div
              v-for="city in suggestions"
              :key="city"
              class="suggestion-item"
              @mousedown.prevent="selectSuggestion(city)"
            >
              {{ city }}
            </div>
          </div>
        </div>

        <van-field
          v-model.number="form.budget"
          type="number"
          label="总预算"
          placeholder="所有人合计上限（元）"
        >
          <template #extra>元</template>
        </van-field>

        <van-field
          v-model.number="form.days"
          type="digit"
          label="天数"
          placeholder="请输入旅行天数"
        >
          <template #extra>天</template>
        </van-field>

        <van-field
          v-model="form.preferences"
          label="旅行偏好"
          type="textarea"
          rows="2"
          maxlength="500"
          placeholder="选填，如带父母出游，少走路，喜欢博物馆"
        />

        <BudgetOptions v-model="form.budgetOptions" :days="form.days" :disabled="showProgress" />
        <p v-if="amap.enabled" class="map-notice auto-travel">
          <strong><van-icon name="guide-o" /> 公交优先 · 逐段推荐</strong>
          展开当天行程时，高德地图会根据景点名称查询路线，比较公交、步行和打车。
        </p>
        <label v-else class="map-choice">生成时核对交通
          <select class="plan-route-mode" v-model="form.routeMode">
            <option value="">稍后按天查</option>
            <option value="walking">步行</option>
            <option value="driving">驾车</option>
            <option value="transit">公交（需百度服务）</option>
          </select>
        </label>
        <p v-if="!amap.enabled && form.routeMode" class="map-notice">按天核对地点与耗时，保留原顺序供比较。地图服务会收到地点查询并可能记录请求，长行程可分天补查。</p>

        <p v-if="planError" class="plan-error" role="alert">{{ planError }}</p>
        <van-button
          type="primary"
          block
          round
          :disabled="showProgress"
          :loading="showProgress"
          loading-text="规划中..."
          class="common-button primary-button"
          style="margin-top: 16px"
          @click="handleSubmit"
        >
          {{ planError ? '重新规划' : '开始规划' }}
        </van-button>
        <button class="sample-plan" :disabled="showProgress" @click="openSample">
          预览北京一日游示例 · 不调用 AI
        </button>
      </div>

      <!-- 热门目的地（动态轮换） -->
      <div class="card">
        <h2 class="section-title">热门目的地</h2>
        <div class="city-grid" :key="rotateKey">
          <div
            v-for="(city, idx) in hotCities"
            :key="city"
            class="city-card"
            :style="{ animation: `fade-in-up 0.45s ease forwards ${idx * 0.08}s` }"
            @click="selectCity(city)"
          >
            <span class="city-name">{{ city }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 规划进度遮罩 -->
    <van-overlay :show="showProgress" class="progress-overlay" :duration="0.3">
      <div class="progress-card">
        <div class="progress-icon">✈️</div>
        <div class="progress-title">正在为你规划行程</div>
        <div class="progress-message">{{ progressMessage }}</div>
        <!-- 三点跳动 -->
        <div class="progress-dots">
          <span
            v-for="i in 3"
            :key="i"
            class="dot"
            :style="{ animationDelay: (i - 1) * 0.2 + 's' }"
          ></span>
        </div>
        <!-- 彩虹进度条 -->
        <div class="progress-bar-track">
          <div class="progress-bar-fill"></div>
        </div>
      </div>
    </van-overlay>
  </div>
</template>

<script setup>
import { reactive, ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { showToast } from 'vant'
import { onBeforeRouteLeave } from 'vue-router'
import { createRequestScope, isCancellation, onAuthInvalidated } from '../utils/authSession.js'
import { requestStream } from '../utils/request.js'
import sample from '../samplePlan.js'
import BudgetOptions from '../components/BudgetOptions.vue'
import { amap } from '../utils/amap.js'

const router = useRouter()
const planScope = createRequestScope()
const unsubscribeAuth = onAuthInvalidated(() => { showProgress.value = false })
onBeforeRouteLeave(() => { planScope.cancel(); showProgress.value = false })

// 支持的城市列表（含省会和热门旅游城市，约 120 个）
const cities = [
  '北京', '上海', '广州', '深圳', '成都', '杭州', '西安', '重庆',
  '南京', '武汉', '苏州', '长沙', '天津', '郑州', '济南', '青岛',
  '大连', '沈阳', '哈尔滨', '长春', '福州', '厦门', '南昌', '合肥',
  '昆明', '贵阳', '南宁', '桂林', '海口', '三亚', '丽江', '大理',
  '兰州', '乌鲁木齐', '拉萨', '呼和浩特', '太原', '石家庄',
  '张家界', '黄山', '九寨沟', '敦煌', '张家口', '秦皇岛', '承德',
  '洛阳', '开封', '泰山', '曲阜', '蓬莱', '威海', '烟台',
  '凤凰', '岳阳', '衡山', '婺源', '景德镇', '庐山', '井冈山',
  '黄龙', '峨眉山', '乐山', '稻城', '色达', '都江堰', '青城山',
  '香格里拉', '西双版纳', '腾冲', '泸沽湖', '梅里雪山',
  '阳朔', '北海', '涠洲岛', '德天瀑布',
  '延安', '华山', '壶口瀑布',
  '嘉峪关', '张掖', '天水',
  '西宁', '青海湖', '茶卡盐湖',
  '银川', '中卫', '沙坡头',
  '喀纳斯', '吐鲁番', '伊犁',
  '漠河', '雪乡', '长白山', '镜泊湖',
  '呼伦贝尔', '满洲里', '阿尔山', '锡林郭勒',
  '黄果树', '荔波', '梵净山', '千户苗寨', '镇远',
  '武当山', '神农架', '恩施', '宜昌',
  '五台山', '平遥', '大同', '壶口',
  '宏村', '西递',
  '南浔', '乌镇', '周庄', '同里', '西塘',
  '三亚湾', '亚龙湾', '蜈支洲岛',
  '鼓浪屿', '武夷山', '土楼',
  '霞浦', '太姥山',
]

const hotCities = ref([])
const rotateKey = ref(0)
let rotateTimer = null

function rotateHotCities() {
  const pool = cities.filter(c => c.length <= 5)
  const shuffled = [...pool].sort(() => Math.random() - 0.5)
  hotCities.value = shuffled.slice(0, 6)
  rotateKey.value++
}

onMounted(() => {
  rotateHotCities()
  rotateTimer = setInterval(rotateHotCities, 5000)
})

onUnmounted(() => {
  if (rotateTimer) clearInterval(rotateTimer)
  if (blurTimer) clearTimeout(blurTimer)
  planScope.dispose()
  unsubscribeAuth()
})

const showProgress = ref(false)
const progressMessage = ref('正在连接服务...')
const planError = ref('')
const showSuggestions = ref(false)
const form = reactive({
  city: '',
  budget: null,
  budgetOptions: { people: 1, rooms: 1, tier: 'comfort' },
  days: null,
  routeMode: amap.enabled ? 'auto' : '',
  preferences: ''
})
watch(form, () => { planError.value = '' })

const suggestions = computed(() => {
  const keyword = form.city.trim()
  if (!keyword) return cities.slice(0, 8)
  return cities.filter(c => c.includes(keyword)).slice(0, 8)
})

function onCityFocus() {
  showSuggestions.value = true
}

function onCityInput() {
  showSuggestions.value = true
}

let blurTimer = null
function onCityBlur() {
  blurTimer = setTimeout(() => {
    showSuggestions.value = false
  }, 200)
}

function selectSuggestion(city) {
  form.city = city
  showSuggestions.value = false
  if (blurTimer) clearTimeout(blurTimer)
}

function selectCity(city) {
  form.city = city
  showSuggestions.value = false
}

function openSample() {
  sessionStorage.setItem('travelPlan', JSON.stringify({ ...sample, budgetLimit: sample.totalBudget,
    budgetOptions: form.budgetOptions, routeMode: form.routeMode || 'walking' }))
  router.push('/detail')
}

async function handleSubmit() {
  if (showProgress.value) return
  if (!form.city.trim()) { showToast('请选择目的地城市'); return }
  if (!Number.isFinite(Number(form.budget)) || Number(form.budget) < 100) { showToast('预算不能低于100元'); return }
  if (Number(form.budget) > 1000000 || !/^\d+(\.\d{1,2})?$/.test(String(form.budget))) {
    showToast('预算最多100万元，请保留至多两位小数')
    return
  }
  if (!Number.isInteger(Number(form.days)) || Number(form.days) < 1 || Number(form.days) > 30) { showToast('天数需为1-30的整数'); return }
  if (!localStorage.getItem('token')) { showToast('请先登录'); router.push('/login'); return }
  const operation = planScope.start()
  planError.value = ''
  showProgress.value = true
  progressMessage.value = '正在连接服务...'
  try {
    const result = await requestStream('/travel/recommend/stream', {
      method: 'POST',
      body: JSON.stringify({ city: form.city.trim(), budget: Number(form.budget), days: Number(form.days),
        budgetOptions: form.budgetOptions, preferences: form.preferences.trim() || undefined, routeMode: form.routeMode || undefined }),
      signal: operation.signal
    }, { mode: 'recommend', onEvent: event => {
      if (operation.isCurrent() && event.type === 'progress') progressMessage.value = event.content || event.message || '规划中...'
    } })
    if (!operation.isCurrent()) return
    sessionStorage.setItem('travelPlan', JSON.stringify(result.data))
    router.push('/detail')
  } catch (error) {
    if (!operation.isCurrent() || isCancellation(error)) return
    const message = error.message || '行程生成失败，请重试'
    if (error.code === 'plan_validation_failed' || error.code === 'budget_insufficient') {
      planError.value = message
    } else {
      showToast(message)
    }
  } finally {
    if (operation.isCurrent()) showProgress.value = false
  }
}
</script>

<style scoped>
.map-choice {
  padding: 10px 16px 0;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  color: #323233;
  font-size: 14px;
}
.plan-route-mode { color: #086bc1; background: #eef7ff; border: 0; border-radius: 8px; padding: 9px; }
.map-notice { margin: 8px 16px 0; font-size: 12px; color: #646566; line-height: 1.6; }
.auto-travel strong { display: block; font-size: 14px; color: #1267a7; margin-bottom: 3px; }
.plan-error {
  margin: 12px 0 0;
  padding: 10px 16px;
  border-radius: 8px;
  background: #fff4ed;
  color: #9b3916;
  font-size: 14px;
  line-height: 1.6;
}
.sample-plan {
  background: none;
  border: none;
  display: block;
  margin: 10px auto 0;
  padding: 6px 10px;
  color: #086bc1;
  font-size: 14px;
}
.city-field-wrapper {
  position: relative;
}

.city-suggestions {
  position: absolute;
  left: 0;
  right: 0;
  top: 100%;
  z-index: 999;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
  max-height: 260px;
  overflow-y: auto;
  margin: 0 16px;
}

.suggestion-item {
  padding: 12px 16px;
  font-size: 15px;
  color: #323233;
  border-bottom: 1px solid #f5f5f5;
  cursor: pointer;
  transition: background 0.15s;
}

.suggestion-item:last-child {
  border-bottom: none;
}

.suggestion-item:active,
.suggestion-item:hover {
  background: #f0f8ff;
}

.city-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.city-card {
  background: linear-gradient(135deg, #1989fa, #36cbcb);
  border-radius: 8px;
  padding: 20px 12px;
  text-align: center;
  cursor: pointer;
  transition: transform 0.2s;
  opacity: 0;
}

.city-card:active {
  transform: scale(0.95);
}

.city-name {
  color: #fff;
  font-size: 15px;
  font-weight: 600;
}

.progress-overlay {
  display: flex;
  align-items: center;
  justify-content: center;
}

.progress-card {
  background: #fff;
  border-radius: 16px;
  padding: 40px 32px;
  width: min(280px, 70vw);
  text-align: center;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.15);
}

.progress-icon {
  font-size: 48px;
  animation: pulse 1.6s ease-in-out infinite;
}

.progress-title {
  margin-top: 16px;
  font-size: 17px;
  font-weight: 600;
  color: #323233;
}

.progress-message {
  margin-top: 10px;
  font-size: 14px;
  color: #999;
  min-height: 20px;
  word-break: break-all;
}

.progress-dots {
  display: flex;
  justify-content: center;
  gap: 6px;
  margin-top: 10px;
}

.progress-dots .dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #1989fa;
  animation: dot-bounce 1.4s ease-in-out infinite;
  opacity: 0.6;
}

.progress-bar-track {
  margin-top: 20px;
  height: 4px;
  background: #f0f0f0;
  border-radius: 2px;
  overflow: hidden;
  position: relative;
}

.progress-bar-fill {
  position: absolute;
  top: 0;
  left: -50%;
  width: 50%;
  height: 100%;
  border-radius: 2px;
  background: linear-gradient(90deg, #1989fa, #36cbcb, #ff976a, #1989fa);
  animation: progress-sweep 2s linear infinite;
}

.city-card {
  opacity: 0;
}
</style>
