import { slotWithTravel } from './dayRoute.js'

const limit = 14000
export const slots = [['morning', '上午'], ['afternoon', '下午'], ['evening', '晚上']]
const costLabels = { accommodation: '住宿', food: '餐饮', transportation: '交通', tickets: '门票', other: '其他费用' }
const travelLabels = { transit:'公交', walking:'步行', driving:'驾车', taxi:'打车' }
const money = value => typeof value === 'number' || /^\d+(?:\.\d+)?$/.test(String(value)) ? value + '元' : String(value)

// Older saved plans contain automatic notices alongside the actual travel advice.
// Match only generic sentences so a venue-specific closure or transport warning survives.
const automaticNotices = [
  /^第\d+天的多个时段安排了「.+」请确认是否需要连续游览或再次前往$/,
  /^已调整行程(?:请核实新地点的票价开放时间和预约要求|费用和出行提示仍按原计划估算请重新核实)$/,
  /^本?行程(?:和|及)费用(?:仅供参考|来自本地参考资料和模型估算)(?:请?出行前请?通过官方渠道核实(?:票价预约和开放时间)?)?$/,
  /^请?以(?:景区)?官方(?:公告|公布|信息)为准$/,
  /^本地(?:参考)?资料未收录(?:上述|以上|相关)?景点信息(?:门票开放时间和预约要求均需通过景区官方渠道核实)?$/,
  /^(?:本行程中的|所有)?票价交通时长和预算均?为估算值非实时价格请以官方公布为准$/,
  /^(?:以上|上述)?门票开放时间预约要求(?:与|和|及)交通均?为本地参考资料或估算(?:非实时信息)?(?:请通过(?:景区)?官方渠道核实)?$/,
  /^(?:行程以最后一个公共地点结束)?(?:住宿地点未知|未提供住宿地点)(?:每日路线以最后一个公共地点结束)?请按自己的(?:住宿位置|住宿地点|住处)导航(?:返回)?$/,
  /^预算为全团参考上限住宿(?:与|和)餐饮为预留估算(?:实际花费以现场为准)?$/,
  /^总预算[\d.]+元为估算分配各项合计不超过预算实际支出可能因季节与选择而浮动$/,
  /^住宿费用按\d+晚每晚约[\d.]+元的本地估算给出实际价格请自行核实$/
]

export function planReminders(plan) {
  const seen = new Set()
  function clean(values) {
    if (!Array.isArray(values)) return []
    return values.map(value => {
      if (typeof value !== 'string') return ''
      const sentences = value.match(/[^。！？；;\n]+[。！？；;]?/g) || []
      return sentences.filter(sentence => {
        const key = sentence.replace(/[\s，,、。；;！!]/g, '')
        if (!key || seen.has(key) || automaticNotices.some(pattern => pattern.test(key))) return false
        seen.add(key)
        return true
      }).join('').trim().replace(/[；;]$/, '')
    }).filter(Boolean)
  }
  return { tips: clean(plan?.tips), warnings: clean(plan?.warnings) }
}

export function buildPlanContext(plan) {
  const { tips, warnings } = planReminders(plan)
  const shorten = (value, maxLength) => {
    const text = String(value || '')
    return text.length > maxLength ? (maxLength ? text.slice(0, maxLength) + '…' : '') : text
  }
  function render(maxDescription = Infinity) {
    const lines = ['请结合我的以下旅行安排，帮我提供建议和注意事项。',
      '目的地：' + plan.city, '旅行天数：' + plan.days + '天']
    if (plan.budgetOptions && plan.budgetLimit != null) {
      const { people, rooms, tier } = plan.budgetOptions
      lines.push('全团预算上限：' + money(plan.budgetLimit), '已估金额：' + money(plan.totalBudget) + '（含备用金）',
        people + '人，' + rooms + '间，' + ({economy:'经济', comfort:'舒适', premium:'品质'})[tier] + '档')
      if (plan.budgetEstimate?.pending) lines.push('未计入的门票或交通费用共' + plan.budgetEstimate.pending + '项，待核实，不能视作免费。')
    } else lines.push('总预算：' + money(plan.totalBudget))
    if (plan.preferences) lines.push('旅行偏好：' + plan.preferences)
    if (maxDescription !== Infinity) lines.push('（部分较长的介绍已缩短）')
    for (const day of plan.dailyItinerary || []) {
      lines.push('', '第' + day.day + '天')
      for (const [field, label] of slots) {
        const value = slotWithTravel(day, field)
        if (!value) continue
        if (typeof value === 'string') { lines.push(label + '：' + value); continue }
        const details = [value.spot || value.name || '待定']
        if (value.duration) details.push('游览时间：' + value.duration)
        if (value.ticket !== undefined && value.ticket !== null && value.ticket !== '') details.push('门票：' + money(value.ticket))
        const previous = field === 'afternoon' ? 'morning' : field === 'evening' ? 'afternoon' : null
        const choice = previous && plan.routeMode === 'auto' && day.travelModes?.[previous]
        if (Object.hasOwn(travelLabels, choice)) details.push('已选交通方式：' + travelLabels[choice])
        else if (value.transportation) details.push('交通：' + value.transportation)
        const description = shorten(value.description, maxDescription)
        if (description) details.push(description)
        lines.push(label + '：' + details.join('；'))
      }
    }
    const costs = Object.entries(plan.budgetBreakdown || {}).filter(([, value]) => value !== null && value !== undefined)
    if (costs.length) {
      lines.push('', '预算明细：')
      for (const [key, value] of costs) {
        const label = key === 'other' && plan.budgetOptions ? '备用金' : costLabels[key]
        const pending = plan.budgetEstimate?.items?.[key]?.some(item => item.amount == null)
        const cost = pending && value === 0 ? '待核实' : money(value) + (pending ? '（部分未计入）' : '')
        lines.push('- ' + (label || '其他费用') + '：' + cost)
      }
    }
    for (const [values, label] of [[tips, '温馨提示'], [warnings, '注意事项']]) {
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
