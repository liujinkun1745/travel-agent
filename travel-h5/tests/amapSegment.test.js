import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, nextTick } from './vueSetup.js'
const { h, reactive } = await import('vue')
const { default: AmapSegment } = await import('../src/components/AmapSegment.vue')

const find = selector => document.querySelector(selector)
async function click(selector) {
  const button = find(selector)
  assert.ok(button, selector)
  button.click()
  await nextTick()
  // Wait for the teleported Vant dialog to finish its leave transition.
  if (document.querySelector('.amap-sheet[class*="-leave-active"]')) {
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
  }
}

async function render(t) {
  const changes = []
  const state = reactive({
    origin: '莲花山公园', destination: '深圳博物馆', selected: null,
    route: {
      points: [
        { coordType: 'gcj02', name: '莲花山公园 & 南门', lng: 114.06, lat: 22.56 },
        { coordType: 'gcj02', name: '深圳博物馆', lng: 114.07, lat: 22.55 }
      ],
      recommended: 1, reason: '直达，无需换乘', issues: [],
      options: [
        { mode: 'walking', seconds: 1860, meters: 2100, title: '全程步行', steps: ['沿路向南'] },
        { mode: 'transit', seconds: 960, meters: 2500, title: '地铁 4 号线', steps: ['到达市民中心站'],
          walkMeters: 470, walkSeconds: 360, transfers: 0, cost: 2 },
        { mode: 'taxi', seconds: 540, meters: 2900, title: '经金田路', steps: [] },
        { mode: 'transit', seconds: 1080, meters: 2750, title: '公交 A → B', steps: ['在中途站换乘 B'],
          walkMeters: 150, transfers: 1, cost: 3 }
      ]
    }
  })
  await mountView(t, {
    render: () => h(AmapSegment, { ...state, onSelect: i => { changes.push(i); state.selected = i } })
  })
  return { state, changes }
}

test('the recommended option shows walking time, transfers and fare; browsing never applies a route', async t => {
  const { changes } = await render(t)
  const text = find('.amap-summary').textContent
  for (const token of ['地铁 4 号线', '16 分钟', '470 米', '6 分钟', '直达', '¥2']) assert.ok(text.includes(token), token)
  await click('.amap-summary')
  assert.equal(document.querySelectorAll('.path-choice').length, 2)
  assert.match(find('.amap-sheet').textContent, /到达市民中心站/)
  const query = new URL(find('.amap-nav').href).searchParams
  assert.equal(query.get('from'), '114.06,22.56,莲花山公园 & 南门')
  assert.equal(query.get('to'), '114.07,22.55,深圳博物馆')
  assert.equal(query.get('mode'), 'bus')
  await click('.path-choice:last-child')
  assert.match(find('.amap-sheet').textContent, /在中途站换乘 B/)
  await click('.close-sheet')
  assert.deepEqual(changes, [])
  await click('.amap-summary')
  assert.match(find('.amap-sheet').textContent, /到达市民中心站/)
  await click('.path-choice:last-child')
  await click('.apply-path')
  assert.deepEqual(changes, [3])
  assert.match(find('.amap-summary').textContent, /公交 A → B/)
  assert.doesNotMatch(find('.amap-summary').textContent, /无需换乘/)
})

test('unavailable modes stay disabled, taxi is labelled as an estimate, and zero is a valid choice', async t => {
  const { state, changes } = await render(t)
  await click('.amap-summary')
  assert.equal(find('[data-mode="driving"]').disabled, true)
  await click('[data-mode="taxi"]')
  assert.match(find('.amap-sheet').textContent, /驾车.*估/)
  assert.doesNotMatch(find('.amap-sheet').textContent, /¥/)
  assert.equal(new URL(find('.amap-nav').href).searchParams.get('mode'), 'car')
  await click('[data-mode="walking"]')
  assert.equal(new URL(find('.amap-nav').href).searchParams.get('mode'), 'walk')
  state.saving = true
  await nextTick()
  await click('.apply-path')
  assert.deepEqual(changes, [])
  state.saving = false
  state.route.points[1] = null
  await nextTick()
  assert.equal(find('.amap-nav'), null)
  await click('.apply-path')
  assert.deepEqual(changes, [0])
  assert.match(find('.amap-summary').textContent, /31 分钟/)
})

test('the recommended bus stays visible after switching modes, with navigation anchored to the path', async t => {
  const { state, changes } = await render(t)
  state.route.recommended = 3
  state.selected = 2
  state.route.options[3].polyline = [[114.061,22.561],[114.071,22.551]]
  await click('.amap-summary')
  await click('[data-mode=transit]')
  assert.match(find('.path-choice').textContent, /公交 A/)
  assert.equal(find('.path-choice').getAttribute('aria-pressed'), 'true')
  const query = new URL(find('.amap-nav').href).searchParams
  assert.equal(query.get('from'), '114.061,22.561,莲花山公园 & 南门')
  assert.equal(query.get('to'), '114.071,22.551,深圳博物馆')
  await click('.apply-path')
  assert.deepEqual(changes, [3])
})
