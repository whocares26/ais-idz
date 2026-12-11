<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { ChartConfiguration } from 'chart.js'
import { api, workspaceMode, date, errorText, label, number, params, pct, type Overview } from './data'
import ChartPanel from './ChartPanel.vue'
import Funnel from './Funnel.vue'
const route = useRoute()
const isFunnel = computed(() => route.path === '/funnel')
const groups = { device_type: ['desktop','mobile','tablet'], registration_method: ['email','phone','other'], acquisition_source: ['organic','ads','referral'] }
const filters = reactive({ date_from: '', date_to: '', device_type: '', registration_method: '', acquisition_source: '', mature_only: false })
const result = ref<Overview>()
let applied = {...filters}
const loading = ref(false)
const error = ref('')
async function load() {
  loading.value = true
  error.value = ''
  try { result.value = await api<Overview>(`/analytics/${isFunnel.value ? 'funnel' : 'overview'}?${params({...filters, mode:workspaceMode})}`); applied = {...filters} }
  catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
}
onMounted(load)
const chart = computed<ChartConfiguration>(() => ({
  type: 'bar',
  data: {
    labels: result.value?.cohorts.map(row => row.week.slice(5).split('-').reverse().join('.')),
    datasets: [
      { label: 'Регистрации', backgroundColor: '#315caa', data: result.value?.cohorts.map(row => row.registered) ?? [], borderRadius: 3 },
      { label: 'Активации', backgroundColor: '#93b3dd', data: result.value?.cohorts.map(row => row.activated) ?? [], borderRadius: 3 },
    ],
  },
  options: { scales: { x: { grid: {display: false} }, y: {beginAtZero: true} },
    plugins: {legend: {align: 'start', position: 'bottom', labels: {boxWidth: 12, color: '#46546b'}}} },
}))
</script>

<template>
  <header class="page-heading"><div><h1>{{ isFunnel ? 'Воронка активации' : 'Обзор активации' }}</h1>
    <p v-if="!isFunnel">Получение первой подборки тендеров за семь суток</p>
  </div><span v-if="result" class="stamp">{{ date(result.observation) }} МСК</span></header>
  <details class="panel filter-disclosure"><summary>Фильтры периода и клиентов</summary>
  <form class="filters bare" @submit.prevent="load">
    <label>Регистрация с<input v-model="filters.date_from" type="date"></label>
    <label>Регистрация по<input v-model="filters.date_to" type="date"></label>
    <label v-for="(options, key) in groups" :key="key">{{ label(key) }}<select v-model="filters[key]"><option value="">Все</option><option v-for="item in options" :key="item" :value="item">{{ label(item) }}</option></select></label>
    <label class="check"><input v-model="filters.mature_only" type="checkbox"> Только с полными 7 сутками</label>
    <button type="submit" :disabled="loading">Применить</button>
  </form>
  <p class="measure-context">Границы дат регистрации в фильтре заданы в UTC.</p>
  </details>
  <p v-if="loading" class="notice" role="status">Загружаем аналитику…</p>
  <p v-else-if="error" class="error" role="alert">{{ error }}</p>
  <template v-else-if="result">
    <p v-if="!result.registered" class="notice">В выбранный период с такими фильтрами нет регистраций. Расширьте период или выберите «Все».</p>
    <template v-else>
      <p v-if="applied.date_from || applied.date_to || applied.device_type || applied.registration_method || applied.acquisition_source || applied.mature_only" class="measure-context">
        {{ [applied.date_from || applied.date_to ? (applied.date_from || 'С начала') + ' — ' + (applied.date_to || 'сегодня') : '', label(applied.device_type), label(applied.registration_method), label(applied.acquisition_source), applied.mature_only ? 'Полные 7 суток' : ''].filter(Boolean).join(' · ') }}
      </p>
      <div v-if="!isFunnel" class="kpis six">
        <div><span>Зарегистрировались</span><strong>{{ number(result.registered) }}</strong><small>Уникальные клиенты</small></div>
        <div><span>Собрано событий</span><strong>{{ number(result.event_count) }}</strong><small>Доступны к дате наблюдения</small></div>
        <div><span>Получили первую подборку</span><strong>{{ number(result.activated) }}</strong><small>За 7 суток</small></div>
        <div><span>Доля активированных</span><strong>{{ pct(result.conversion) }}</strong><small>Из {{ number(result.registered) }} зарегистрированных</small></div>
        <div><span>Клиенты с прогнозом</span><strong>{{ number(result.saved_clients) }}</strong><small>Текущая модель</small></div>
        <div><span>Высокий риск</span><strong>{{ result.scored ? number(result.high) : '—' }}</strong><small>Из {{ number(result.scored) }} с действующим прогнозом</small></div>
      </div>
      <p v-if="result.immature" class="notice inline-notice">У {{ number(result.immature) }} клиентов ещё не прошли 7 суток.</p>
      <div v-if="!isFunnel" class="overview-grid">
        <section class="panel"><header><h2>Регистрации и активации</h2><p>По неделе регистрации, UTC</p></header><ChartPanel :config="chart" title="Регистрации и активации по неделям" />
          <details class="chart-data"><summary>Данные графика</summary><div class="table-scroll" role="region" tabindex="0" aria-label="Данные когорт"><table><thead><tr><th>Неделя</th><th class="num">Регистрации</th><th class="num">Активации</th></tr></thead><tbody><tr v-for="row in result.cohorts" :key="row.week"><td>{{ row.week }}</td><td class="num">{{ row.registered }}</td><td class="num">{{ row.activated }}</td></tr></tbody></table></div></details>
        </section>
        <section class="panel"><header class="split"><div><h2>Воронка</h2><p>Доля от регистрации · 7 суток</p></div><RouterLink to="/funnel">Подробнее</RouterLink></header><Funnel :rows="result.funnel" /></section>
      </div>
      <section v-else class="panel"><header><h2>Прохождение сценария</h2></header><Funnel :rows="result.funnel" full /></section>
    </template>
  </template>
</template>
