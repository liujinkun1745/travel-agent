<template>
  <div v-if="insidePark" class="route-panel park-guide">
    <a href="https://www.xtbg.ac.cn/2022/ykfw/dzsw/202211/t20221117_6550332.html#:~:text=园区游览车路线"
       target="_blank" rel="noopener noreferrer">
      <van-icon name="logistics" /> 查看园方游览车路线 <van-icon name="arrow" />
    </a>
    <p>去东区可在百果园站或游览车换乘站上车，在绿石林换乘，前往热带雨林站。具体以园内指引为准。</p>
  </div>
  <div v-else-if="origin !== destination" class="route-panel">
    <p v-if="automatic && (leavingPark || enteringPark)">按植物园查询，出发前请核对景区出入口。</p>
    <p v-else-if="leavingPark">从植物园西门出发。<template v-if="driveBack">返市区可能查不到公交，可查驾车路线。</template></p>
    <p v-else-if="enteringPark">本段以植物园西门为终点。</p>
    <div v-if="needOrigin || needDestination" class="route-fields">
      <label v-if="needOrigin">起点
        <input v-model="start" aria-label="路线起点" placeholder="输入出发地点或地址" maxlength="100" />
      </label>
      <label v-if="needDestination">终点
        <input v-model="end" aria-label="路线终点" placeholder="输入酒店名或具体地址" maxlength="100" />
      </label>
      <button v-if="canUseFirstStop" type="button" class="use-first-stop" @click="end = firstStop">
        填入首站「{{ firstStop }}」
      </button>
      <p v-if="(start.trim() || end.trim()) && !href">请填写不同的具体起点和终点</p>
      <p v-else-if="!href">填写后可查路线，地址不会保存到行程。</p>
    </div>
    <template v-if="automatic && href">
      <p v-if="busy" class="route-loading" role="status"><van-loading size="16" /> 正在比较前往{{ to }}的路线…</p>
      <AmapSegment v-else-if="result" :route="result" :js-key="amap.jsKey" :origin="from" :destination="to"
                   :selected="selected" :saving="saving" @select="choose" />
      <template v-else>
        <p v-if="error" role="alert">{{ error }}</p>
        <button type="button" class="query-segment" :disabled="saving" @click="compare">
          {{ error ? '重试' : '用高德查询此段' }}
        </button>
        <a v-if="error" class="route-link" :href="href" target="_blank" rel="noopener noreferrer">用百度地图另查</a>
      </template>
    </template>
    <a v-else-if="href" class="route-link" :href="href" target="_blank" rel="noopener noreferrer">
      <van-icon name="guide-o" /> 查{{ driveBack ? '驾车' : '' }}路线至 {{ enteringPark ? '植物园西门' : to }}
      <van-icon name="arrow" />
    </a>
  </div>
</template>

<script setup>
import { computed, ref, shallowRef, watch, onUnmounted } from 'vue'
import { createRequestScope, isCancellation } from '../utils/authSession.js'
import { requestJson } from '../utils/request.js'
import { amap } from '../utils/amap.js'
import AmapSegment from './AmapSegment.vue'

const props = defineProps({
  city: String, origin: String, destination: String, mode: String, firstStop: String,
  startPoint: Object, endPoint: Object, automatic: Boolean, active: Boolean, saving: Boolean, preferred: String
})
const emit = defineEmits(['select', 'summary', 'places'])

// 仅拦截完整的活动描述，保留“北京饭店”等有具体名称的地点。
function needsPlace(value) {
  const text = value?.trim()
  return !text || /^(?:null|undefined|待定|自由活动|自由安排|休息|休整|午餐|晚餐|返程|回程)$/i.test(text)
    || /^(?:返回|回到?|前往|入住)?(?:市区|市中心|酒店|住宿地|住处|民宿)(?:休整|修整|休息|入住|自由活动|用餐)?$/.test(text)
    || /^(?:返回|回到?).{1,8}市区(?:休整|修整|休息)?$/.test(text)
}

// 临时查询地址不写入行程、聊天上下文或本地存储。
const start = ref('')
const end = ref('')
const needOrigin = computed(() => needsPlace(props.origin))
const needDestination = computed(() => needsPlace(props.destination))
const from = computed(() => (needOrigin.value ? start.value : props.origin).trim())
const to = computed(() => (needDestination.value ? end.value : props.destination).trim())
const canUseFirstStop = computed(() => needDestination.value && /市区|市中心/.test(props.destination)
  && !needsPlace(props.firstStop) && props.firstStop !== from.value && props.firstStop !== to.value
  && !(leavingPark.value && isPark(props.firstStop)))

const region = computed(() => {
  const city = props.city.trim()
  return /^(云南省?)?西双版纳(州|傣族自治州)?$/.test(city) ? '西双版纳傣族自治州' : city
})
const inBanna = computed(() => ['西双版纳傣族自治州', '景洪', '景洪市', '勐腊', '勐腊县'].includes(region.value))
function isPark(name) {
  return inBanna.value && /^(?:(?:中国科学院|中科院)?西双版纳)?热带植物园(?:[（(][东西](?:游览)?区(?:(?:热带)?雨林区)?[）)])?$/.test(name)
}
const leavingPark = computed(() => isPark(from.value))
const enteringPark = computed(() => isPark(to.value))
const insidePark = computed(() => isPark(props.origin) && isPark(props.destination))
const driveBack = computed(() => leavingPark.value && props.mode === 'transit'
  && (/市区|市中心/.test(props.destination) || ['告庄西双景', '曼听公园', '曼听御花园', '告庄星光夜市'].includes(to.value)))

