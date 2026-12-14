<template>
  <section class="day-routing" aria-label="当天路线比较">
    <div class="review-head">
      <strong>{{ title }}</strong>
      <button type="button" class="check-day" :disabled="saving" @click="busy ? cancel() : check()">
        {{ busy ? '取消查询' : route ? '重新测算' : '测算路线' }}
      </button>
    </div>
    <details class="settings">
      <summary>往返地点与固定时段{{ base ? ' · ' + base : '' }}</summary>
      <label>当天出发和返回同一地点
        <input class="route-base" v-model.trim="base" :disabled="busy" maxlength="100"
               placeholder="选填，输入酒店或地标全名" />
      </label>
      <div class="lock-slots">固定
        <label v-for="([key,label],i) in slots" :key="key">
          <input type="checkbox" :value="i" v-model="locked" :disabled="busy || fixed.includes(i)" />{{ label }}
        </label>
      </div>
      <small>晚上默认固定，可按需取消。识别到的夜市、预约等时段会保留。往返地点随测算结果保存。</small>
    </details>
    <p v-if="busy" role="status">正在查地点与路段耗时，请稍候…</p>
    <p v-else-if="error" class="notice" role="alert">{{ error }}</p>
    <p v-else-if="changed">条件已更改，请重新测算。</p>
    <template v-else-if="route">
      <p v-for="issue in route.issues" :key="issue" class="notice">{{ issue }}</p>
      <template v-if="route.status === 'ok' || validOrder(route)">
        <p v-if="route.status === 'ok'">{{ route.base ? '含往返' : '仅站间' }} · 约 {{ legText(route.original) }} · 比较了 {{ route.compared }} 种顺序</p>
        <div v-if="validOrder(route)" class="better">
          <strong v-if="route.original.seconds === null">按以下顺序可以查到完整路线</strong>
          <strong v-else>换个顺序，预计省 {{ timeText(route.original.seconds - route.suggestion.seconds) }}</strong>
          <p>{{ route.suggestion.order.map(i => route.stops[i]).join(' → ') }}</p>
          <p>调整后约 {{ legText(route.suggestion) }}，请先核对开放时间和预约。</p>
          <button type="button" class="apply-order" :disabled="saving" @click="emit('apply',route)">采用建议顺序</button>
        </div>
        <p v-else-if="route.savedSeconds">已采用建议，预计省 {{ timeText(route.savedSeconds) }}。</p>
        <p v-else-if="route.applied">已采用可通行的建议顺序。</p>
        <p v-else-if="route.minorSaving">换序预计节省不足 3 分钟，建议保留原安排。</p>
        <p v-else>{{ route.compared > 1 ? '可比较的方案中，当前顺序用时最短。' : '仅当前顺序可用，保留原安排。' }}</p>
        <p v-if="route.base && route.original.legs.at(-1)">返回{{ route.base }}约 {{ legText(route.original.legs.at(-1)) }}</p>
      </template>
      <details v-if="route.points?.some(Boolean)" class="points">
        <summary>核对匹配地点 · {{ route.points.filter(Boolean).length }}/{{ route.points.length }}</summary>
        <p v-for="(point,i) in route.points" :key="i">{{ slots[i]?.[1] || '往返' }} ·
          {{ point ? point.name + ' ' + point.address : '未确认' }}</p>
      </details>
      <small v-if="route.checkedAt">{{ route.provider === 'baidu' ? '百度地图' : 'Photon / OSRM' }}
        · {{ new Date(route.checkedAt).toLocaleString('zh-CN',{hour12:false}) }} 查询。路网估算不含园内交通、停车和候车缓冲。</small>
    </template>
    <small v-if="!route || changed">查询会把地名和坐标发给地图服务，服务可能记录请求。未填往返地点时仅比较站间交通。</small>
    <small v-if="route?.provider === 'osm'">
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap 贡献者</a>
      · 不含实时路况 · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener noreferrer">反馈地图问题</a>
    </small>
  </section>
</template>

