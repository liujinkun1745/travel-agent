// 用户主动打开的示例，与模型生成的行程使用同一展示与保存流程。
export default {
  success: true,
  city: '北京',
  days: 1,
  totalBudget: 260,
  preferences: '示例行程 · 逛古建筑，傍晚在湖边散步',
  dailyItinerary: [{
    day: 1,
    date: '第1天',
    morning: { spot: '故宫博物院', duration: '3 小时', ticket: '按 60 元预留',
      transportation: '以预约的入院地点为准', description: '沿中轴线游览三大殿，给御花园留出半小时。' },
    afternoon: { spot: '景山公园', duration: '1.5 小时', ticket: '按 10 元预留',
      transportation: '从故宫北侧步行前往', description: '登上万春亭，回望刚刚走过的宫殿和屋脊。' },
    evening: { spot: '什刹海', duration: '2 小时', ticket: '湖边散步未计门票',
      transportation: '从景山公园出发，步行或乘公交', description: '沿前海慢走，在附近胡同吃一顿晚饭。' }
  }],
  budgetBreakdown: { accommodation: 0, food: 120, transportation: 40, tickets: 70, other: 30 },
  tips: ['出行前先确认开放日期、预约时段和入园地点。'],
  warnings: ['这是可编辑的示例，预算为预留金额，实时价格与开放情况请向景区核实。']
}
