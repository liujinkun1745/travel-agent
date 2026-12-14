import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, flush, nextTick, budgetResponse } from './vueSetup.js'
const { default: Detail } = await import('../src/views/Detail.vue')
const { default: Home } = await import('../src/views/Home.vue')

const slot = spot => ({ spot, duration: '1小时', transportation: '地铁', ticket: '门票估算', description: spot + '介绍' })
function sample() {
  return {
    success: true, city: '北京', days: 1, preferences: '少走路', totalBudget: 199.25,
    dailyItinerary: [{ day: 1, date: '第1天', morning: slot('故宫'), afternoon: slot('景山 & 北门'), evening: slot('什刹海') }],
    budgetBreakdown: { accommodation: 0, food: 60, transportation: 20, tickets: 100, other: 19.25 },
    tips: [], warnings: []
  }
}
const find = css => document.querySelector(css)
async function mountDetail(t, plan = sample()) {
  return mountView(t, Detail, { path: '/detail', beforeMount() {
    sessionStorage.setItem('travelPlan', JSON.stringify(plan))
  } })
}
async function input(el, value) {
  assert.ok(el, '输入框应可见')
  el.value = value
  el.dispatchEvent(new window.Event('input', { bubbles: true }))
  await nextTick()
}
function click(css) {
  const el = find(css)
  assert.ok(el, '缺少操作 ' + css)
  el.click()
}

test('home submits optional preferences and opens the returned plan', async t => {
  let request
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    request = JSON.parse(options.body)
    return new Response('data: ' + JSON.stringify({type:'result', data:sample()}) + '\n\n',
      { headers: { 'content-type': 'text/event-stream' } })
  })
  const { router } = await mountView(t, Home, { path: '/' })
  const controls = document.querySelectorAll('input,textarea')
  await input(controls[0], '北京')
  await input(controls[1], '199.25')
  await input(controls[2], '1')
  await input(controls[3], ' 少走路 ')
  click('.primary-button')
  await flush()
  assert.deepEqual(request, { city:'北京', budget:199.25, days:1, preferences:'少走路',
    budgetOptions:{people:1, rooms:1, tier:'comfort'} })
  assert.equal(router.currentRoute.value.path, '/detail')
})

test('plan validation explains the issue inline and preserves the original inputs for a manual retry', async t => {
  const issue = '第2天下午的行程信息不完整，请重新规划'
  let count = 0
  t.mock.method(globalThis, 'fetch', async () => {
    const event = ++count === 1 ? {type:'error',code:'plan_validation_failed',error:issue} : {type:'result',data:sample()}
    return new Response('data: ' + JSON.stringify(event) + '\n\n', {headers:{'content-type':'text/event-stream'}})
  })
  const { router } = await mountView(t, Home)
  const controls = document.querySelectorAll('input')
  await input(controls[0], '北京')
  await input(controls[1], '3000')
  await input(controls[2], '4')
  click('.primary-button')
  await flush()
  assert.equal(count, 1)
  assert.equal(find('[role=alert]')?.textContent, issue)
  assert.deepEqual([...controls].slice(0,3).map(el => el.value), ['北京','3000','4'])
  click('.primary-button')
  await flush()
  assert.equal(router.currentRoute.value.path, '/detail')
  assert.equal(count, 2)
})

test('example opens a clearly labelled editable itinerary without a model call', async t => {
  const requests = t.mock.method(globalThis, 'fetch', async () => Response.error())
  const { router } = await mountView(t, Home)
  click('.sample-plan')
  await flush()
  assert.equal(requests.mock.callCount(), 0)
  assert.equal(router.currentRoute.value.path, '/detail')
  const plan = JSON.parse(sessionStorage.getItem('travelPlan'))
  assert.match(plan.warnings.join(''), /示例/)
  assert.equal(plan.city, '北京')
  assert.equal(Object.values(plan.budgetBreakdown).reduce((a,b) => a+b, 0), plan.totalBudget)
})

