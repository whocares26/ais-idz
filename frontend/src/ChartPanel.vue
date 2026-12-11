<script setup lang="ts">
import { Chart, registerables, type ChartConfiguration } from 'chart.js'
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
Chart.register(...registerables)
const props = defineProps<{config: ChartConfiguration; title: string}>()
const canvas = ref<HTMLCanvasElement>()
let chart: Chart | undefined
function render() {
  chart?.destroy()
  if (canvas.value) chart = new Chart(canvas.value, {
    ...props.config,
    options: { responsive: true, maintainAspectRatio: false, animation: false, ...props.config.options },
  })
}
onMounted(render)
watch(() => props.config, render)
onBeforeUnmount(() => chart?.destroy())
</script>
<template><div class="chart"><canvas ref="canvas" role="img" :aria-label="title"></canvas></div></template>
