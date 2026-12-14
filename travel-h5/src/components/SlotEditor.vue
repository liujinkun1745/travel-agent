<template>
  <form class="slot-editor" @submit.prevent="apply">
    <van-field v-model="spot" label="地点" maxlength="100" placeholder="输入新的景点或地点" />
    <van-field v-model="duration" label="游览时长" maxlength="50" placeholder="例如 1 小时" />
    <van-field v-model="ticket" label="每人门票" class="ticket-field" maxlength="500" placeholder="如 60 元、免费，留空待核实" />
    <van-field v-model="description" label="行程备注" type="textarea" rows="2" maxlength="600"
               placeholder="选填，如北门集合" />
    <p v-if="changed">已清除原票价。应用后会重新估算门票和相关交通费。</p>
    <div class="editor-actions">
      <van-button class="cancel-slot" size="small" native-type="button" @click="$emit('cancel')">取消</van-button>
      <van-button class="apply-slot" size="small" type="primary" native-type="submit"
                  :disabled="!spot.trim() || !duration.trim()">应用调整</van-button>
    </div>
  </form>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({ slotData: { type: Object, required: true } })
const emit = defineEmits(['apply', 'cancel'])
const spot = ref(props.slotData.spot)
const duration = ref(props.slotData.duration)
const ticket = ref(props.slotData.ticket)
const description = ref(props.slotData.description)
const changed = computed(() => spot.value.trim() !== props.slotData.spot)
watch(() => spot.value.trim(), () => { ticket.value = changed.value ? '' : props.slotData.ticket })
watch(changed, value => {
  if (value && description.value === props.slotData.description) description.value = ''
  if (!value && !description.value) description.value = props.slotData.description
})

function apply() {
  if (!spot.value.trim() || !duration.value.trim()) return
  const value = ticket.value.trim()
  const slot = { ...props.slotData, spot: spot.value.trim(), duration: duration.value.trim(),
    ticket: /^\d+(?:\.\d{1,2})?$/.test(value) ? value + '元' : value || '待核实',
    description: description.value.trim() || '自由安排' }
  if (changed.value) {
    slot.transportation = '请按新地点查路线'
  }
  emit('apply', slot)
}
</script>

<style scoped>
.slot-editor {
  border: 1px solid #cce6fc;
  border-radius: 8px;
  overflow: hidden;
  --van-field-label-width: 4.5em;
}
.slot-editor p { margin: 6px 12px; color: #8a520a; font-size: 13px; }
.editor-actions { display: flex; justify-content: flex-end; gap: 10px; padding: 10px; }
</style>