test('choosing map review requests an explicit mode with the generated plan', async t => {
  let request
  t.mock.method(globalThis, 'fetch', async (_, options) => {
    request = JSON.parse(options.body)
    return new Response('data: ' + JSON.stringify({type:'result', data:sample()}) + '\n\n',
      { headers: { 'content-type': 'text/event-stream' } })
  })
  await mountView(t, Home)
  const controls = document.querySelectorAll('input,textarea')
  await input(controls[0], '北京')
  await input(controls[1], '600')
  await input(controls[2], '1')
  const select = find('.plan-route-mode')
  select.value = 'walking'
  select.dispatchEvent(new window.Event('change'))
  click('.primary-button')
  await flush()
  assert.equal(request.routeMode, 'walking')
})

test('day review submits just the stops, shows a comparison and applies it only on request', async t => {
  const plan = { ...sample(), routeMode:'walking' }
  const stops = ['故宫','景山 & 北门','什刹海']
  const leg = seconds => ({seconds,meters:500})
  const points = stops.map((name,index) => ({name, lat:39 + index/100, lng:116,coordType:'wgs84'}))
  const route = { provider:'osm', status:'ok', mode:'walking', stops, points, issues:[], locked:[2], compared:2,
    original:{order:[0,1,2], seconds:2700, meters:1000, legs:[leg(1200),leg(1500)]},
    suggestion:{order:[1,0,2], seconds:1500, meters:1000, legs:[leg(600),leg(900)]} }
  let sent
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/travel/budget') return budgetResponse(options.body)
    sent = {url,body:JSON.parse(options.body)}
    return Response.json({code:200,data:route})
  })
  await mountDetail(t, plan)
  assert.equal(document.querySelectorAll('.lock-slots input')[2].checked, true)
  click('.check-day')
  await flush()
  assert.deepEqual(sent,{url:'/api/travel/routes',body:{city:'北京',mode:'walking',stops,locked:[2]}})
  assert.match(find('.day-routing').textContent,/20 分钟/)
  assert.equal(find('.spot-name').textContent, '故宫')
  click('.apply-order')
  await flush()
  assert.equal(find('.spot-name').textContent, '景山 & 北门')
  assert.equal(find('.apply-order'), null)
  const href = new URL(find('a.route-link').href)
  assert.equal(href.searchParams.get('coord_type'),'wgs84')
  assert.match(href.searchParams.get('origin'), /39\.01,116\|name:景山 & 北门/)
  const saved = JSON.parse(sessionStorage.getItem('travelPlan'))
  assert.equal(saved.dailyItinerary[0].route.original.seconds, 1500)
  assert.equal(saved.dailyItinerary[0].evening.spot, '什刹海')
  assert.equal(saved._dirty,true)
  assert.equal(saved.totalBudget,plan.totalBudget)
  click('.edit-slot')
  await nextTick()
  await input(find('.slot-editor input'),'颐和园')
  click('.apply-slot')
  await flush()
  assert.equal(JSON.parse(sessionStorage.getItem('travelPlan')).dailyItinerary[0].route, undefined)
  assert.equal(new URL(find('a.route-link').href).searchParams.get('origin'), '颐和园')
})

test('late review results cannot replace the day after changing mode', async t => {
  let finish
  t.mock.method(globalThis,'fetch', (url, options) => url === '/api/travel/budget'
    ? budgetResponse(options.body) : new Promise(resolve => { finish = resolve }))
  const plan = sample()
  await mountDetail(t, plan)
  click('.check-day')
  const select = find('.route-mode')
  select.value = 'driving'
  select.dispatchEvent(new window.Event('change'))
  await nextTick()
  finish(Response.json({code:200,data:{mode:'transit',status:'ok'}}))
  await flush()
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')),plan)
  assert.equal(find('.apply-order'), null)
})

test('a changed hotel clears stale route costs and survives a stop edit until rechecked', async t => {
  const plan = {...sample(),routeMode:'walking'}
  const day = plan.dailyItinerary[0]
  day.route = {mode:'walking',status:'ok',provider:'osm',stops:[day.morning.spot,day.afternoon.spot,day.evening.spot],
    locked:[2],points:[null,null,null,null],base:'北京饭店',original:{seconds:240,meters:400,
      legs:Array(4).fill({seconds:60,meters:100})},issues:[]}
  await mountDetail(t,plan)
  assert.match(find('.day-schedule').textContent,/地图估算/)
  await input(find('.route-base'),'王府井')
  assert.doesNotMatch(find('.day-schedule').textContent,/地图估算/)
  assert.equal(JSON.parse(sessionStorage.getItem('travelPlan')).dailyItinerary[0].route,undefined)
  click('.edit-slot')
  await nextTick()
  await input(find('.slot-editor input'),'鼓楼')
  click('.apply-slot')
  await flush()
  assert.equal(find('.route-base').value,'王府井')
})

