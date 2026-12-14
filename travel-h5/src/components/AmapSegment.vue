<template>
  <button ref="trigger" type="button" class="amap-summary" aria-haspopup="dialog" @click="showRoutes">
    <span class="head">
      <strong>{{ chosen === route.recommended ? '推荐' : '已选' }}{{ modes[current.mode] }} · {{ timeText(current.seconds) }}</strong>
      <span>查看路线 <van-icon name="arrow" /></span>
    </span>
    <span v-if="current.title" class="line-name">{{ current.title }}</span>
    <span>{{ details(current) }}</span>
    <span v-if="chosen === route.recommended && route.reason" class="reason">{{ route.reason }}</span>
  </button>

  <van-popup v-model:show="open" position="bottom" round teleport="body" destroy-on-close
             class="amap-sheet" role="dialog" aria-modal="true" aria-label="路线详情" :tabindex="0"
             @keydown.esc="open = false" @closed="trigger?.focus({ preventScroll: true })">
    <header>
      <strong>路线详情</strong>
      <button type="button" class="close-sheet" aria-label="关闭路线详情" @click="open = false">
        <van-icon name="cross" />
      </button>
    </header>
    <div class="sheet-body">
      <div class="endpoints">
        <div>从 {{ route.points?.[0]?.name || origin }}</div>
        <div>到 {{ route.points?.[1]?.name || destination }}</div>
      </div>
      <AmapRouteMap v-if="open && jsKey" :js-key="jsKey" :points="route.points" :polyline="preview.polyline" />
      <div class="choices" role="group" aria-label="出行方式">
        <button v-for="(name,mode) in modes" :key="mode" type="button" class="mode-choice"
                :data-mode="mode" :disabled="byMode[mode] < 0" :aria-pressed="preview.mode === mode"
                @click="draft = byMode[mode]">
          {{ name }}
          <small>{{ byMode[mode] < 0 ? '暂无方案' : timeText(route.options[byMode[mode]].seconds) }}</small>
        </button>
      </div>
      <div class="paths" role="group" aria-label="可选路线">
        <button v-for="({option,index}, i) in paths" :key="index" type="button" class="path-choice"
                :aria-pressed="draft === index" @click="draft = index">
          <span class="head">
            <strong>方案 {{ i + 1 }} · {{ legText(option) }}</strong>
            <span v-if="index === route.recommended">推荐</span>
            <span v-else-if="index === chosen">已选</span>
            <van-icon v-if="index === draft" name="checked" size="18" />
          </span>
          <span class="line-name">{{ option.title }}</span>
          <span v-if="option.mode === 'transit' || option.mode === 'taxi'">{{ details(option) }}</span>
        </button>
      </div>
      <section v-if="preview.steps?.length" class="steps">
        <strong>方案 {{ paths.findIndex(path => path.index === draft) + 1 }} · 路线步骤</strong>
        <ol>
          <li v-for="(step,i) in preview.steps" :key="i">{{ step }}</li>
        </ol>
      </section>
      <p v-for="issue in route.issues" :key="issue">{{ issue }}</p>
      <p>路线来自高德地图{{ navUrl ? '，打开高德后会按起终点重新规划。' : '。' }}</p>
    </div>
    <footer>
      <a v-if="navUrl" class="amap-nav" :href="navUrl" target="_blank" rel="noopener noreferrer">
        {{ preview.mode === 'taxi' ? '高德看驾车路线' : '打开高德地图' }}
      </a>
      <button type="button" class="apply-path" :disabled="saving" @click="apply">采用此方案</button>
    </footer>
  </van-popup>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { legText, timeText } from '../utils/dayRoute.js'
import AmapRouteMap from './AmapRouteMap.vue'

const props = defineProps({
  route: Object, origin: String, destination: String, jsKey: String, selected: Number, saving: Boolean
})
const emit = defineEmits(['select'])
const modes = { transit: '公交', taxi: '打车', driving: '驾车', walking: '步行' }
const trigger = ref(null)
const open = ref(false)
const draft = ref(0)
const chosen = computed(() => props.route.options[props.selected] ? props.selected : (props.route.recommended ?? 0))
const current = computed(() => props.route.options[chosen.value])
const preview = computed(() => props.route.options[draft.value] || current.value)
const paths = computed(() => props.route.options.map((option, index) => ({ option, index }))
  .filter(({ option }) => option.mode === preview.value.mode)
  .sort((a, b) => Number(b.index === props.route.recommended) - Number(a.index === props.route.recommended)))
const byMode = computed(() => {
  const first = {}
  for (const mode of Object.keys(modes)) {
    first[mode] = preview.value.mode === mode ? draft.value : current.value.mode === mode ? chosen.value
      : props.route.options[props.route.recommended]?.mode === mode ? props.route.recommended
      : props.route.options.findIndex(option => option.mode === mode)
  }
  return first
})
watch(() => props.route, () => { open.value = false })

