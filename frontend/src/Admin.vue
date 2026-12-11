<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, date, errorText, label, number, session, type Account, type Intake, type Source } from './data'
const accounts = ref<Account[]>([])
const sources = ref<Source[]>([])
const intake = ref<Intake>()
const form = reactive({login:'',password:'',role:'ANALYST'})
const error = ref('')
const action = ref('')
const busy = ref(false)
const loading = ref(true)
const confirmId = ref<number>()
async function load() {
  loading.value = true
  error.value = ''
  try {
    [accounts.value,sources.value,intake.value] = await Promise.all([api<Account[]>('/admin/accounts'),api<Source[]>('/admin/sources'),api<Intake>('/events/receipts/summary')])
  } catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
}
async function create() {
  busy.value = true
  action.value = ''
  error.value = ''
  try {
    await api('/admin/accounts',form)
    action.value = `Учётная запись ${form.login} создана.`
    Object.assign(form,{login:'',password:'',role:'ANALYST'})
    await load()
  } catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
async function deactivate(id:number) {
  busy.value = true
  error.value = ''
  action.value = ''
  try {
    await api(`/admin/accounts/${id}/deactivate`,{})
    action.value = 'Учётная запись отключена. Её сессии завершены.'
    confirmId.value = undefined
    await load()
  } catch (err) { error.value = errorText(err) }
  finally { busy.value = false }
}
onMounted(load)
</script>
<template>
  <header class="page-heading"><div><h1>Администрирование</h1></div></header>
  <p v-if="loading" class="notice" role="status">Загружаем настройки…</p>
  <p v-if="error" class="error" role="alert">{{ error }}</p><p v-if="action" class="notice" role="status">{{ action }}</p>
  <section class="panel spaced"><header><h2>Добавить оператора</h2></header>
    <form class="filters bare" @submit.prevent="create">
      <label>Логин<input v-model="form.login" autocomplete="off" required maxlength="80" pattern="[a-zA-Z0-9._\-]+"></label>
      <label>Пароль от 12 символов<input type="password" v-model="form.password" autocomplete="new-password" required minlength="12" maxlength="128"></label>
      <label>Роль<select v-model="form.role"><option value="ANALYST">Аналитик</option><option value="ADMIN">Администратор</option></select></label>
      <button class="primary" :disabled="busy || loading">Создать</button>
    </form>
  </section>
  <section class="panel spaced"><header><h2>Учётные записи</h2></header>
    <p v-if="!loading && !accounts.length" class="muted">Учётных записей нет.</p>
    <div v-else class="table-scroll" role="region" tabindex="0" aria-label="Учётные записи"><table>
      <thead><tr><th scope="col">Логин</th><th scope="col">Роль</th><th scope="col">Создана · МСК</th><th scope="col">Статус</th><th scope="col">Действие</th></tr></thead>
      <tbody><tr v-for="account in accounts" :key="account.id"><th scope="row">{{ account.login }}</th><td>{{ label(account.role) }}</td><td>{{ date(account.created_at) }}</td><td>{{ account.is_active ? 'Активна' : 'Отключена' }}</td>
        <td v-if="account.is_active && account.id !== session?.id">
          <div v-if="confirmId === account.id" class="button-row"><button :disabled="busy" @click="deactivate(account.id)">Подтвердить</button><button :disabled="busy" @click="confirmId=undefined">Отмена</button></div>
          <button v-else :disabled="busy" @click="confirmId=account.id">Отключить</button>
        </td><td v-else>—</td>
      </tr></tbody>
    </table></div>
  </section>
  <section class="panel"><header><h2>Источники событий</h2><p v-if="intake">Принято {{ number(intake.totals.accepted) }} · повторов {{ number(intake.totals.duplicate) }} · отклонено {{ number(intake.totals.rejected) }}</p></header>
    <div v-if="sources.length" class="table-scroll" role="region" tabindex="0" aria-label="Таблица источников"><table><thead><tr><th scope="col">ID</th><th scope="col">Название</th><th scope="col">Режим</th><th scope="col">Доступ</th></tr></thead>
      <tbody><tr v-for="source in sources" :key="source.id"><td>{{ source.id }}</td><td>{{ source.name }}</td><td>{{ source.historical ? 'Исторический импорт' : 'Оперативный' }}</td><td>{{ source.is_active ? 'Разрешён' : 'Закрыт' }}</td></tr></tbody></table></div>
    <p v-else-if="!loading" class="muted">Источники не настроены.</p>
  </section>
</template>