test('saved Xishuangbanna trips use a recognized map region without rewriting the itinerary', async t => {
  const plan = { ...sample(), city: '西双版纳', _savedId: 12 }
  const day = plan.dailyItinerary[0]
  day.morning = slot('曼听公园')
  day.afternoon = slot('澜沧江夜市（告庄星光夜市）')
  day.evening = slot('告庄西双景')
  await mountDetail(t, plan)
  const [first, second] = Array.from(document.querySelectorAll('a.route-link'), el => new URL(el.href).searchParams)
  assert.equal(first.get('region'), '西双版纳傣族自治州')
  assert.equal(first.get('coord_type'), 'bd09mc')
  assert.equal(first.get('origin'), 'latlng:2495396.38,11222753.05|name:曼听公园')
  assert.equal(first.get('destination'), 'latlng:2496785.02,11224086.85|name:告庄星光夜市')
  assert.equal(second.get('region'), '西双版纳傣族自治州')
  assert.equal(second.get('coord_type'), 'bd09mc')
  assert.equal(second.get('origin'), first.get('destination'))
  assert.equal(second.get('destination'), 'latlng:2497423,11224124.32|name:告庄西双景')
  assert.equal(find('.trip-header h2').textContent, '西双版纳')
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')), plan)
})

test('Gaozhuang to Manting uses two distinct locations in the selected travel mode', async t => {
  const plan = { ...sample(), city: '西双版纳' }
  const day = plan.dailyItinerary[0]
  day.morning = slot('告庄西双景')
  day.afternoon = slot('曼听公园')
  day.evening = slot('澜沧江夜市（告庄星光夜市）')
  await mountDetail(t, plan)
  for (const mode of ['transit', 'driving', 'walking']) {
    const select = find('.route-mode')
    select.value = mode
    select.dispatchEvent(new window.Event('change'))
    await nextTick()
    const params = new URL(find('a.route-link').href).searchParams
    assert.equal(params.get('mode'), mode)
    assert.equal(params.get('coord_type'), 'bd09mc')
    assert.equal(params.get('origin'), 'latlng:2497423,11224124.32|name:告庄西双景')
    assert.equal(params.get('destination'), 'latlng:2495396.38,11222753.05|name:曼听公园')
  }
})

test('garden transfers show the park guide and a city return waits for a real destination', async t => {
  const plan = { ...sample(), city: '西双版纳', days: 2, _savedId: 9 }
  plan.dailyItinerary[0].morning = slot('告庄西双景')
  plan.dailyItinerary.push({ day: 2, date:'第2天', morning:slot('中科院西双版纳热带植物园（西区）'),
    afternoon:slot('热带植物园（东区雨林区）'), evening:slot('返回市区休整') })
  await mountDetail(t, plan)
  document.querySelectorAll('.van-collapse-item__title')[1].click()
  await flush()
  const garden = document.querySelectorAll('.day-schedule')[1]
  assert.equal(garden.querySelector('a.route-link'), null)
  assert.equal(new URL(garden.querySelector('.park-guide a').href).hostname, 'www.xtbg.ac.cn')
  assert.match(garden.textContent, /热带雨林站/)
  assert.match(garden.textContent, /西门/)
  const dest = garden.querySelector('[aria-label="路线终点"]')
  assert.equal(dest.value, '')
  await input(dest, '  返回市区修整  ')
  assert.equal(garden.querySelector('a.route-link'), null)
  await input(dest, '返回景洪市区休整')
  assert.equal(garden.querySelector('a.route-link'), null)
  garden.querySelector('.use-first-stop').click()
  await nextTick()
  const route = () => new URL(garden.querySelector('a.route-link').href).searchParams
  assert.equal(route().get('origin'), 'latlng:2487861.86,11271358.94|name:西双版纳热带植物园西门')
  assert.equal(route().get('destination'), 'latlng:2497423,11224124.32|name:告庄西双景')
  assert.equal(route().get('mode'), 'driving')
  assert.match(garden.querySelector('a.route-link').textContent, /驾车/)
  await input(dest, ' 景洪市勐泐大道16号 ')
  assert.equal(route().get('destination'), '景洪市勐泐大道16号')
  assert.equal(find('.route-mode').value, 'transit')
  await input(dest, '  ')
  assert.equal(garden.querySelector('a.route-link'), null)
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')), plan)
})

