import { createApp, watch } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import { api, ApiError, expired, session, type Account } from './data'
import App from './App.vue'
import Login from './Login.vue'
import Analytics from './Analytics.vue'
import Users from './Users.vue'
import Detail from './Detail.vue'
import Events from './Events.vue'
import Predictions from './Predictions.vue'
import Model from './Model.vue'
import Admin from './Admin.vue'
import About from './About.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'Вход', component: Login },
    { path: '/', name: 'Обзор', component: Analytics },
    { path: '/funnel', name: 'Воронка активации', component: Analytics },
    { path: '/users', name: 'Пользователи', component: Users },
    { path: '/users/:id', name: 'Карточка пользователя', component: Detail },
    { path: '/events', name: 'События', component: Events },
    { path: '/predictions', name: 'ИИ-прогнозы', component: Predictions },
    { path: '/model', name: 'Качество модели', component: Model },
    { path: '/admin', name: 'Администрирование', component: Admin },
    { path: '/about', name: 'О системе', component: About },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({top: 0}),
})
router.beforeEach(async to => {
  if (!session.value) {
    try { session.value = await api<Account>('/auth/me') }
    catch (error) {
      if (to.path !== '/login') return {path: '/login', query: error instanceof ApiError && error.status === 401 ? {next: to.fullPath} : {unavailable: '1'}}
    }
  }
  if (to.path === '/login' && session.value) return '/'
  if (to.path === '/admin' && session.value?.role !== 'ADMIN') return '/'
  document.title = to.name ? `${String(to.name)} · Activation AI` : 'Activation AI'
})
watch(expired, () => {
  if (router.currentRoute.value.path !== '/login') {
    void router.replace({path: '/login', query: {expired: '1', next: router.currentRoute.value.fullPath}})
  }
})
createApp(App).use(router).mount('#app')
