import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, flush } from './vueSetup.js'

const { default: appRouter } = await import('../src/router/index.js')
const { useAuthStore } = await import('../src/stores/auth.js')
const first = { id: 13, city: '杭州', days: 1, totalBudget: 555.25, updatedAt: '2026-12-12T08:15:00' }
const second = { ...first, id: 10, city: '北京', days: 3 }
const payload = data => Response.json({ code: 200, data })
const page = (content, number = 0, last = true) => payload({ content, number, last })
const button = text => [...document.querySelectorAll('button')].find(el => el.textContent.includes(text))
async function click(el) {
  assert.ok(el, 'Expected a visible control')
  el.click()
  await flush()
}
async function mountPlans(t, fetch) {
  t.mock.method(globalThis, 'fetch', fetch)
  const route = appRouter.getRoutes().find(row => row.path === '/plans')
  assert.equal(route?.meta.requiresAuth, true)
  const { default: Plans } = await route.components.default()
  return mountView(t, Plans, { path: '/plans' })
}

test('profile has a shortcut to saved plans', async t => {
  const { default: Profile } = await import('../src/views/Profile.vue')
  const { router } = await mountView(t, Profile, { path: '/profile' })
  await click([...document.querySelectorAll('.van-cell')].find(el => el.textContent.includes('我的行程')))
  assert.equal(router.currentRoute.value.path, '/plans')
})

test('browse two pages and open the full plan with its saved ID for editing', async t => {
  const plan = { success: true, city: '北京', days: 3, totalBudget: 555.25, tips: ['提前预约'] }
  const { router } = await mountPlans(t, async (url, options) => {
    if (options.headers.get('Authorization') !== 'Bearer token') return Response.json({}, { status: 403 })
    if (url === '/api/plans?page=0&size=20') return page([first], 0, false)
    if (url === '/api/plans?page=1&size=20') return page([second], 1)
    if (url === '/api/plans/10') return payload({ id: 10, plan, updatedAt: second.updatedAt })
    throw new Error(url)
  })
  assert.match(document.body.textContent, /杭州/)
  assert.match(document.body.textContent, /555\.25/)
  await click(button('加载更多'))
  assert.match(document.body.textContent, /杭州/)
  assert.match(document.body.textContent, /北京/)
  assert.equal(button('加载更多'), undefined)
  await click(button('北京'))
  assert.equal(router.currentRoute.value.path, '/detail')
  assert.deepEqual(JSON.parse(sessionStorage.getItem('travelPlan')), { ...plan, _savedId: 10 })
})

test('cancel sends no delete, confirmation removes only the matching local plan', async t => {
  const removed = []
  await mountPlans(t, async (url, options) => {
    if (options.method === 'DELETE') { removed.push(url); return payload({ message: '已删除' }) }
    return page([first, second])
  })
  const draft = JSON.stringify({ city: '北京', _savedId: 10 })
  sessionStorage.setItem('travelPlan', draft)
  await click(button('删除'))
  assert.match(document.querySelector('[role="dialog"]').textContent, /杭州/)
  await click(button('取消'))
  assert.deepEqual(removed, [])
  await click(button('删除'))
  await click(button('确认删除'))
  assert.deepEqual(removed, ['/api/plans/13'])
  assert.equal(sessionStorage.getItem('travelPlan'), draft)
  assert.equal(button('杭州'), undefined)
  await click(button('删除'))
  await click(button('确认删除'))
  assert.deepEqual(removed, ['/api/plans/13', '/api/plans/10'])
  assert.equal(sessionStorage.getItem('travelPlan'), null)
  assert.ok(document.querySelector('.van-empty'))
})

test('two deletions with a failed page refresh do not skip the plan that shifted to page one', async t => {
  const plans = Array.from({ length: 21 }, (_, i) => ({ ...first, id: i + 1, city: '行程' + (i + 1) }))
  await mountPlans(t, async (url, options) => {
    if (options.method === 'DELETE') {
      plans.splice(plans.findIndex(plan => url === '/api/plans/' + plan.id), 1)
      return payload({ message: '已删除' })
    }
    if (url !== '/api/plans?page=0&size=20') throw new Error(url)
    if (plans.length === 20) return Response.json({ message: '网络异常' }, { status: 503 })
    return page(plans.slice(0, 20), 0, plans.length <= 20)
  })
  await click(button('删除'))
  await click(button('确认删除'))
  assert.ok(button('重试'))
  await click(button('删除'))
  await click(button('确认删除'))
  assert.ok(button('行程21'))
  assert.equal(document.querySelectorAll('article').length, 19)
})

test('list failures can be retried and an empty account can start planning', async t => {
  let offline = true
  const { router } = await mountPlans(t, async () => {
    if (offline) return Response.json({ message: '网络异常' }, { status: 503 })
    return page([])
  })
  assert.match(document.body.textContent, /网络异常/)
  offline = false
  await click(button('重试'))
  assert.doesNotMatch(document.body.textContent, /网络异常/)
  await click(button('去规划'))
  assert.equal(router.currentRoute.value.path, '/')
})

test('account changes discard a late detail result and clear the list', async t => {
  const pending = Promise.withResolvers()
  let signal
  const { router } = await mountPlans(t, async (url, options) => {
    if (url === '/api/plans/13') { signal = options.signal; return pending.promise }
    return page([first])
  })
  await click(button('杭州'))
  useAuthStore().setAuth('other', { userId: 2 })
  pending.resolve(payload({ id: 13, plan: { success: true, city: '杭州' } }))
  await flush()
  assert.equal(signal.aborted, true)
  assert.doesNotMatch(document.body.textContent, /杭州/)
  assert.equal(sessionStorage.getItem('travelPlan'), null)
  assert.equal(router.currentRoute.value.path, '/plans')
})
