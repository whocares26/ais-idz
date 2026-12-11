<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, clientName, workspaceMode, date, errorText, label, scorePct, type Prediction, type UserDetails } from './data'
const route = useRoute()
const actions: Record<string,string> = {
  registration:'Зарегистрировался', first_login:'Впервые вошёл в сервис', profile_saved:'Сохранил профиль компании',
  interests_selected:'Выбрал направления деятельности', collection_requested:'Запросил подборку', collection_received:'Получил персональную подборку тендеров',
  page_view:'Просмотрел страницу', login:'Вошёл повторно', step_error:'Столкнулся с ошибкой', session_started:'Начал сеанс',
}
const mainFeatures = ['login_count_24h','page_view_count_24h','completed_steps_24h','step_error_count_24h','minutes_to_first_login','session_count_24h']
const fmt = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1})
const formatFeature = (value: string | number | null | undefined) => typeof value === 'number' ? fmt.format(value) : value == null ? '—' : label(value)
const user = ref<UserDetails>()
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const actionError = ref('')
const feedback = ref('')
const selected = computed(() => user.value?.predictions[0])
const features = computed(() => selected.value?.feature_snapshot ?? user.value?.features)
const architecture = computed(() => {
  const version = selected.value?.model_run_id ?? user.value?.current_model_version
  return version ? user.value?.architectures[version] : undefined
})
const timeline = computed(() => {
  const cutoff = Date.parse(user.value?.cutoff ?? '')
  const events = user.value?.events ?? []
  return [
    {heading:'Первые 24 часа', entries:events.filter(event => Date.parse(event.occurred_at) <= cutoff)},
    {heading:'После момента прогнозирования', entries:events.filter(event => Date.parse(event.occurred_at) > cutoff)},
  ]
})
async function load() {
  error.value = ''
  try { user.value = await api<UserDetails>(`/service-users/${route.params.id}?mode=${workspaceMode}`) }
  catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
}
async function calculate() {
  if (!user.value) return
  busy.value = true
  actionError.value = ''
  feedback.value = ''
  try {
    const result = await api<{items:Prediction[];excluded:Record<string,number>}>('/predictions',{ids:[user.value.id],mode:workspaceMode})
    if (result.items.length) { feedback.value = 'Оценка сохранена.'; await load() }
    else feedback.value = Object.keys(result.excluded).map(label).join(', ') || 'Нет подходящего среза.'
  } catch (err) { actionError.value = errorText(err) }
  finally { busy.value = false }
}
onMounted(load)
</script>
<template>
  <RouterLink to="/users" class="back">← К списку пользователей</RouterLink>
  <p v-if="loading" class="notice" role="status">Загружаем карточку…</p>
  <div v-else-if="error" class="error" role="alert">{{ error }} <button @click="load">Повторить</button></div>
  <template v-else-if="user">
    <header class="page-heading"><div><h1>{{ clientName(user.external_id) }}</h1></div><span class="status" :class="user.status">{{ label(user.status) }}</span></header>
    <dl class="facts"><div><dt>Регистрация</dt><dd>{{ date(user.registered_at) }}</dd></div><div><dt>Устройство</dt><dd>{{ label(user.device_type) }}</dd></div><div><dt>Способ регистрации</dt><dd>{{ label(user.registration_method) }}</dd></div><div><dt>Как пришёл в сервис</dt><dd>{{ label(user.acquisition_source) }}</dd></div></dl>
    <div class="detail-grid">
      <section class="panel">
        <header><h2>История действий</h2></header>
        <template v-for="(segment,index) in timeline" :key="segment.heading">
          <p v-if="index" class="path-note">Момент прогнозирования · {{ date(user.cutoff) }}</p>
          <h3 class="timeline-label">{{ segment.heading }}</h3>
          <ol v-if="segment.entries.length" class="timeline">
            <li v-for="event in segment.entries" :key="event.id" :class="{later:index > 0}">
              <span><strong>{{ actions[event.event_type] ?? label(event.event_type) }}</strong>
              <small v-if="index === 0 && Date.parse(event.received_at) > Date.parse(user.cutoff)">Событие поступило позже и в прогноз не вошло</small></span>
              <time :datetime="event.occurred_at">{{ date(event.occurred_at) }}</time>
            </li>
          </ol>
          <p v-else class="muted">Событий нет.</p>
        </template>
      </section>
      <div class="detail-stack">
        <section class="panel">
          <header><h2>Вероятность активации</h2></header>
          <template v-if="selected">
            <div class="score">{{ scorePct(selected.activation_score) }}</div>
            <p>Риск недостижения активации · <strong>{{ label(selected.risk_level) }}</strong></p>
            <p class="measure-context">Получение подборки до 7-х суток · синтетические данные</p>
            <p v-if="user.status !== 'eligible'" class="path-note"><strong>Фактический итог:</strong> {{ label(user.status) }}</p>
          </template>
          <p v-else class="score-note">{{ user.prediction_state === 'eligible' ? 'Прогноз ещё не рассчитан.' : 'Расчёт недоступен. ' + label(user.prediction_state) + '.' }}</p>
          <button v-if="user.prediction_state === 'eligible'" class="primary" :disabled="busy" @click="calculate">{{ busy ? 'Рассчитываем…' : 'Рассчитать прогноз' }}</button>
          <p v-if="feedback" role="status">{{ feedback }}</p><p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
          <details class="tech"><summary>Даты, идентификатор и версия</summary>
            <dl class="features">
              <div><dt>Клиент</dt><dd class="wrap">{{ user.external_id }} · № {{ user.id }}</dd></div>
              <div><dt>Регистрация</dt><dd>{{ date(user.registered_at) }} МСК</dd></div>
              <div><dt>Момент прогнозирования</dt><dd>{{ date(selected?.as_of ?? user.cutoff) }} МСК</dd></div>
              <div><dt>Крайний срок активации</dt><dd>{{ date(user.horizon) }} МСК</dd></div>
              <div v-if="selected"><dt>Версия модели</dt><dd class="wrap">{{ selected.model_run_id }}</dd></div>
            </dl>
          </details>
          <details v-if="user.predictions.length > 1" class="tech"><summary>История сохранённых прогнозов</summary><ul><li v-for="item in user.predictions" :key="item.id">{{ date(item.as_of) }} · {{ scorePct(item.activation_score) }} · {{ item.model_run_id }}</li></ul></details>
        </section>
        <section class="panel">
          <header><h2>Что получила нейросеть</h2></header>
          <template v-if="features">
            <dl class="features"><div v-for="key in mainFeatures" :key="key"><dt>{{ label(key) }}</dt><dd>{{ formatFeature(features[key]) }}</dd></div></dl>
            <details class="tech"><summary>Все входные признаки</summary><dl class="features"><div v-for="(value,key) in features" :key="key"><dt>{{ label(String(key)) }}</dt><dd>{{ formatFeature(value) }}</dd></div></dl></details>
          </template>
          <p v-else class="muted">Признаки недоступны на момент наблюдения.</p>
        </section>
        <details class="panel tech compact-disclosure"><summary>Модель и качество</summary>
          <p v-if="architecture">MLP · {{ architecture.join(' → ') }}</p>
          <RouterLink to="/model">Качество модели</RouterLink>
        </details>
      </div>
    </div>
  </template>
</template>
