export const labels = { walking: '步行', driving: '驾车', transit: '公交' }
const keys = ['morning', 'afternoon', 'evening']
export const stopNames = day => keys.map(k => day[k]?.spot)

export function currentRoute(day, mode) {
  const data = day.route
  if (!data || !Object.hasOwn(labels, data.mode) || (mode && mode !== data.mode)) return null
  if (!Array.isArray(data.points) || !Array.isArray(data.locked) || !Array.isArray(data.stops)) return null
  if (data.status === 'ok' && (!Number.isFinite(data.original?.seconds) || !Array.isArray(data.original.legs))) return null
  return stopNames(day).every((name, i) => data.stops?.[i] === name) ? data : null
}

export function timeText(seconds) {
  return seconds > 0 && seconds < 60 ? '不足 1 分钟' : Math.round(seconds / 60) + ' 分钟'
}

export function legText(leg) {
  const distance = leg.meters >= 1000 ? (leg.meters / 1000).toFixed(1) + ' 公里' : leg.meters + ' 米'
  return timeText(leg.seconds) + ' · ' + distance
}

export function slotWithTravel(day, key, mode) {
  const route = currentRoute(day, mode)
  const leg = route?.original?.legs?.[keys.indexOf(key) - (route.base ? 0 : 1)]
  if (!leg) return day[key]
  if (route.base && key === 'morning' && leg.meters === 0) {
    return { ...day[key], transportation: '首站与出发地点重合' }
  }
  return { ...day[key], transportation: `地图估算 · ${labels[route.mode]}${legText(leg)}` }
}

export function validOrder(route) {
  const order = route?.suggestion?.order
  return ['ok','partial'].includes(route?.status) && Array.isArray(order) && order.length === 3
    && keys.every((_, i) => order.includes(i) && (!route.locked?.includes(i) || order[i] === i))
    && Number.isFinite(route.suggestion.seconds) && route.suggestion.seconds >= 0
    && (route.original?.seconds === null || route.suggestion.seconds < route.original?.seconds)
}

export function applyOrder(day, route) {
  if (!validOrder(route) || route !== currentRoute(day)) return
  const { suggestion, ...checked } = route
  const stops = suggestion.order.map(i => day[keys[i]])
  keys.forEach((key, i) => {
    day[key] = { ...stops[i], transportation: '顺序已调整，请按新路线出行' }
  })
  day.route = { ...checked, status:'ok', issues:[], stops: stopNames(day), points: suggestion.order.map(i => route.points[i]),
    original: { ...suggestion, order: [0, 1, 2] }, applied: true,
    savedSeconds: route.original.seconds === null ? null : route.original.seconds - suggestion.seconds }
  if (route.base) day.route.points.push(route.points[3])
}
