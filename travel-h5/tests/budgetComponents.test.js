import test from 'node:test'
import assert from 'node:assert/strict'
import { mountView, nextTick } from './vueSetup.js'

const { h, reactive } = await import('vue')
const find = selector => document.querySelector(selector)
async function click(selector) {
  find(selector).click()
  await nextTick()
}

test('the group can share rooms, switch tier and plan a day trip without rooms', async t => {
  const { default: Options } = await import('../src/components/BudgetOptions.vue')
  const state = reactive({ days: 3, options: { people: 1, rooms: 1, tier: 'comfort' } })
  await mountView(t, { render: () => h(Options, {
    days: state.days, modelValue: state.options, 'onUpdate:modelValue': value => { state.options = value }
  }) })
  assert.equal(find('[aria-label="减少人数"]').disabled, true)
  assert.equal(find('[aria-label="增加房间"]').disabled, true)
  await click('[aria-label="增加人数"]')
  await click('[aria-label="增加人数"]')
  await click('[data-tier="economy"]')
  assert.deepEqual(state.options, { people: 3, rooms: 2, tier: 'economy' })
  await click('[aria-label="增加房间"]')
  assert.equal(state.options.rooms, 3)
  await click('[aria-label="减少人数"]')
  assert.ok(state.options.rooms <= state.options.people)
  state.days = 1
  await nextTick()
  assert.equal(find('[aria-label="增加房间"]'), null)
})

test('the budget distinguishes pending tickets from zero fares and shows overspend to the cent', async t => {
  const { default: Table } = await import('../src/components/BudgetTable.vue')
  const report = reactive({
    totalBudget: 160.01, budgetLimit: 160, budgetOptions: { people: 1, rooms: 1, tier: 'comfort' },
    budgetBreakdown: { accommodation: 0, food: 120, transportation: 0, tickets: 0, other: 40.01 },
    budgetEstimate: { pending: 1, suggestions: ['下调餐饮标准'], items: {
      accommodation: [{label: '当天往返', amount: 0}], food: [{label: '一人三餐', amount: 120}],
      transportation: [{label: '步行', amount: 0}], tickets: [{label: '博物馆', amount: null}],
      other: [{label: '备用金', amount: 40.01}]
    } }
  })
  let edits = 0
  await mountView(t, { render: () => h(Table, { report, onEdit: () => edits++ }) })
  assert.match(find('.budget-balance').textContent, /超出.*¥0\.01/)
  assert.equal(find('.total-amount').textContent, '¥160.01')
  assert.match(find('.budget-table').textContent, /下调餐饮标准/)
  assert.match(find('[data-cost="transportation"]').textContent, /¥0/)
  assert.doesNotMatch(find('[data-cost="tickets"]').textContent, /¥0/)
  report.budgetEstimate.items.tickets.push({label:'免费公园', amount:0})
  await nextTick()
  assert.doesNotMatch(find('[data-cost="tickets"] summary').textContent, /¥0/)
  assert.match(find('[data-cost="tickets"] summary').textContent, /待核实/)
  await click('[data-cost="tickets"] summary')
  assert.match(find('[data-cost="tickets"]').textContent, /博物馆.*待核实/)
  await click('.edit-budget')
  assert.equal(edits, 1)
  report.budgetLimit = 300
  await nextTick()
  assert.match(find('.budget-balance').textContent, /剩余.*¥139\.99/)
  assert.doesNotMatch(find('.budget-table').textContent, /下调餐饮标准/)
})
