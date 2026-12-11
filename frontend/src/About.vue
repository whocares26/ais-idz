<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { defaultSimulatorUrl, api, dataFlow, errorText, examples, number, type ModelReport } from './data'
import Flow from './Flow.vue'
const report = ref<ModelReport>()
const simulator = ref(defaultSimulatorUrl)
const error = ref('')
const loading = ref(true)
onMounted(async () => {
  void api<{simulator_url:string}>('/demo/config').then(config => simulator.value = config.simulator_url).catch(() => {})
  try { report.value = await api<ModelReport>('/models/metrics') }
  catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
})
</script>
<template>
  <header class="page-heading"><div><h1>О системе</h1><p>Индивидуальное задание по дисциплине «Системы искусственного интеллекта».</p></div></header>
  <section class="panel orientation">
    <h2>Прогнозирование первичной активации пользователей SaaS-сервиса</h2>
    <p><strong>Тема №5.</strong> Моделирование на основе нейронных сетей прямого распространения.</p>
    <p>Цель проекта — оценить по первым действиям клиента, успеет ли он получить первую персональную подборку тендеров за семь суток. Внешний SaaS-сервис помогает вымышленным компаниям искать закупки по профилю и направлениям деятельности.</p>
    <a class="action-link" href="#first-visit">Начать знакомство с системой</a>
  </section>
  <section class="panel spaced">
    <header><h2>Как устроена система</h2><p>Учебная система применяет свою обученную полносвязную модель MLP. Расчёт выполняется локально средствами scikit-learn.</p></header>
    <Flow :items="dataFlow" title="Схема движения данных" />
    <details class="tech"><summary>Цель и принцип прогнозирования</summary>
      <p>Активация — первая персональная подборка тендеров, полученная до конца седьмых суток. Входные признаки формируются из событий, известных через 24 часа после регистрации. Первый вход и заполнение профиля дают признаки поведения, а реальное получение подборки определяет итог.</p>
      <p>При обучении MLP уточняет веса, сравнивая прогноз с известным исходом. Обучение и тест разделены по времени. Dummy служит базовой оценкой по доле активаций, а логистическая регрессия — контрольной моделью.</p>
    </details>
    <details class="tech"><summary>Компоненты и технологии</summary>
      <dl class="features">
        <div><dt>Имитатор · Python</dt><dd>Воспроизводит действия синтетических клиентов и отправляет их по REST API</dd></div>
        <div><dt>Backend · FastAPI</dt><dd>Проверяет входящие события, формирует признаки и применяет обученную модель</dd></div>
        <div><dt>PostgreSQL</dt><dd>Хранит события, учётные записи, сведения о модели и сохранённые прогнозы</dd></div>
        <div><dt>Frontend · Vue и Chart.js</dt><dd>Показывает воронку, карточки клиентов, оценки и графики эксперимента</dd></div>
      </dl>
    </details>
  </section>
  <section id="first-visit" class="panel spaced" tabindex="-1">
    <header><h2>Маршрут первого знакомства</h2></header>
    <ol class="journey-list">
      <li><a :href="simulator">Тендерный сервис</a> · получите подборку и перейдите оттуда в журнал событий Activation AI.</li>
      <li><RouterLink to="/funnel">Воронка</RouterLink> · сравните число клиентов на каждом шаге.</li>
      <li><RouterLink to="/users/3204">Карточка клиента</RouterLink> · найдите границу первых 24 часов и откройте входные признаки.</li>
      <li><RouterLink to="/predictions">Прогнозы</RouterLink> · посмотрите, как оценки распределяются по риску.</li>
      <li><RouterLink to="/model">Качество модели</RouterLink> · сравните нейросеть с двумя базовыми моделями.</li>
    </ol>
    <div class="actions"><RouterLink v-for="example in examples" :key="example.id" :to="'/users/'+example.id">{{ example.label }}</RouterLink></div>
  </section>
  <section class="panel">
    <header><h2>Что показал эксперимент</h2></header>
    <p v-if="loading" role="status">Загружаем результаты эксперимента…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="report">Тест на {{ number(report.partitions.test.size) }} клиентах. ROC-AUC нейросети — {{ report.metrics.test.MLP.roc_auc.toLocaleString('ru-RU',{maximumFractionDigits:3}) }}. Подробное сравнение и ограничения приведены на странице <RouterLink to="/model">«Качество модели»</RouterLink>.</p>
    <p class="measure-context">Работа демонстрирует метод на синтетических данных. Для практического применения потребовалась бы отдельная проверка на реальных клиентах.</p>
  </section>
</template>