test('an activity in either endpoint can be filled in without changing a real hotel or the itinerary', async t => {
  const plan = sample()
  const day = plan.dailyItinerary[0]
  day.morning = slot('自由活动')
  day.afternoon = slot('北京饭店')
  day.evening = slot('返回酒店休息')
  await mountDetail(t, plan)
  assert.equal(find('a.route-link'), null)
  await input(find('[aria-label="路线起点"]'), '故宫')
  await input(find('[aria-label="路线终点"]'), '天坛')
  const [first, second] = Array.from(document.querySelectorAll('a.route-link'), el => new URL(el.href).searchParams)
  assert.equal(first.get('origin'), '故宫')
  assert.equal(first.get('destination'), '北京饭店')
  assert.equal(second.get('origin'), '北京饭店')
  assert.equal(second.get('destination'), '天坛')
  assert.equal(second.get('mode'), 'transit')
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')), plan)
})

test('a riverside market without the Gaozhuang alias is not redirected to the star market', async t => {
  const plan = { ...sample(), city: '云南西双版纳' }
  plan.dailyItinerary[0].morning = slot('澜沧江夜市')
  plan.dailyItinerary[0].afternoon = slot('澜沧江夜市 (告庄星光夜市)')
  await mountDetail(t, plan)
  const params = new URL(find('.route-link').href).searchParams
  assert.equal(params.get('region'), '西双版纳傣族自治州')
  assert.equal(params.get('origin'), '澜沧江夜市')
  assert.equal(params.get('destination'), 'latlng:2496785.02,11224086.85|name:告庄星光夜市')
})

test('a walk ending at Manting Park resolves the attraction, not its bus stop', async t => {
  const plan = { ...sample(), city: '西双版纳傣族自治州' }
  plan.dailyItinerary[0].morning = slot('告庄星光夜市')
  plan.dailyItinerary[0].afternoon = slot('曼听公园')
  plan.dailyItinerary[0].evening = slot('曼听公园-公交站')
  await mountDetail(t, plan)
  const mode = find('.route-mode')
  mode.value = 'walking'
  mode.dispatchEvent(new window.Event('change'))
  await nextTick()
  const [first, second] = Array.from(document.querySelectorAll('a.route-link'), el => new URL(el.href).searchParams)
  assert.equal(first.get('origin'), 'latlng:2496785.02,11224086.85|name:告庄星光夜市')
  assert.equal(first.get('destination'), 'latlng:2495396.38,11222753.05|name:曼听公园')
  assert.equal(first.get('mode'), 'walking')
  assert.equal(second.get('origin'), first.get('destination'))
  assert.equal(second.get('destination'), '曼听公园-公交站')
})

test('similarly named stops outside Xishuangbanna keep the original search area', async t => {
  const plan = { ...sample(), city: '南京' }
  plan.dailyItinerary[0].morning = slot('曼听公园')
  plan.dailyItinerary[0].afternoon = slot('告庄星光夜市')
  await mountDetail(t, plan)
  const params = new URL(find('.route-link').href).searchParams
  assert.equal(params.get('region'), '南京')
  assert.equal(params.get('origin'), '曼听公园')
  assert.equal(params.get('destination'), '告庄星光夜市')
  assert.equal(params.get('coord_type'), 'bd09ll')
})

test('only adjacent stops appear in Baidu links and modes can be changed', async t => {
  await mountDetail(t)
  assert.equal(document.querySelectorAll('a.route-link').length, 2)
  const link = () => new URL(find('a.route-link').href)
  assert.equal(link().origin + link().pathname, 'https://api.map.baidu.com/direction')
  assert.equal(link().searchParams.get('origin'), '故宫')
  assert.equal(link().searchParams.get('destination'), '景山 & 北门')
  assert.equal(link().searchParams.get('region'), '北京')
  assert.equal(link().searchParams.get('mode'), 'transit')
  assert.equal(link().searchParams.get('output'), 'html')
  const mode = find('select.route-mode')
  mode.value = 'walking'
  mode.dispatchEvent(new window.Event('change'))
  await nextTick()
  assert.equal(link().searchParams.get('mode'), 'walking')
})

