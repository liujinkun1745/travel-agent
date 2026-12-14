import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, flush, nextTick, budgetResponse } from './vueSetup.js'
import sample from '../src/samplePlan.js'

globalThis.__TRAVEL_AMAP__ = { enabled: true, jsKey: '' }
const { default: Home } = await import('../src/views/Home.vue')
const { default: Detail } = await import('../src/views/Detail.vue')
const { buildPlanContext } = await import('../src/utils/planContext.js')
const find = sel => document.querySelector(sel)
const plan = () => JSON.parse(sessionStorage.getItem('travelPlan'))
const mountDay = (t, source) => mountView(t, Detail, {
  path:'/detail', beforeMount() {
    sessionStorage.setItem('travelPlan', JSON.stringify({ ...source, routeMode: 'auto' }))
  }
})

function compare(t) {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/travel/budget') return budgetResponse(options.body)
    assert.equal(url, '/api/travel/routes')
    const body = JSON.parse(options.body)
    calls.push(body)
    return Response.json({code:200, data:{
      mode:'auto', provider:'amap', stops:body.stops, recommended:0, status:'ok', issues:[],
      options:[{mode:'transit', seconds:600, meters:1800, title:'测试地铁线路', cost:2},
               {mode:'taxi', seconds:300, meters:2200, title:'测试打车线路', cost:15}]
    }})
  })
  return calls
}

test('configured previews choose auto without an extra field or model request', async t => {
  const calls = compare(t)
  await mountView(t, Home)
  assert.equal(find('.plan-route-mode'), null)
  find('.sample-plan').click()
  await flush()
  assert.equal(plan().routeMode, 'auto')
  assert.equal(calls.length, 0)
})

test('only changed legs are requeried, totals reflect the choice and saved drafts omit map data', async t => {
  const calls = compare(t)
  await mountDay(t, sample)
  assert.deepEqual(calls, [['故宫博物院','景山公园'], ['景山公园','什刹海']].map(stops => ({city:'北京',mode:'auto',stops})))
  assert.match(find('.trip-total').textContent, /20 分钟.*¥4/)
  find('.amap-summary').click()
  await nextTick()
  find('[data-mode=taxi]').click()
  await nextTick()
  find('.apply-path').click()
  await nextTick()
  assert.match(find('.trip-total').textContent, /15 分钟.*¥17/)
  assert.deepEqual(plan().dailyItinerary[0].travelModes, { morning:'taxi' })
  assert.doesNotMatch(JSON.stringify(plan()), /测试地铁线路|测试打车线路|polyline/)
  assert.match(buildPlanContext(plan()), /已选交通方式：打车/)
  find('.edit-slot').click()
  await nextTick()
  const input = find('.slot-editor input')
  input.value = '天坛公园'
  input.dispatchEvent(new window.Event('input', {bubbles:true}))
  await nextTick()
  find('.apply-slot').click()
  await flush()
  assert.equal(calls.length, 3)
  assert.deepEqual(calls[2].stops, ['天坛公园','景山公园'])
  assert.equal(plan().dailyItinerary[0].travelModes?.morning, undefined)
  assert.match(find('.trip-total').textContent, /20 分钟/)
})

test('unconfirmed addresses stay local until explicit submission and never appear in the draft', async t => {
  const calls = compare(t)
  const source = structuredClone(sample)
  source.dailyItinerary[0].evening.spot = '返回市区休整'
  await mountDay(t, source)
  const input = find('.route-fields input')
  input.value = '住宿地址示例'
  input.dispatchEvent(new window.Event('input', {bubbles:true}))
  await flush()
  assert.equal(calls.length, 1)
  find('.query-segment').click()
  await flush()
  assert.equal(calls.length, 2)
  assert.deepEqual(calls[1].stops, ['景山公园','住宿地址示例'])
  assert.doesNotMatch(JSON.stringify(plan()), /住宿地址示例/)
})

test('one temporary museum choice resolves both adjacent legs without changing the saved itinerary', async t => {
  const calls = []
  const names = ['深圳博物馆金田路馆', '深圳博物馆同心路馆']
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/travel/budget') return budgetResponse(options.body)
    const { stops } = JSON.parse(options.body)
    calls.push(stops)
    const index = stops.indexOf('深圳博物馆')
    const response = index >= 0
      ? {options:[], placeChoices:{index,names}, status:'unavailable', issues:['请选择场馆']}
      : {options:[{mode:'walking', seconds:360, meters:415}], recommended:0, status:'ok', issues:[]}
    return Response.json({code:200, data:{provider:'amap',mode:'auto',stops,...response}})
  })
  const source = structuredClone(sample)
  source.city = '深圳'
  const day = source.dailyItinerary[0]
  day.morning.spot = '莲花山公园'
  day.afternoon.spot = '深圳博物馆'
  day.evening.spot = '深圳湾公园'
  await mountDay(t, source)
  assert.equal(document.querySelectorAll('.branch-picker').length, 1)
  const select = find('.branch-picker select')
  select.value = names[0]
  select.dispatchEvent(new window.Event('change'))
  await flush()
  assert.deepEqual(calls.slice(2), [['莲花山公园',names[0]], [names[0],'深圳湾公园']])
  assert.match(find('.trip-total').textContent, /12 分钟/)
  assert.doesNotMatch(JSON.stringify(plan()), /金田路馆|同心路馆/)
})
