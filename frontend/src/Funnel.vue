<script setup lang="ts">
import { computed } from 'vue'
import { label, number, pct, type FunnelStep } from './data'
const props = defineProps<{rows: FunnelStep[]; full?: boolean}>()
const steepest = computed(() => {
  const transitions = props.rows.slice(1).filter(row => row.from_previous != null)
  return transitions.reduce<FunnelStep | undefined>((lowest, row) =>
    !lowest || (row.from_previous ?? 1) < (lowest.from_previous ?? 1) ? row : lowest, undefined)
})
</script>
<template>
  <div class="funnel">
    <div v-for="row in rows" :key="row.code" class="funnel-row">
      <span>{{ label(row.code) }}</span><strong>{{ number(row.count) }}</strong><span class="funnel-rate">{{ pct(row.from_registration) }}</span>
      <div class="track" :class="{drop: full && row.lost > 0 && row.code === steepest?.code}" aria-hidden="true"><div :style="{width: ((row.from_registration ?? 0) * 100) + '%'}" /></div>
    </div>
  </div>
  <p v-if="full && steepest?.lost" class="measure-context funnel-note"><strong>Наибольший спад:</strong> {{ label(steepest.code) }} · {{ pct(steepest.from_previous) }} перешли · {{ number(steepest.lost) }} пока не дошли</p>
  <div v-if="full" class="table-scroll" tabindex="0" role="region" aria-label="Таблица шагов воронки"><table>
    <thead><tr><th scope="col">Шаг</th><th scope="col" class="num">Клиенты</th><th scope="col" class="num">От регистрации</th><th scope="col" class="num">Перешли с предыдущего</th><th scope="col" class="num">Не дошли до следующего</th></tr></thead>
    <tbody><tr v-for="row in rows" :key="row.code"><th scope="row">{{ label(row.code) }}<small v-if="row.lost > 0 && row.code === steepest?.code" class="loss"> · наибольшее снижение</small></th><td class="num">{{ number(row.count) }}</td><td class="num">{{ pct(row.from_registration) }}</td><td class="num">{{ pct(row.from_previous) }}</td>
    <td class="num">{{ row.not_reached_next == null ? '—' : number(row.not_reached_next) }}</td></tr></tbody>
  </table></div>
</template>
