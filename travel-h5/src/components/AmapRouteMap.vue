<template>
  <div class="amap-view">
    <div ref="canvas" class="map-canvas" aria-label="高德地图路线预览"></div>
    <div v-if="status" class="map-status" role="status">{{ status }}</div>
    <div v-else-if="!hasPath" class="points-only">仅展示起终点，暂无线路轨迹</div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { loadMap } from '../utils/amap.js'

const props = defineProps({ jsKey: String, points: Array, polyline: Array })
const canvas = ref(null)
const status = ref('正在加载高德地图…')
const hasPath = ref(false)
let sdk, map, timer, frame

function unavailable() {
  status.value = '地图暂时不可用，可继续查看下方路线'
}
function fit() {
  map?.setFitView(undefined, true, [32, 32, 36, 32])
}
function draw() {
  if (!map) return
  try {
    map.clearMap()
    const path = props.polyline || []
    hasPath.value = path.length > 1
    // A scenic area's centre can be far from the entrance the route actually uses.
    const overlays = props.points.map(({lng, lat}, i) => new sdk.Marker({
      position: hasPath.value ? path[i ? path.length - 1 : 0] : [lng,lat], anchor: 'center',
      content: '<span class="stop-marker ' + (i ? 'end">终' : 'start">起') + '</span>'
    }))
    if (hasPath.value) overlays.push(new sdk.Polyline({
      path, strokeColor: '#096cdb', strokeWeight: 6, lineJoin: 'round',
      showDir: true, isOutline: true, outlineColor: '#fff', borderWeight: 2
    }))
    map.add(overlays)
    fit()
  } catch { unavailable() }
}
watch(() => [props.points, props.polyline], draw)
onMounted(async () => {
  try {
    sdk = await loadMap(props.jsKey)
    if (!canvas.value) return
    map = new sdk.Map(canvas.value, { viewMode: '2D', zoom: 12, resizeEnable: true })
    timer = setTimeout(unavailable, 12000)
    map.on('complete', () => { clearTimeout(timer); status.value = ''; fit() })
    map.on('resize', () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(fit)
    })
    draw()
  } catch { unavailable() }
})
onUnmounted(() => {
  clearTimeout(timer)
  cancelAnimationFrame(frame)
  map?.destroy()
  map = null
})
</script>

<style scoped>
.amap-view { position: relative; background: #eff5fb; border-radius: 12px; overflow: hidden; }
.map-canvas { height: clamp(150px, 25dvh, 260px); width: 100%; }
.map-status, .points-only { color: #475d74; font-size: 13px; text-align: center; }
.map-status { position: absolute; inset: 0; display: grid; place-items: center; background: #eff5fb; }
.points-only { padding: 5px 0; }
.map-canvas :deep(.stop-marker) { display: grid; place-items: center; height: 26px; width: 26px; background: #04785c;
  color: white; border: 2px solid white; border-radius: 50%; font: 600 14px sans-serif; box-shadow: 0 2px 6px #1c314240; }
.map-canvas :deep(.stop-marker.end) { background: #c04533; }
</style>
