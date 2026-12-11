<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, workspaceMode, clientName, date, number, errorText, label, params, scorePct, type Page, type Prediction } from './data'
import Paging from './Paging.vue'
const summary = ref<{observation:string; eligible:number; calculated:number; risks:Record<string,number>}>()
const outcome = ref<{created:number;reused:number;excluded:Record<string,number>}>()
const filters = reactive({risk_level:''})
const result = ref<Page<Prediction>>()
const error = ref('')
const calcError = ref('')
const busy = ref(false)
const calculating = ref(false)
let applied = {...filters}
async function load(page = 1) {
  busy.value = true
  error.value = ''
  try {
    [result.value, summary.value] = await Promise.all([
      api<Page<Prediction>>('/predictions?' + params({...applied,page,mode:workspaceMode})),
      api<NonNullable<typeof summary.value>>('/predictions/summary?' + params({mode:workspaceMode})),
    ])
  }
  catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function apply() { applied = {...filters}; outcome.value = undefined; void load() }
async function calculate() {
  calculating.value = true
  outcome.value = undefined
  calcError.value = ''
  applied = {...filters}
  try {
    const run = await api<{created:number;reused:number;items:Prediction[];excluded:Record<string,number>}>('/predictions',{mode:workspaceMode})
    outcome.value = run
    await load()
  } catch (err) { calcError.value = errorText(err) }
  finally { calculating.value = false }
}
onMounted(apply)
</script>
<template>
  <header class="page-heading"><div><h1>ИИ-прогнозы</h1><p>Первые 24 часа → получение подборки до конца 7-х суток</p></div>
    <span v-if="summary" class="stamp">{{ date(summary.observation) }} МСК</span>
  </header>
  <form class="filters" @submit.prevent="apply">
    <label>Риск<select v-model="filters.risk_level"><option value="">Все уровни</option><option v-for="risk in ['high','medium','low']" :key="risk" :value="risk">{{ label(risk) }}</option></select></label>
    <button :disabled="busy || calculating">Показать</button><button type="button" class="primary" title="До 500 клиентов за один расчёт" :disabled="busy || calculating" @click="calculate">{{ calculating ? 'Рассчитываем…' : 'Рассчитать прогнозы' }}</button>
  </form>
  <template v-if="summary && !busy && !error">
    <div class="kpis three">
      <div><span>Прогноз доступен</span><strong>{{ number(summary.eligible) }}</strong></div>
      <div><span>Сохранены прогнозы</span><strong>{{ number(summary.calculated) }}</strong><small>Из {{ number(summary.eligible) }} подходящих клиентов</small></div>
      <div><span>Риск среди сохранённых</span><div class="toolbar"><span v-for="key in ['high','medium','low']" :key="key" class="status" :class="key">{{ label(key) }} · {{ number(summary.risks[key] ?? 0) }}</span></div></div>
    </div>
  </template>
  <p class="measure-context">Учебные пороги: высокий &lt;35% · средний 35–&lt;70% · низкий ≥70%. Синтетические данные.</p>
  <section v-if="outcome" class="panel result-summary spaced" role="status"><h2>Результат расчёта</h2>
    <ul v-if="outcome.created || outcome.reused" class="result-list">
      <li v-if="outcome.created">Впервые рассчитаны прогнозы для {{ number(outcome.created) }} клиентов.</li>
      <li v-if="outcome.reused">Сохранённые прогнозы показаны для {{ number(outcome.reused) }} клиентов.</li>
    </ul>
    <p v-else>Нет клиентов с завершившимися первыми сутками и действующим сроком активации.</p>
    <details v-if="Object.keys(outcome.excluded).length" class="tech"><summary>Почему часть клиентов пропущена</summary><ul><li v-for="(count,reason) in outcome.excluded" :key="reason">{{ label(String(reason)) }} · {{ number(count) }}</li></ul></details>
  </section>
  <p v-if="calcError" class="error" role="alert">{{ calcError }}</p>
  <p v-if="busy" class="notice" role="status">Загружаем прогнозы…</p>
  <p v-else-if="error" class="error" role="alert">{{ error }}</p>
  <p v-else-if="!result?.total" class="notice">Нет сохранённых прогнозов по фильтру.</p>
  <section v-else class="panel flush"><div class="table-scroll" role="region" tabindex="0" aria-label="Таблица прогнозов"><table>
    <thead><tr><th scope="col">Клиент</th><th scope="col" class="num">Вероятность активации</th><th scope="col">Риск недостижения активации</th><th scope="col">Момент прогнозирования</th></tr></thead>
    <tbody><tr v-for="row in result.items" :key="row.id">
      <td><RouterLink :to="{path:'/users/'+row.service_user_id}">{{ clientName(row.external_id ?? String(row.service_user_id)) }}</RouterLink></td><td class="num">{{ scorePct(row.activation_score) }}</td>
      <td><span class="status" :class="row.risk_level">{{ label(row.risk_level) }}</span></td><td>{{ date(row.as_of) }}</td>
    </tr></tbody>
  </table></div><Paging :page="result.page" :total="result.total" :size="result.page_size" @change="load" /></section>
</template>
