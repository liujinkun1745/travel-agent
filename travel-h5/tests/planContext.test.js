import test from 'node:test'
import assert from 'node:assert/strict'

let buildPlanContext
try { ({ buildPlanContext } = await import('../src/utils/planContext.js')) } catch (error) {
  if (error.code !== 'ERR_MODULE_NOT_FOUND') throw error
}
test('consultation is a readable Chinese request containing itinerary, decimal costs and advice', () => {
  assert.equal(typeof buildPlanContext, 'function')
  const context = buildPlanContext({ city: '杭州', days: 1, totalBudget: 123.75,
    dailyItinerary: [{ day: 1, morning: { spot: '西湖', ticket: '免费', duration: '2小时', transportation: '地铁', description: '沿湖散步' }, afternoon: '灵隐寺', evening: { name: '夜游西湖', ticket: 12.75 } }],
    budgetBreakdown: { food: 40.25 }, tips: ['早出发'], warnings: ['注意防晒'] })
  assert.match(context, /目的地：杭州/)
  assert.match(context, /旅行天数：1天/)
  assert.match(context, /总预算：123\.75元/)
  assert.match(context, /第1天\n上午：西湖；游览时间：2小时；门票：免费；交通：地铁；沿湖散步/)
  assert.match(context, /下午：灵隐寺/)
  assert.match(context, /晚上：夜游西湖；门票：12\.75元/)
  assert.match(context, /餐饮：40\.25元/)
  assert.match(context, /温馨提示：\n- 早出发/)
  assert.match(context, /注意事项：\n- 注意防晒/)
  assert.doesNotMatch(context, /dailyItinerary|budgetBreakdown|slotFields|"city"|\{"/)
})
test('consultation keeps useful sentences when an old notice also contains boilerplate', () => {
  const context = buildPlanContext({ city: '广州', days: 4, totalBudget: 3333, tips: null, warnings: [
    '请以官方公告为准。白云山索道请提前确认末班车时间。',
    '行程和费用仅供参考，出行前请通过官方渠道核实票价、预约和开放时间。雨天注意台阶防滑。'
  ] })
  assert.match(context, /白云山索道请提前确认末班车时间/)
  assert.match(context, /雨天注意台阶防滑/)
  assert.doesNotMatch(context, /仅供参考|官方公告|官方渠道/)
})
test('long 30-day plan keeps every day and destination within chat input limit', () => {
  assert.equal(typeof buildPlanContext, 'function')
  const dailyItinerary = Array.from({ length: 30 }, (_, i) => ({ day: i + 1,
    morning: { spot: '上午景点' + i, duration: '2小时', description: '很长的介绍'.repeat(600) },
    afternoon: { spot: '下午景点' + i, transportation: '公交', description: '很长的介绍'.repeat(600) },
    evening: { spot: '晚上景点' + i, ticket: '12.75元', description: '很长的介绍'.repeat(600) } }))
  const tips = Array.from({ length: 12 }, (_, i) => '提醒事项' + i)
  const context = buildPlanContext({ city: '杭州', days: 30, totalBudget: 5000.75, dailyItinerary, tips, warnings: ['留意天气'] })
  assert.ok(context.length <= 14000)
  for (let i = 0; i < 30; i++) {
    assert.ok(context.includes('第' + (i + 1) + '天'))
    assert.ok(context.includes('上午景点' + i))
    assert.ok(context.includes('下午景点' + i))
    assert.ok(context.includes('晚上景点' + i))
  }
  for (const tip of tips) assert.ok(context.includes(tip))
  assert.match(context, /留意天气/)
  assert.match(context, /门票：12\.75元/)
  assert.doesNotMatch(context, /dailyItinerary|budgetBreakdown|slotFields|description|\{"/)
})
