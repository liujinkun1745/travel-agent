import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { createRequestScope, isCancellation } from './authSession.js'
import { requestJson } from './request.js'
import { currentRoute } from './dayRoute.js'
import { slots } from './planContext.js'

// Reprice only the stop names, tickets and selected fares. Never send paths or hotel addresses.
export function useTripBudget(plan, summaries, automatic, mode) {
  const report = shallowRef(null)
  const busy = ref(false)
  const error = ref('')
  const scope = createRequestScope()
  onUnmounted(() => scope.dispose())

  const payload = computed(() => {
    const trip = plan.value
    if (!trip?.success) return ''
    return JSON.stringify({
      city: trip.city,
      budget: trip.budgetLimit ?? Math.max(100, trip.totalBudget),
      budgetOptions: trip.budgetOptions ?? { people: 1, rooms: 1, tier: 'comfort' },
      days: trip.dailyItinerary.map(day => {
        const stops = slots.map(([key]) => ({ spot: day[key].spot, ticket: day[key].ticket }))
        const route = automatic.value ? null : currentRoute(day, mode.value)
        const legs = [0, 1].map(i => {
          if (!automatic.value) {
            const leg = route?.original?.legs?.[i + (route.base ? 1 : 0)]
            return leg && Number.isFinite(leg.seconds) ? {mode:route.mode, cost:leg.cost ?? null} : null
          }
          const segment = summaries.value[day.day]?.[i]
          return segment ? {mode:segment.mode, cost:segment.cost ?? null} : null
        })
        return {stops, legs}
      })
    })
  })

  async function refresh() {
    if (!payload.value) return
    const operation = scope.start()
    busy.value = true
    error.value = ''
    try {
      const {data} = await requestJson('/travel/budget', {
        method:'POST', body:payload.value, signal:operation.signal, timeout:10000
      })
      if (!operation.isCurrent()) return
      if (!data?.budgetEstimate?.items || !Number.isFinite(data.totalBudget)) throw new Error('费用明细不完整')
      report.value = data
    } catch (e) {
      if (!operation.isCurrent() || isCancellation(e)) return
      report.value = null
      error.value = '费用暂时无法更新，请重试。重新估算不会调用 AI。'
    } finally {
      if (operation.isCurrent()) busy.value = false
    }
  }
  watch(payload, refresh)
  return { report, busy, error, refresh }
}
