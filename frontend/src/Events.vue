<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { defaultSimulatorUrl, workspaceMode, clientName, api, date, errorText, label, number, params, steps, type EventRow, type Intake, type Page } from './data'
import Paging from './Paging.vue'
const command = 'docker compose run --rm tools python -m simulator.main demo'
const copyStatus = ref('')
async function copyCommand() {
  try {
    await navigator.clipboard.writeText(command)
    copyStatus.value = 'Команда скопирована.'
  } catch {
    copyStatus.value = 'Выделите команду и скопируйте её вручную.'
  }
}
const route = useRoute()
const router = useRouter()
const readQuery = () => typeof route.query.q === 'string' ? route.query.q.slice(0,100) : ''
const simulator = ref(defaultSimulatorUrl)
const filters = reactive({q:readQuery(),event_type:''})
let applied = {...filters}
const result = ref<Page<EventRow>>()
const intake = ref<Intake>()
const error = ref('')
const busy = ref(false)
let requestId = 0
let interval: number | undefined
let refreshing = false
async function load(page = 1, background = false) {
  const id = ++requestId
  refreshing = true
  if (!background) {
    busy.value = true
    error.value = ''
  }
  try {
    const [events, receipts] = await Promise.all([
      api<Page<EventRow>>('/events?' + params({...applied,page,mode:workspaceMode,clock:"actual"})),
      api<Intake>('/events/receipts/summary'),
    ])
    if (id !== requestId) return
    result.value = events
    intake.value = receipts
    error.value = ''
  } catch (err) {
    if (id === requestId && !background) error.value = errorText(err)
  } finally {
    if (id === requestId) {
      refreshing = false
      busy.value = false
    }
  }
}
function refreshLatest() {
  if (document.visibilityState === 'visible' && !refreshing && (result.value?.page ?? 1) === 1) {
    void load(1, true)
  }
}
function apply() {
  filters.q = filters.q.trim()
  applied = {...filters}
  void load()
}
function resetFilters() {
  filters.event_type = ''
  if (route.query.q !== undefined) void router.replace({query:{}})
  else {
    filters.q = ''
    apply()
  }
}
watch(() => route.query.q, () => {
  filters.q = readQuery()
  filters.event_type = ''
  apply()
})
onMounted(() => {
  apply()
  interval = window.setInterval(refreshLatest, 4000)
  document.addEventListener('visibilitychange', refreshLatest)
  void api<{simulator_url:string}>('/demo/config').then(config => simulator.value = config.simulator_url).catch(() => {})
})
onUnmounted(() => {
  window.clearInterval(interval)
  document.removeEventListener('visibilitychange', refreshLatest)
  requestId++
})
</script>
<template>
  <header class="page-heading"><h1>Журнал событий</h1><div class="toolbar">
    <a class="action-link" :href="simulator">Тендерный сервис</a><button :disabled="busy" @click="load()">Обновить</button>
  </div></header>
  <div v-if="intake" class="kpis three"><div><span>Принято</span><strong>{{ number(intake.totals.accepted) }}</strong></div><div><span>Повторы</span><strong>{{ number(intake.totals.duplicate) }}</strong></div><div><span>Отклонено</span><strong>{{ number(intake.totals.rejected) }}</strong></div></div>
  <details class="panel receipt"><summary>Пакеты и CLI</summary>
    <pre>{{ command }}</pre><button @click="copyCommand">Копировать команду</button><span role="status">{{ copyStatus }}</span>
    <ul v-if="intake?.recent.length"><li v-for="row in intake.recent" :key="row.id">{{ date(row.created_at) }} МСК · {{ row.source }} · принято {{ row.accepted }}, повторов {{ row.duplicate }}, отклонено {{ row.rejected }}<span v-for="(count, reason) in row.reasons" :key="reason"> · {{ label(String(reason)) }} ({{ count }})</span></li></ul>
    <p v-else class="muted">Пакетов пока нет.</p>
  </details>
  <form class="filters" @submit.prevent="apply">
    <label>Поиск клиента<input v-model="filters.q" type="search" maxlength="100"></label>
    <label>Тип события<select v-model="filters.event_type"><option value="">Все</option><option v-for="code in [...steps,'interests_selected','collection_requested','login','page_view','step_error','session_started']" :key="code" :value="code">{{ label(code) }}</option></select></label>
    <button :disabled="busy">Применить</button>
    <button v-if="filters.q || filters.event_type || applied.q || applied.event_type" type="button" :disabled="busy" @click="resetFilters">Сбросить фильтры</button>
  </form>
  <p v-if="!busy && !error && result?.page === 1" class="measure-context">Реальное время · МСК. Первая страница обновляется автоматически.</p>
  <p v-if="busy" class="notice" role="status">Загружаем события…</p>
  <p v-else-if="error" class="error" role="alert">{{ error }}</p>
  <p v-else-if="!result?.total" class="notice">Событий по этим фильтрам нет. Сбросьте фильтры, чтобы увидеть последние события.</p>
  <section v-else class="panel flush"><p class="measure-context" v-if="applied.q" style="padding: 10px 12px; margin:0">Найдено событий: {{ number(result.total) }}</p><div class="table-scroll" role="region" tabindex="0" aria-label="Журнал приёма событий"><table>
    <thead><tr><th scope="col">Тип события</th><th scope="col">Клиент</th><th scope="col" aria-sort="descending">Время действия <span aria-hidden="true">↓</span><small class="muted" style="display:block">Сначала новые</small></th><th scope="col">Принято системой</th><th scope="col">Подробнее</th></tr></thead>
    <tbody><tr v-for="row in result.items" :key="row.id"><td>{{ label(row.event_type) }}</td><td><RouterLink :to="'/users/'+row.service_user_id" :title="row.external_id">{{ clientName(row.external_id) }}</RouterLink><small v-if="row.external_id.startsWith('browser-')" class="muted" style="display:block">Тендерный сервис</small></td><td>{{ date(row.occurred_at) }}</td><td>{{ date(row.received_at) }}</td><td><details><summary>Данные события</summary><div>Клиент {{ row.external_id }} · Источник {{ row.source }} · Код {{ row.event_type }} · ID {{ row.external_event_id }}</div><small>Время московское (UTC+3)</small><pre>{{ JSON.stringify(row.properties, null, 2) }}</pre></details></td></tr></tbody>
  </table></div><Paging :page="result.page" :total="result.total" :size="result.page_size" @change="load" /></section>
</template>
