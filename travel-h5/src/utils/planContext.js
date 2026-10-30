const limit = 14000
const slots = [['morning', '上午'], ['afternoon', '下午'], ['evening', '晚上']]
const costLabels = { accommodation: '住宿', food: '餐饮', transportation: '交通', tickets: '门票', other: '其他费用' }
const money = value => typeof value === 'number' || /^\d+(?:\.\d+)?$/.test(String(value)) ? value + '元' : String(value)

export function buildPlanContext(plan) {
  const shorten = (value, maxLength) => {
    const text = String(value || '')
    return text.length > maxLength ? (maxLength ? text.slice(0, maxLength) + '…' : '') : text
  }
  function render(maxDescription = Infinity) {
    const lines = ['请结合我的以下旅行安排，帮我提供建议和注意事项。',
      '目的地：' + plan.city, '旅行天数：' + plan.days + '天', '总预算：' + money(plan.totalBudget)]
    if (maxDescription !== Infinity) lines.push('（部分较长的介绍已缩短）')
    for (const day of plan.dailyItinerary || []) {
      lines.push('', '第' + day.day + '天')
      for (const [field, label] of slots) {
        const value = day[field]
        if (!value) continue
        if (typeof value === 'string') { lines.push(label + '：' + value); continue }
        const details = [value.spot || value.name || '待定']
        if (value.duration) details.push('游览时间：' + value.duration)
        if (value.ticket !== undefined && value.ticket !== null && value.ticket !== '') details.push('门票：' + money(value.ticket))
        if (value.transportation) details.push('交通：' + value.transportation)
        const description = shorten(value.description, maxDescription)
        if (description) details.push(description)
        lines.push(label + '：' + details.join('；'))
      }
    }
    const costs = Object.entries(plan.budgetBreakdown || {}).filter(([, value]) => value !== null && value !== undefined)
    if (costs.length) {
      lines.push('', '预算明细：')
      for (const [key, value] of costs) lines.push('- ' + (costLabels[key] || '其他费用') + '：' + money(value))
    }
    for (const [values, label] of [[plan.tips, '温馨提示'], [plan.warnings, '注意事项']]) {
      if (!values?.length) continue
      lines.push('', label + '：')
      // Retain every reminder, including lists with more than ten items.
      for (const value of values) lines.push('- ' + shorten(value, maxDescription || 24))
    }
    return lines.join('\n')
  }
  for (const maxDescription of [Infinity, 320, 160, 80, 40, 16, 0]) {
    const context = render(maxDescription)
    if (context.length <= limit) return context
  }
  throw new Error('行程内容过长，请直接在对话中补充需要咨询的安排')
}
