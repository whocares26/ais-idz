<script setup lang="ts">
import { Activity } from 'lucide-vue-next'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorText, session, type Account } from './data'
const router = useRouter()
const route = useRoute()
const login = ref('')
const password = ref('')
const message = ref(route.query.expired ? 'Сессия завершилась. Войдите снова.' : route.query.unavailable ? 'Сервер недоступен. Проверьте запуск сервисов.' : '')
const busy = ref(false)
async function submit() {
  busy.value = true
  message.value = ''
  try {
    session.value = await api<Account>('/auth/login', { login: login.value, password: password.value })
    const next = route.query.next
    await router.replace(typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') ? next : '/')
  } catch (error) { message.value = errorText(error) }
  finally { busy.value = false }
}
</script>
<template>
  <main class="login">
    <section class="login-panel">
      <div class="brand"><span class="mark"><Activity :size="21" /></span> Activation AI</div>
      <h1>Вход в систему</h1>
      <p class="muted">Аналитика активации в сервисе подбора тендеров</p>
    <form @submit.prevent="submit">
        <label>Логин<input v-model="login" autocomplete="username" required maxlength="80" pattern="[a-zA-Z0-9._\-]+"></label>
        <label>Пароль<input v-model="password" type="password" autocomplete="current-password" required maxlength="128"></label>
        <p v-if="message" role="alert" class="error">{{ message }}</p>
        <button class="primary" :disabled="busy">{{ busy ? 'Входим…' : 'Войти' }}</button>
      </form>
    </section>
  </main>
</template>