test('save, replace a stop, update the same record and consult using the new route', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, {method,body}) => {
    if (url === '/api/travel/budget') return budgetResponse(body)
    const { plan } = JSON.parse(body)
    calls.push({url,method,plan})
    return Response.json({code:200,data:{id:17,plan}})
  })
  await mountDetail(t)
  click('.save-plan')
  await flush()
  const estimate = {budgetLimit:199.25, budgetOptions:{people:1, rooms:1, tier:'comfort'},
    totalBudget:120, budgetBreakdown:{accommodation:0, food:100, transportation:0, tickets:0, other:20}}
  assert.deepEqual(calls[0], {url:'/api/plans',method:'POST',plan:{...sample(),...estimate}})
  assert.equal(find('.save-plan').disabled, true)
  click('.edit-slot')
  await nextTick()
  await input(find('.slot-editor input'), ' 天坛 ')
  click('.apply-slot')
  await flush()
  assert.equal(new URL(find('a.route-link').href).searchParams.get('origin'),'天坛')
  assert.equal(find('.save-plan').disabled, false)
  click('.save-plan')
  await flush()
  assert.equal(calls[1].url, '/api/plans/17')
  assert.equal(calls[1].method, 'PUT')
  const saved = calls[1].plan
  assert.equal(saved._savedId, undefined)
  assert.equal(saved._dirty, undefined)
  assert.equal(saved.dailyItinerary[0].morning.spot,'天坛')
  assert.doesNotMatch(JSON.stringify(saved), /故宫介绍/)
  assert.equal(saved.budgetLimit, 199.25)
  assert.equal(saved.totalBudget, 120)
  assert.equal(JSON.parse(sessionStorage.getItem('travelPlan'))._savedId,17)
  click('.consult-plan')
  await flush()
  const message = sessionStorage.getItem('chatContext')
  assert.match(message,/少走路/)
  assert.match(message,/天坛/)
  assert.doesNotMatch(message,/故宫/)
})

test('cancel keeps the original stop and a failed save remains retryable', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => url === '/api/travel/budget'
    ? budgetResponse(options.body) : Response.json({message:'保存失败'}, {status:503}))
  await mountDetail(t)
  click('.edit-slot')
  await nextTick()
  await input(find('.slot-editor input'), '')
  assert.equal(find('.apply-slot').disabled, true)
  click('.cancel-slot')
  await nextTick()
  click('.save-plan')
  await flush()
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')),sample())
  assert.equal(find('.save-plan').disabled,false)
})

test('changing days cannot hide an unfinished edit', async t => {
  const plan = sample()
  plan.days = 2
  plan.dailyItinerary.push({ ...plan.dailyItinerary[0], day: 2, date: '第2天' })
  await mountDetail(t, plan)
  click('.edit-slot')
  await nextTick()
  const titles = document.querySelectorAll('.van-collapse-item__title')
  titles[1].click()
  await nextTick()
  assert.equal(titles[0].getAttribute('aria-expanded'), 'true')
})

test('old Guangzhou plans show one useful set of reminders in the view and consultation', async t => {
  t.mock.method(globalThis, 'fetch', async (_, options) => budgetResponse(options.body))
  const plan = sample()
  plan.city = '广州'
  plan.tips = ['广州天气湿热多雨，随身带伞和饮用水。', '广州塔建议提前预约入场时段。']
  plan.warnings = [
    '本地参考资料未收录上述景点信息，门票、开放时间和预约要求均需通过景区官方渠道核实',
    '所有票价、交通时长和预算为估算值，非实时价格，请以官方公布为准',
    '行程以最后一个公共地点结束，住宿地点未知，请按自己的住宿位置导航返回',
    '行程和费用仅供参考，出行前请通过官方渠道核实票价、预约和开放时间。',
    '以上门票、开放时间、预约要求与交通均为本地参考资料或估算，非实时信息，请通过景区官方渠道核实',
    '预算为全团参考上限，住宿与餐饮为预留估算，实际花费以现场为准',
    '未提供住宿地点，每日路线以最后一个公共地点结束，请按自己的住处导航',
    '第3天的多个时段安排了「白云山」，请确认是否需要连续游览或再次前往。',
    ' 广州塔建议提前预约入场时段 ',
    '城际列车与景区直通车班次可能调整，出行前请再次确认',
    '多数博物馆周一闭馆，出行前用官方渠道核实开放时间与预约要求。',
    '部分日期未完成地图核对，可在当天行程里单独测算。',
    '暴雨时暂停登山，请留意白云山索道末班时间。'
  ]
  await mountDetail(t, plan)
  assert.equal(find('.warnings-card'), null)
  const expected = [...plan.tips, ...plan.warnings.slice(-4)]
  assert.deepEqual([...document.querySelectorAll('.tips-list li')].map(li => li.textContent), expected)
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')), plan)
  click('.consult-plan')
  await flush()
  const context = sessionStorage.getItem('chatContext')
  assert.doesNotMatch(context, /未收录|非实时|住宿地点未知|仅供参考|多个时段|预留估算|住处导航/)
  assert.equal(context.split('广州塔建议提前预约入场时段').length, 2)
  for (const item of expected) assert.ok(context.includes(item))
})