// 百度地图分享路线中的景点坐标（BD09MC），调起时按 y,x 传入，避开同名公交站和商户。
function mapPoint(name) {
  if (!inBanna.value) return name
  if (isPark(name)) return 'latlng:2487861.86,11271358.94|name:西双版纳热带植物园西门'
  if (name === '告庄西双景') return 'latlng:2497423,11224124.32|name:告庄西双景'
  if (name === '曼听公园' || name === '曼听御花园') return 'latlng:2495396.38,11222753.05|name:' + name
  // “澜沧江夜市”单独出现时可能指向另一处江边夜市。
  if (name === '告庄星光夜市' || /^澜沧江夜市\s*[（(]\s*告庄星光夜市\s*[）)]$/.test(name)) {
    return 'latlng:2496785.02,11224086.85|name:告庄星光夜市'
  }
  return name
}

const href = computed(() => {
  if (needsPlace(from.value) || needsPlace(to.value)) return ''
  const a = props.startPoint, b = props.endPoint
  const verified = !needOrigin.value && !needDestination.value && !leavingPark.value && !enteringPark.value
    && ['bd09ll','wgs84'].includes(a?.coordType) && a.coordType === b?.coordType
    && [a.lat, a.lng, b.lat, b.lng].every(Number.isFinite)
  const origin = verified ? `latlng:${a.lat},${a.lng}|name:${from.value}` : mapPoint(from.value)
  const destination = verified ? `latlng:${b.lat},${b.lng}|name:${to.value}` : mapPoint(to.value)
  if (origin === destination) return ''
  const params = new URLSearchParams({
    origin, destination, region: region.value, mode: driveBack.value ? 'driving' : props.automatic ? 'transit' : props.mode, output: 'html',
    coord_type: verified ? a.coordType : (origin !== from.value || destination !== to.value ? 'bd09mc' : 'bd09ll'),
    src: 'webapp.travel.assistant'
  })
  return 'https://api.map.baidu.com/direction?' + params
})

const scope = createRequestScope()
const result = shallowRef(null)
const selected = ref(null)
const busy = ref(false)
const error = ref('')
function publish() {
  if (needOrigin.value || needDestination.value) return
  const option = result.value.options[selected.value ?? result.value.recommended]
  emit('summary', { mode: option.mode, seconds: option.seconds, cost: option.cost })
}
function choose(index) {
  const option = result.value?.options[index]
  if (!option || props.saving) return
  selected.value = index
  if (!needOrigin.value && !needDestination.value) emit('select', option.mode)
  publish()
}
async function compare() {
  if (!props.active || !props.automatic || !href.value || busy.value || insidePark.value) return
  const garden = '中国科学院西双版纳热带植物园'
  const stops = [leavingPark.value ? garden : from.value, enteringPark.value ? garden : to.value]
  const request = scope.start()
  busy.value = true
  error.value = ''
  try {
    const { data } = await requestJson('/travel/routes', {
      method: 'POST', signal: request.signal, timeout: 28000,
      body: JSON.stringify({ city: props.city, mode: 'auto', stops })
    })
    if (!request.isCurrent()) return
    if (data?.provider !== 'amap' || data.mode !== 'auto' || !stops.every((s,i) => data.stops?.[i] === s))
      throw new Error('路线与当前地点不匹配，请重新查询')
    if (!data.options?.[data.recommended]) {
      if (data.placeChoices?.names?.length && !needOrigin.value && !needDestination.value) {
        emit('places', data.placeChoices)
      }
      throw new Error(data.issues?.[0] || '这段暂时没有可用路线')
    }
    const index = data.options[data.recommended].mode === props.preferred ? data.recommended
      : data.options.findIndex(option => option.mode === props.preferred)
    selected.value = index >= 0 ? index : null
    result.value = data
    publish()
  } catch (e) {
    if (request.isCurrent() && !isCancellation(e)) {
      error.value = e.name === 'TimeoutError' ? '查询路线超时，请稍后重试' : e.message || '暂时无法获取路线'
    }
  } finally {
    if (request.isCurrent()) busy.value = false
  }
}
// A slot edit can change both endpoints and visibility in one render. Invalidate before refetching.
watch([() => props.active, from, to, () => props.city, () => props.automatic], (values, before) => {
  const changed = before.length && values.some((v, i) => i > 0 && before[i] !== v)
  if (changed || !props.active) {
    scope.cancel()
    busy.value = false
  }
  if (changed) {
    result.value = selected.value = null
    error.value = ''
    emit('summary', null)
  }
  // A temporary address requires an explicit click. Never send a partially typed address.
  if (props.active && !result.value && !error.value && !needOrigin.value && !needDestination.value) compare()
}, { immediate: true })
onUnmounted(() => scope.dispose())
</script>

<style scoped>
.route-panel {
  background: #eef7ff;
  border-radius: 8px;
  color: #33516a;
  font-size: 13px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.route-panel p { padding: 8px 12px; margin: 0; }
.route-loading { display: flex; gap: 8px; align-items: center; min-height: 44px; }
.query-segment { padding: 10px 12px; min-height: 44px; border: none; background: none; color: #086bc1; }
.route-panel a, .route-fields label {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
}
.route-panel a { color: #086bc1; min-height: 44px; box-sizing: border-box; }
.route-panel .van-icon-arrow { margin-left: auto; }
.park-guide p, .route-fields p, .route-panel p + .route-fields label:first-child { padding-top: 0; }
.route-fields input {
  flex: 1;
  min-width: 0;
  border: 1px solid #b5d7f6;
  border-radius: 6px;
  padding: 8px;
  font-size: 16px;
}
.use-first-stop {
  background: none;
  border: none;
  color: #086bc1;
  padding: 6px 12px 10px;
  min-height: 44px;
  text-align: left;
  overflow-wrap: anywhere;
  max-width: 100%;
}
</style>
