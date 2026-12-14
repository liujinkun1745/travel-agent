import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, flush, nextTick } from './vueSetup.js'
import sample from '../src/samplePlan.js'

globalThis.__TRAVEL_AMAP__ = { enabled: true, jsKey: '' }
const { default: Detail } = await import('../src/views/Detail.vue')
const { default: Home } = await import('../src/views/Home.vue')
const find = sel => document.querySelector(sel)
async function change(el, value) {
  el.value = value
  el.dispatchEvent(new window.Event('input', { bubbles:true }))
  await nextTick()
}
const party = {people:2, rooms:1, tier:'comfort'}
const mountTrip = t => mountView(t, Detail, {
  path:'/detail', beforeMount() {
    sessionStorage.setItem('travelPlan', JSON.stringify({ ...sample, budgetLimit:1000, budgetOptions:party, routeMode:'auto' }))
  }
})
function priced(req, amount) {
  const breakdown = { accommodation:0, food:200, transportation:amount, tickets:0, other:40 }
  return Response.json({code:200, data:{
    totalBudget:240 + amount, budgetBreakdown:breakdown, budgetOptions:req.budgetOptions, budgetLimit:req.budget,
    budgetEstimate:{items:Object.fromEntries(Object.keys(breakdown).map(k=>[k,[]])),pending:0,suggestions:[]}
  }})
}

test('party, rooms and tier are submitted with the group limit', async t => {
  let request
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    request = JSON.parse(options.body)
    return new Response('data: ' + JSON.stringify({type:'result',data:sample}) + '\n\n',
      {headers:{'content-type':'text/event-stream'}})
  })
  await mountView(t, Home)
  const inputs = document.querySelectorAll('input')
  for (const [i,v] of ['都江堰','3000','3'].entries()) await change(inputs[i],v)
  find('[aria-label="增加人数"]').click()
  await nextTick()
  find('[aria-label="增加房间"]').click()
  await nextTick()
  find('[data-tier="economy"]').click()
  await nextTick()
  find('.primary-button').click()
  await flush()
  assert.deepEqual(request.budgetOptions, {people:2, rooms:2, tier:'economy'})
  assert.equal(request.budget,3000)
})

test('failed estimates are retryable and a late price cannot overwrite a newer one', async t => {
  let count = 0
  let finish
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/travel/routes') return Response.json({code:200,data:{
      provider:'amap',mode:'auto',status:'ok',recommended:0,issues:[],stops:JSON.parse(options.body).stops,
      options:[{mode:'walking',seconds:600,meters:700,title:'步行'}]
    }})
    assert.equal(url, '/api/travel/budget')
    const req = JSON.parse(options.body)
    if (++count === 1) return new Promise(resolve => {finish = () => resolve(priced(req,100))})
    if (count === 2) return Response.json({message:'暂不可用'}, {status:503})
    return priced(req,0)
  })
  await mountTrip(t)
  await flush()
  assert.ok(find('.pricing-error'))
  assert.ok(find('.save-plan').disabled)
  find('.pricing-error button').click()
  await flush()
  assert.equal(find('.total-amount').textContent,'¥240')
  finish()
  await flush()
  assert.equal(find('.total-amount').textContent,'¥240')
  assert.equal(find('.save-plan').disabled, false)
})

test('map fares, ticket edits and a changed limit update the report and saved estimate without AI', async t => {
  const requests = []
  let saved
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const req = JSON.parse(options.body)
    if (url === '/api/travel/routes') return Response.json({code:200,data:{
      provider:'amap',mode:'auto',status:'ok',stops:req.stops,recommended:0,issues:[],
      options:[{mode:'transit',seconds:600,meters:1500,title:'测试公交',cost:2},
        {mode:'taxi',seconds:300,meters:1600,title:'测试打车',cost:15}]
    }})
    if (url === '/api/plans') {
      saved = req.plan
      return Response.json({code:200,data:{id:42,plan:saved}})
    }
    assert.equal(url, '/api/travel/budget')
    requests.push(req)
    const legs = req.days[0].legs
    return priced(req, legs.reduce((acc,leg)=>acc + (leg ? leg.cost * (leg.mode === 'taxi' ? 1 : 2) : 0), 0))
  })
  await mountTrip(t)
  await flush()
  assert.equal(find('.total-amount').textContent,'¥248')
  find('.amap-summary').click()
  await nextTick()
  find('[data-mode=taxi]').click()
  await nextTick()
  find('.apply-path').click()
  await flush()
  assert.deepEqual(requests.at(-1).days[0].legs, [{mode:'taxi',cost:15},{mode:'transit',cost:2}])
  assert.equal(find('.total-amount').textContent,'¥259')
  find('.edit-slot').click()
  await nextTick()
  await change(find('.slot-editor input'), '新景点')
  assert.equal(find('.ticket-field input').value, '')
  await change(find('.ticket-field input'), '免费')
  find('.apply-slot').click()
  await flush()
  assert.deepEqual(requests.at(-1).days[0].stops[0], {spot:'新景点',ticket:'免费'})
  assert.equal(requests.at(-1).days[0].legs[0].mode, 'transit')
  find('.edit-budget').click()
  await nextTick()
  await change(find('.budget-limit input'), '200')
  find('.apply-budget').click()
  await flush()
  assert.match(find('.budget-balance').textContent,/超出预算\s*¥48/)
  find('.save-plan').click()
  await flush()
  assert.equal(saved.budgetLimit,200)
  assert.equal(saved.totalBudget,248)
  assert.equal(saved.budgetBreakdown.transportation,8)
  assert.deepEqual(saved.budgetOptions,party)
  assert.doesNotMatch(JSON.stringify(saved),/测试公交|budgetEstimate|polyline/)
  find('.consult-plan').click()
  await flush()
  const chat = sessionStorage.getItem('chatContext')
  assert.match(chat,/预算上限：200元/)
  assert.match(chat,/已估金额：248元/)
})
