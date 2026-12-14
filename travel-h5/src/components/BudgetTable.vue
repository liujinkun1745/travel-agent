<template>
  <div class="budget-table" :aria-busy="busy">
    <header>
      <h3 class="section-title">预算明细</h3>
      <button type="button" class="edit-budget" :disabled="busy || disabled" @click="emit('edit')">
        {{ busy ? '更新中…' : '调整预算' }}
      </button>
    </header>
    <div class="budget-total" :class="{ over: balance < 0 }" aria-live="polite">
      <div class="summary-row">
        <span>{{ estimate.pending ? '已估金额' : '预计花费' }}</span>
        <span>{{ report.budgetOptions.people }} 人 · {{ tiers[report.budgetOptions.tier] }}</span>
      </div>
      <strong class="total-amount">{{ money(report.totalBudget) }}</strong>
      <div class="track" aria-hidden="true"><div :style="{width: percent + '%'}"></div></div>
      <div class="summary-row">
        <span>预算上限 {{ money(report.budgetLimit) }}</span>
        <strong class="budget-balance">
          {{ balance < 0 ? '超出预算' : estimate.pending ? '暂估剩余' : '剩余' }} {{ money(Math.abs(balance)) }}
        </strong>
      </div>
      <p v-if="estimate.pending" class="pending">还有 {{ estimate.pending }} 项待核实，尚未计入。</p>
    </div>
    <p v-if="legacy" class="note">旧行程暂按原合计设置预算上限，可自行调整。</p>
    <ul v-if="balance < 0 && estimate.suggestions.length" class="suggestions">
      <li v-for="tip in estimate.suggestions" :key="tip">{{ tip }}</li>
    </ul>
    <details v-for="row in rows" :key="row.key" :data-cost="row.key">
      <summary>
        <span>{{ row.name }}</span>
        <small v-if="row.pending && report.budgetBreakdown[row.key] > 0" class="pending">{{ row.pending }} 项待核实</small>
        <strong v-if="row.pending && report.budgetBreakdown[row.key] === 0" class="pending">{{ row.pending }} 项待核实</strong>
        <strong v-else>{{ money(report.budgetBreakdown[row.key]) }}</strong>
        <van-icon name="arrow" aria-hidden="true" />
      </summary>
      <ul>
        <li v-if="row.key === 'tickets' && row.pending">可点景点旁的“调整”补填票价。同一天同名景点只计一次。</li>
        <li v-if="row.key === 'transportation' && row.pending">展开对应日期查看路线，有报价后会自动计入。</li>
        <li v-if="row.key === 'transportation' && !row.items.length">每天都在同一地点游览，未计景点间车费。</li>
        <li v-for="(item, index) in row.items" :key="index">
          <span>{{ item.label }}</span>
          <span v-if="item.amount == null" class="pending">{{ item.label.endsWith('待核实') ? '未计入' : '待核实' }}</span>
          <span v-else>{{ money(item.amount) }}</span>
        </li>
      </ul>
    </details>
    <p class="note">按全团估算，含备用金。食宿按档次预估，交通仅计景点间的已知费用，不含往返目的地和酒店的费用。</p>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  report: { type: Object, required: true },
  busy: Boolean,
  legacy: Boolean,
  disabled: Boolean
})
const emit = defineEmits(['edit'])
const tiers = { economy: '经济', comfort: '舒适', premium: '品质' }
const labels = { accommodation: '住宿', food: '餐饮', transportation: '交通', tickets: '门票', other: '备用金' }
const estimate = computed(() => props.report.budgetEstimate)
const balance = computed(() =>
  (Math.round(props.report.budgetLimit * 100) - Math.round(props.report.totalBudget * 100)) / 100)
const percent = computed(() => Math.min(100, props.report.totalBudget / props.report.budgetLimit * 100))
const rows = computed(() => Object.entries(labels).map(([key, name]) => {
  const items = estimate.value.items[key]
  return { key, name, items, pending: items.filter(item => item.amount == null).length }
}))
const money = amount => '¥' + (Number.isInteger(amount) ? amount : amount.toFixed(2))
</script>

<style scoped>
.budget-table { font-size: 14px; line-height: 1.5; color: #263c50; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
header, .summary-row, summary, details li { display: flex; align-items: center; gap: 4px 8px; justify-content: space-between; flex-wrap: wrap; }
header { margin: -8px 0 6px; }
h3, p, ul { margin: 0; }
.section-title { margin: 0; }
.edit-budget { min-height: 44px; font: inherit; background: none; color: #086bc1; border: 0; cursor: pointer; padding: 0 0 0 12px; }
.edit-budget:disabled { color: #687785; cursor: default; }
.budget-total { padding: 14px; background: #eef6ff; border-radius: 12px; color: #365a78; font-size: 13px; margin-bottom: 4px; }
.total-amount { display: block; color: #0a528e; font-size: 27px; margin: 2px 0 8px; }
.budget-balance { color: #026957; font-size: 14px; }
.track { height: 7px; border-radius: 6px; overflow: hidden; background: #d8e7f6; margin: 0 0 10px; }
.track div { height: 100%; border-radius: inherit; background: #1989fa; }
.over { background: #fff4ed; color: #75452c; }
.over strong { color: #ad3d16; }
.over .track div { background: #e35b21; }
.pending { color: #955407; }
.budget-total .pending { margin-top: 7px; }
.suggestions { padding: 8px 0 2px 18px; font-size: 13px; color: #75452c; }
details { border-bottom: 1px solid #eef2f5; }
summary { justify-content: flex-start; min-height: 48px; list-style: none; cursor: pointer; }
summary::-webkit-details-marker { display: none; }
summary strong { margin-left: auto; font-weight: 500; }
summary small { font-size: 12px; }
.van-icon { color: #7a8b9b; }
details[open] .van-icon { transform: rotate(90deg); }
details ul { padding: 0 12px; margin: 0 0 10px; background: #f7f9fb; border-radius: 8px; }
details li { padding: 9px 0; color: #42586b; font-size: 13px; align-items: baseline; }
details li + li { border-top: 1px solid #e4ebf0; }
details li span:first-child { flex: 1 1 100px; }
details li span + span { margin-left: auto; }
.note { color: #5b6976; font-size: 12px; margin: 10px 0 0; line-height: 1.6; }
</style>
