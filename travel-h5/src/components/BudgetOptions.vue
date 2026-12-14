<template>
  <div class="budget-options">
    <div v-for="row in counters" :key="row.key" class="counter">
      <span>{{ row.label }}</span>
      <div class="steps">
        <button type="button" :aria-label="'减少' + row.name" :disabled="disabled || modelValue[row.key] <= 1"
                @click="step(row.key, -1)">−</button>
        <strong aria-live="polite">{{ modelValue[row.key] }} {{ row.unit }}</strong>
        <button type="button" :aria-label="'增加' + row.name" :disabled="disabled || modelValue[row.key] >= row.max"
                @click="step(row.key, 1)">+</button>
      </div>
    </div>
    <div class="tiers" role="group" aria-label="消费档次">
      <button v-for="(option, key) in tiers" :key="key" type="button" :data-tier="key"
              :aria-pressed="modelValue.tier === key" :disabled="disabled"
              @click="emit('update:modelValue', { ...modelValue, tier: key })">
        {{ option.label }}
      </button>
    </div>
    <p>{{ Number(days) === 1 ? '一日游不计住宿，档次影响餐饮和备用金。' : tiers[modelValue.tier].hint }}</p>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  modelValue: { type: Object, default: () => ({ people: 1, rooms: 1, tier: 'comfort' }) },
  days: [Number, String],
  disabled: Boolean
})
const emit = defineEmits(['update:modelValue'])
const tiers = {
  economy: { label: '经济', hint: '控制日常开销，优先选择实惠的食宿。' },
  comfort: { label: '舒适', hint: '按适中的餐饮和住宿标准估算。' },
  premium: { label: '品质', hint: '为餐饮和住宿预留更充足的费用。' }
}
const counters = computed(() => {
  const rows = [{ key: 'people', label: '出行人数', name: '人数', unit: '人', max: 20 }]
  if (Number(props.days) !== 1) {
    rows.push({ key: 'rooms', label: '每晚房间数', name: '房间', unit: '间', max: props.modelValue.people })
  }
  return rows
})

function step(key, delta) {
  const options = { ...props.modelValue }
  options[key] += delta
  if (key === 'people') {
    const shared = options.rooms === Math.ceil(props.modelValue.people / 2)
    options.rooms = shared ? Math.ceil(options.people / 2) : Math.min(options.rooms, options.people)
  }
  emit('update:modelValue', options)
}
</script>

<style scoped>
.budget-options { margin: 0 16px; padding: 6px 0 4px; color: #323233; font-size: 14px; }
.counter, .steps { display: flex; align-items: center; justify-content: space-between; }
.counter { flex-wrap: wrap; gap: 4px; }
.steps { gap: 2px; }
.steps strong { min-width: 44px; text-align: center; font-variant-numeric: tabular-nums; font-weight: 500; }
button {
  border: 0; background: none; color: #096ac0; cursor: pointer;
  padding: 0; min-height: 44px; font: inherit; touch-action: manipulation;
}
button:disabled { color: #abb7c2; cursor: default; }
.steps button { width: 44px; font-size: 20px; background: #eef6ff; background-clip: content-box; padding: 6px; border-radius: 14px; }
.steps button:disabled { background-color: #f4f6f8; }
.tiers { display: flex; gap: 4px; padding: 3px; margin: 8px 0 6px; background: #f2f5f8; border-radius: 12px; }
.tiers button { flex: 1; border-radius: 9px; color: #42586b; }
.tiers button[aria-pressed=true] { color: #fff; background: #096ece; font-weight: 600; }
.tiers button:disabled { opacity: .6; }
p { margin: 0; color: #536a7b; font-size: 12px; line-height: 1.55; }
</style>
