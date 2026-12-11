<script setup lang="ts">
import { Activity, ChartNoAxesCombined, ChevronDown, CircuitBoard, Filter, FlaskConical, Info, LayoutDashboard, List, LogOut, Menu, Settings2, Users } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, errorText, label, session } from './data'

const router = useRouter()
const logoutError = ref('')
const busy = ref(false)
const menuOpen = ref(false)
const nav = computed(() => [
  ['/', 'Обзор', LayoutDashboard], ['/funnel', 'Воронка', Filter], ['/users', 'Пользователи', Users],
  ['/events', 'События', List], ['/predictions', 'ИИ-прогнозы', CircuitBoard], ['/model', 'Качество модели', ChartNoAxesCombined],
  ['/about', 'О системе', Info],
  ...(session.value?.role === 'ADMIN' ? [['/admin', 'Администрирование', Settings2] as const] : []),
] as const)
async function logout() {
  busy.value = true
  logoutError.value = ''
  try {
    await api('/auth/logout', {})
    session.value = null
    await router.replace('/login')
  } catch (error) { logoutError.value = errorText(error) }
  finally { busy.value = false }
}
</script>

<template>
  <RouterView v-if="$route.path === '/login'" />
  <div v-else-if="session" class="shell">
    <a class="skip" href="#content">К содержимому</a>
    <aside class="sidebar">
      <div class="brand-row">
        <RouterLink to="/" class="brand"><span class="mark"><Activity :size="19" /></span><span>Activation AI<small>Продуктовая аналитика</small></span></RouterLink>
        <button type="button" class="mobile-toggle" aria-controls="sections" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen"><Menu :size="17" aria-hidden="true" /> Разделы</button>
      </div>
      <nav id="sections" :class="{'menu-open': menuOpen}" aria-label="Разделы приложения">
        <RouterLink v-for="[path, name, Icon] in nav" :key="path" :to="path" @click="menuOpen = false" :class="{selected: path === '/' ? $route.path === '/' : $route.path.startsWith(path)}">
          <component :is="Icon" :size="17" aria-hidden="true" />{{ name }}
        </RouterLink>
      </nav>
      <div class="side-footer"><FlaskConical :size="15" aria-hidden="true" /> Синтетические данные</div>
    </aside>
    <div class="workspace">
      <header class="topbar">
        <span>{{ $route.name }}</span>
        <details class="account">
          <summary><span class="avatar">{{ session.login.slice(0, 1).toUpperCase() }}</span><span>{{ session.login }}<small>{{ label(session.role) }}</small></span><ChevronDown :size="15" aria-hidden="true" /></summary>
          <div class="account-menu"><button type="button" :disabled="busy" @click="logout"><LogOut :size="16" aria-hidden="true" /> Выйти</button><p v-if="logoutError" role="alert" class="error">{{ logoutError }}</p></div>
        </details>
      </header>
      <main id="content" tabindex="-1"><RouterView :key="$route.path" /></main>
    </div>
  </div>
  <p v-else class="center" role="status">Проверяем сессию…</p>
</template>
