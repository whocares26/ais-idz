<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { steps, workspaceMode, clientName, api, date, errorText, label, params, scorePct, type Page, type ServiceUser } from './data'
import Paging from './Paging.vue'
const filters = reactive({date_from:'', date_to:'', device_type:'', registration_method:'', q:'', state:'', risk:'', ascending:false})
let applied = {...filters}
const result = ref<Page<ServiceUser>>()
const error = ref('')
const busy = ref(false)
async function load(page = 1) {
  busy.value = true
  error.value = ''
  try { result.value = await api<Page<ServiceUser>>('/service-users?' + params({...applied,page,mode:workspaceMode})) }
  catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
function apply() { applied = {...filters}; void load() }
onMounted(apply)
</script>
<template>
  <header class="page-heading"><div><h1>Пользователи сервиса</h1></div></header>
  <form class="filters" @submit.prevent="apply">
    <label>Поиск клиента<input v-model="filters.q" maxlength="100" type="search" placeholder="Номер клиента"></label>
    <label>Статус<select v-model="filters.state"><option value="">Все</option><option v-for="item in ['eligible','activated','closed','waiting']" :key="item" :value="item">{{ label(item) }}</option></select></label>
    <label>Риск<select v-model="filters.risk"><option value="">Любой</option><option v-for="item in ['high','medium','low']" :key="item" :value="item">{{ label(item) }}</option></select></label>
    <label>Регистрация<select v-model="filters.ascending"><option :value="false">Сначала новые</option><option :value="true">Сначала ранние</option></select></label>
    <details class="filter-disclosure">
      <summary>Период, устройство и способ регистрации</summary>
      <div class="filters bare">
        <label>Регистрация с<input v-model="filters.date_from" type="date"></label>
        <label>Регистрация по<input v-model="filters.date_to" type="date"></label>
        <label>Устройство<select v-model="filters.device_type"><option value="">Все</option><option v-for="key in ['desktop','mobile','tablet']" :key="key" :value="key">{{ label(key) }}</option></select></label>
        <label>Способ регистрации<select v-model="filters.registration_method"><option value="">Все</option><option v-for="key in ['email','phone','other']" :key="key" :value="key">{{ label(key) }}</option></select></label>
      </div>
    </details>
    <button :disabled="busy">Найти клиентов</button>
  </form>
  <p v-if="busy" role="status" class="notice">Загружаем клиентов…</p>
  <p v-else-if="error" role="alert" class="error">{{ error }}</p>
  <p v-else-if="!result?.total" class="notice">Клиенты не найдены. Измените фильтры.</p>
  <p v-if="result?.total && !busy" class="measure-context">Время · МСК</p>
  <section v-if="result?.total && !busy && !error" class="panel flush"><div class="table-scroll" role="region" tabindex="0" aria-label="Таблица пользователей"><table>
    <thead><tr><th scope="col">Клиент</th><th scope="col">Дата регистрации</th><th scope="col">Способ регистрации</th><th scope="col">Устройство</th><th scope="col">Последний этап</th><th scope="col">Фактический статус</th><th scope="col" class="num">Вероятность активации</th><th scope="col">Риск недостижения</th></tr></thead>
    <tbody><tr v-for="user in result.items" :key="user.id">
      <td><RouterLink :to="{path:'/users/'+user.id,}">{{ clientName(user.external_id) }}</RouterLink></td><td>{{ date(user.registered_at) }}</td>
      <td>{{ label(user.registration_method) }}</td><td>{{ label(user.device_type) }}</td><td>{{ user.steps ? label(steps[user.steps-1]) : "—" }}</td><td class="wrap-cell"><span class="status" :class="user.status">{{ label(user.status) }}</span></td>
      <td class="num">{{ scorePct(user.prediction?.activation_score) }}</td><td>{{ user.prediction ? label(user.prediction.risk_level) : "—" }}</td>
    </tr></tbody>
  </table></div><Paging :page="result.page" :total="result.total" :size="result.page_size" @change="load" /></section>
</template>