function showRoutes() {
  draft.value = chosen.value
  open.value = true
}
function apply() {
  if (props.saving) return
  emit('select', draft.value)
  open.value = false
}
function details(option) {
  const parts = []
  if (option.mode === 'transit') {
    const walk = []
    if (Number.isFinite(option.walkMeters)) walk.push(option.walkMeters + ' 米')
    if (Number.isFinite(option.walkSeconds)) walk.push(timeText(option.walkSeconds))
    if (walk.length) parts.push('步行 ' + walk.join(' / '))
    if (Number.isFinite(option.transfers)) parts.push(option.transfers ? '换乘 ' + option.transfers + ' 次' : '直达')
  } else if (option.mode === 'taxi') {
    parts.push('按驾车估算，不含等车')
  } else {
    parts.push(option.meters >= 1000 ? (option.meters / 1000).toFixed(1) + ' 公里' : option.meters + ' 米')
  }
  if (Number.isFinite(option.cost)) parts.push('约 ¥' + option.cost)
  return parts.join(' · ')
}

// 高德 URI 支持起终点与出行方式，不能指定候选方案编号或直接叫车。
const navUrl = computed(() => {
  const points = props.route.points
  if (points?.length !== 2 || !points.every(p => p?.coordType === 'gcj02'
    && Number.isFinite(p.lng) && Number.isFinite(p.lat))) return ''
  const path = preview.value.polyline
  const endpoint = (p, name, i) => {
    const coords = path?.length > 1 ? path.at(i) : [p.lng, p.lat]
    return [...coords, (p.name || name).replaceAll(',', '，')].join(',')
  }
  return 'https://uri.amap.com/navigation?' + new URLSearchParams({
    from: endpoint(points[0], props.origin, 0), to: endpoint(points[1], props.destination, -1),
    mode: { transit: 'bus', walking: 'walk', taxi: 'car', driving: 'car' }[preview.value.mode],
    src: 'travel-agent', callnative: '1'
  })
})
</script>

<style scoped>
.amap-summary, .amap-sheet button {
  font: inherit; color: inherit; background: none; padding: 0; border: 0; cursor: pointer;
}
.amap-summary, .amap-sheet .path-choice {
  display: grid; gap: 4px; text-align: left; width: 100%; border-radius: 12px; padding: 12px;
  box-sizing: border-box; overflow-wrap: anywhere; color: #42586b; font-size: 13px; line-height: 1.5;
}
.amap-summary { background: #edf6ff; }
.head { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; color: #0765ae; }
.head strong { margin-right: auto; font-size: 14px; }
.head span { white-space: nowrap; }
.line-name { color: #193550; font-size: 14px; font-weight: 500; }
.reason { color: #056b58; }
.amap-sheet.van-popup {
  width: min(100%, 480px); left: 0; right: 0; margin: auto; display: flex; flex-direction: column;
  max-height: 94vh; max-height: 94dvh; overflow: hidden; color: #193550; font-size: 15px;
}
header, footer { display: flex; align-items: center; padding: 8px 16px; gap: 12px; }
header { justify-content: space-between; padding: 4px 6px 4px 16px; font-size: 17px; }
.close-sheet { width: 44px; height: 44px; }
.sheet-body { overflow-y: auto; overscroll-behavior: contain; overflow-wrap: anywhere; padding: 0 16px; }
.endpoints { display: grid; gap: 6px; padding-bottom: 12px; line-height: 1.45; }
.endpoints div::before {
  display: inline-block; content: ''; width: 8px; height: 8px; border-radius: 50%; background: #119978;
  margin: 0 8px 2px 2px;
}
.endpoints div + div::before { background: #ed7055; }
.choices { display: flex; padding: 10px 0; gap: 4px; }
.amap-sheet .mode-choice { flex: 1; border-radius: 9px; padding: 9px 2px; background: #f5f7fa; }
.mode-choice small { display: block; margin-top: 3px; font-size: 12px; }
.amap-sheet .mode-choice[aria-pressed=true], .amap-sheet .apply-path { color: #fff; background: #096ece; }
.amap-sheet button:disabled { color: #737d86; background: #f6f7f8; cursor: default; }
.paths { display: grid; gap: 8px; }
.amap-sheet .path-choice { border: 1px solid #dce4ec; }
.amap-sheet .path-choice[aria-pressed=true] { background: #f0f8ff; border-color: #1584ed; }
.steps { margin: 16px 0; font-size: 14px; line-height: 1.55; }
.steps ol { padding-left: 24px; }
.steps li + li { margin-top: 10px; }
.steps li::marker { color: #096ece; }
.sheet-body p { font-size: 12px; color: #5b6673; line-height: 1.45; }
footer { border-top: 1px solid #e5edf3; padding: 12px 16px calc(12px + env(safe-area-inset-bottom)); }
footer a, footer button { flex: 1; display: grid; place-items: center; min-height: 44px; border-radius: 24px; }
footer a { background: #edf6ff; color: #0964b8; font-size: 14px; text-decoration: none; }
</style>