<script setup>
import { computed, ref, watch, onUnmounted } from 'vue'
import { slots } from '../utils/planContext.js'
import { labels, timeText, legText, currentRoute, validOrder, stopNames } from '../utils/dayRoute.js'
import { createRequestScope, isCancellation } from '../utils/authSession.js'
import { requestJson } from '../utils/request.js'

const props = defineProps({ day: Object, city: String, mode: String, saving: Boolean, settings: Object })
const emit = defineEmits(['checked', 'apply', 'settings'])
const scope = createRequestScope()
const busy = ref(false)
const error = ref('')
const route = computed(() => currentRoute(props.day, props.mode))
const base = ref(props.settings?.base ?? currentRoute(props.day)?.base ?? '')
const fixed = computed(() => slots.flatMap(([key], i) =>
  /夜市|夜游|夜景|灯光秀|日出|日落|夕阳|晚餐|早餐|早市|预约|演出|航班|返程|火车站|机场|\d{1,2}[:：]\d{2}/
    .test(props.day[key].spot + ' ' + props.day[key].description) ? [i] : []))
const locked = ref([...new Set([...fixed.value, ...(props.settings?.locked ?? currentRoute(props.day)?.locked ?? [2])])].sort())
const changed = computed(() => route.value && (base.value !== (route.value.base || '')
  || [...locked.value].sort().join() !== (route.value.locked || []).join()))
const title = computed(() => labels[props.mode] + (route.value?.status === 'ok' && !changed.value ? '耗时' : '路线比较'))

function cancel() {
  scope.cancel()
  busy.value = false
  error.value = ''
}
watch(() => [props.mode, props.saving], cancel)
watch([base, locked], () => {
  error.value = ''
  emit('settings', {base: base.value, locked: [...locked.value].sort()})
})
onUnmounted(() => scope.dispose())

async function check() {
  if (props.saving || busy.value) return
  const operation = scope.start()
  const names = stopNames(props.day)
  busy.value = true
  error.value = ''
  try {
    const { data } = await requestJson('/travel/routes', {
      method: 'POST', signal: operation.signal, timeout: 32000,
      body: JSON.stringify({ city: props.city, stops: names, mode: props.mode, base: base.value || undefined,
        locked: [...locked.value].sort() })
    })
    if (!operation.isCurrent() || props.saving) return
    if (data?.mode !== props.mode || !names.every((s, i) => data.stops?.[i] === s)) throw new Error('路线与行程不匹配，请重新测算')
    if (data.status === 'unavailable') {
      error.value = data.issues?.[0] || '查询暂时不可用，请稍后重试'
      return
    }
    locked.value = [...data.locked]
    emit('checked', data)
  } catch (e) {
    if (operation.isCurrent() && !isCancellation(e)) error.value = e.message || '未能查询路线，请稍后重试'
  } finally {
    if (operation.isCurrent()) busy.value = false
  }
}
</script>

<style scoped>
.day-routing { background: #f1f7fb; border-radius: 12px; padding: 12px; margin-bottom: 16px; color: #28455a;
  font-size: 13px; line-height: 1.55; overflow-wrap: anywhere; }
.review-head, .lock-slots, .lock-slots label { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; }
.review-head strong { font-size: 15px; }
.day-routing button { color: white; background: #096dc6; border: none; border-radius: 9px; min-height: 42px; padding: 0 14px; }
.day-routing button:disabled { opacity: .5; }
.day-routing a, summary { color: #086bc1; }
summary { padding: 9px 0; cursor: pointer; }
.day-routing p { margin: 5px 0; }
.day-routing small { display: block; font-size: 12px; color: #536a7b; }
.route-base { display: block; width: 100%; box-sizing: border-box; border: 1px solid #bfd8e9; border-radius: 6px;
  padding: 8px; font-size: 16px; margin: 4px 0; }
.lock-slots label { gap: 4px; min-height: 40px; }
.better { background: white; border-radius: 9px; padding: 10px; margin: 8px 0; }
.better strong { color: #066452; }
.better button { background: #097261; width: 100%; }
.notice { color: #884809; }
</style>