test('show three trip-specific reminders first and let readers expand the rest', async t => {
  const plan = sample()
  plan.days = 2
  plan.dailyItinerary.push({ day: 2, date: '第2天', morning: slot('天坛'), afternoon: slot('北海公园'), evening: slot('什刹海') })
  plan.tips = ['多雨时带伞', '故宫请提前预约', '备好交通卡']
  plan.warnings = ['第2天请留意末班车', '北海公园游船遇大风可能停航', '什刹海沿岸注意防滑']
  await mountDetail(t, plan)
  const shown = () => [...document.querySelectorAll('.tips-list li:not([hidden])')].map(li => li.textContent.trim())
  assert.deepEqual(shown(), ['第1天故宫请提前预约', '第2天请留意末班车', '第2天北海公园游船遇大风可能停航'])
  assert.deepEqual([...document.querySelectorAll('.tips-list .tip-day')].map(tag => tag.textContent), ['第1天', '第2天', '第2天'])
  assert.equal(find('.tips-card button').getAttribute('aria-expanded'), 'false')
  click('.tips-card button')
  await nextTick()
  assert.equal(shown().length, 6)
  assert.ok(shown().includes('什刹海沿岸注意防滑'))
  click('.tips-card button')
  await nextTick()
  assert.equal(shown().length, 3)
})

test('a saved plan with only old disclaimers has no reminder card', async t => {
  const plan = sample()
  plan.warnings = [
    '已调整行程，请核实新地点的票价、开放时间和预约要求。',
    '本行程及费用来自本地参考资料和模型估算，请出行前通过官方渠道核实。',
    '总预算3000元为估算分配，各项合计不超过预算，实际支出可能因季节与选择而浮动。'
  ]
  await mountDetail(t, plan)
  assert.equal(find('.tips-card, .warnings-card'), null)
})

test('changing a repeated stop removes the obsolete reminder from the saved draft', async t => {
  const plan = sample()
  plan.dailyItinerary[0].afternoon = slot('故宫')
  plan.warnings = ['提前核实开放时间', '第1天的多个时段安排了「故宫」，请确认是否需要连续游览或再次前往。']
  await mountDetail(t, plan)
  click('.edit-slot')
  await nextTick()
  await input(find('.slot-editor input'), '天坛')
  click('.apply-slot')
  await flush()
  const { warnings } = JSON.parse(sessionStorage.getItem('travelPlan'))
  assert.ok(warnings.includes('提前核实开放时间'))
  assert.doesNotMatch(warnings.join(''), /多个时段/)
  assert.doesNotMatch(warnings.join(''), /已调整行程/)
})

test('a pending save finishes before the user can leave for the list', async t => {
  let resolve
  t.mock.method(globalThis, 'fetch', (url, options) => url === '/api/travel/budget'
    ? budgetResponse(options.body) : new Promise(done => { resolve = done }))
  const { router } = await mountDetail(t)
  click('.save-plan')
  await router.push('/plans')
  const pendingPath = router.currentRoute.value.path
  resolve(Response.json({code:200,data:{ id:5, plan:sample() }}))
  await flush()
  assert.equal(pendingPath, '/detail')
  await router.push('/plans')
  assert.equal(router.currentRoute.value.path, '/plans')
  assert.equal(JSON.parse(sessionStorage.getItem('travelPlan'))._savedId,5)
})
