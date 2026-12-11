<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { ChartConfiguration } from 'chart.js'
import { api, date, errorText, label, number, type ModelMetric, type ModelReport } from './data'
import ChartPanel from './ChartPanel.vue'
import Flow from './Flow.vue'
const population = ref<{version:string;total:number;immature?:number;registration_unavailable?:number;early_activation?:number;eligible?:number}>()
const populationMatches = computed(() => population.value?.version === report.value?.version && population.value?.eligible === report.value?.eligible_rows)
const report = ref<ModelReport>()
const error = ref('')
const loading = ref(true)
const phase = ref('test')
const metrics = [
  ['accuracy','Accuracy','Доля верных ответов'],['precision','Precision','Доля верных среди положительных прогнозов'],
  ['recall','Recall','Доля найденных активаций'],['f1','F1','Гармоническое среднее precision и recall'],
  ['roc_auc','ROC-AUC','Как часто клиент с активацией получает более высокую оценку, чем клиент без активации. 0,5 соответствует случайному порядку.'],['average_precision','AP','Сводная точность поиска активированных клиентов при разных порогах вероятности.'],
  ['brier','Brier','Средний квадрат ошибки оценки, меньше лучше'],
] as const
const modelNames = ['MLP', 'Logistic', 'Dummy']
const modelTitles: Record<string,string> = {MLP:'Нейросеть MLP', Logistic:'Логистическая регрессия', Dummy:'Базовая модель Dummy'}
const palette = ['#24519b','#407960','#687588']
const dash = [[], [6, 3], [2, 4]]
const fmt = new Intl.NumberFormat('ru-RU',{minimumFractionDigits:3,maximumFractionDigits:3}).format
const matrixNames = ['Не активируется', 'Активируется']
const roc = computed<ChartConfiguration>(() => ({
  type:'scatter', data:{datasets:modelNames.filter(name => report.value?.roc[name]).map((name,i) => ({
    label:modelTitles[name],data:report.value!.roc[name].fpr.map((x,j)=>({x,y:report.value!.roc[name].tpr[j]})),
    showLine:true,borderColor:palette[i],backgroundColor:palette[i],borderDash:dash[i],pointRadius:0,
  }))}, options:{scales:{x:{min:0,max:1,title:{display:true,text:'Доля ложноположительных'}},y:{min:0,max:1,title:{display:true,text:'Доля истинноположительных'}}}},
}))
const calibration = computed<ChartConfiguration>(() => ({
  type:'scatter', data:{datasets:modelNames.filter(name => report.value?.calibration[name]).map((name,i) => ({
    label:modelTitles[name],data:report.value!.calibration[name].mean_score.map((x,j)=>({x,y:report.value!.calibration[name].fraction_positive[j]})),
    showLine:true,borderColor:palette[i],backgroundColor:palette[i],borderDash:dash[i],pointRadius:3,
  }))}, options:{scales:{x:{min:0,max:1,title:{display:true,text:'Средняя оценка'}},y:{min:0,max:1,title:{display:true,text:'Фактическая доля'}}}},
}))
const loss = computed<ChartConfiguration>(() => ({
  type:'line', data:{labels:report.value?.loss.map((_,i)=>i+1),datasets:[{
    label:'Потеря',data:report.value?.loss ?? [],borderColor:'#315caa',pointRadius:0,
  }]}, options:{plugins:{legend:{display:false}},scales:{x:{title:{display:true,text:'Итерация'},ticks:{maxTicksLimit:8,maxRotation:0}},y:{title:{display:true,text:'Логарифмическая потеря'}}}},
}))
async function load() {
  loading.value = true
  error.value = ''
  try {
    report.value = await api<ModelReport>('/models/metrics')
    population.value = await api<NonNullable<typeof population.value>>('/models/experiment-population').catch(() => undefined)
  }
  catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
}
onMounted(load)
</script>
<template>
  <header class="page-heading"><h1>Качество модели</h1></header>
  <p v-if="loading" class="notice" role="status">Загружаем результаты эксперимента…</p>
  <div v-else-if="error" class="notice"><p role="alert">{{ error }}</p><button @click="load">Повторить</button></div>
  <template v-else-if="report">
    <div class="model-top spaced">
      <section class="panel"><header><h2>Архитектура MLP</h2></header>
        <Flow :items="[{name:String(report.input_units),note:'Входы'}, ...report.parameters.hidden_layer_sizes.map((size,index)=>({name:String(size),note:'Скрытый слой ' + (index + 1)})), {name:'1',note:'Выход'}]" title="Архитектура полносвязной нейросети" />
        <details class="tech"><summary>Параметры обучения</summary><p>ReLU · Adam · порог {{ report.threshold * 100 }}% · регуляризация {{ report.parameters.alpha }}</p><p class="wrap">Версия {{ report.version }} · scikit-learn {{ report.sklearn }} · seed {{ report.seed }}.</p></details>
      </section>
      <section class="panel"><header><h2>Выборки</h2></header>
        <dl class="facts model-samples"><div v-for="name in ['train','validation','test']" :key="name"><dt>{{ label(name) }}</dt><dd>{{ number(report.partitions[name].size) }}</dd></div></dl>
        <details class="tech"><summary>Почему часть клиентов исключена</summary>
          <p v-if="populationMatches && population">Незавершённый срок: {{ number(population.immature ?? 0) }} · активация в первые 24 ч: {{ number(population.early_activation ?? 0) }} · поздняя регистрация: {{ number(population.registration_unavailable ?? 0) }}.</p>
          <p>В сохранённый набор подходящих примеров вошли {{ number(report.eligible_rows) }} клиентов. Исключено на границах периодов: {{ number(report.embargo_rows) }}.</p>
        </details>
      </section>
    </div>
    <section id="results" class="panel spaced"><header class="split"><div><h2>Сравнение моделей</h2></div>
      <label>Выборка<select v-model="phase"><option v-for="split in ['train','validation','test']" :key="split" :value="split">{{ label(split) }}</option></select></label></header>
      <div class="table-scroll" role="region" tabindex="0" aria-label="Сравнение метрик"><table>
        <thead><tr><th scope="col">Модель</th><th v-for="[key,title,description] in metrics" :key="key" scope="col" class="num" :title="description">{{ title }}</th></tr></thead>
        <tbody><tr v-for="name in modelNames" :key="name"><th scope="row">{{ modelTitles[name] }}</th><td v-for="[key] in metrics" :key="key" class="num">{{ fmt(report.metrics[phase][name][key as keyof Omit<ModelMetric,'confusion'>]) }}</td></tr></tbody>
      </table></div>
      <details class="chart-data"><summary>Как читать метрики</summary><dl class="features"><div v-for="[key,title,description] in metrics" :key="key"><dt>{{ title }}</dt><dd>{{ description }}</dd></div></dl></details>
    </section>
    <div class="model-grid model-results spaced">
      <section class="panel"><header><h2>Функция потерь</h2><p>{{ report.iterations }} итераций<span v-if="report.iterations === report.parameters.max_iter"> · достигнут лимит</span></p></header>
        <ChartPanel :config="loss" title="Функция потерь MLP по итерациям" />
      </section>
      <section class="panel"><header><h2>ROC-кривая</h2><p>Тестовая выборка</p></header><ChartPanel :config="roc" title="ROC тестовых оценок Dummy, Logistic и MLP" /></section>
      <section class="panel"><header><h2>Матрица ошибок MLP</h2><p>{{ label(phase) }} · строки — фактический класс, столбцы — прогноз</p></header>
        <div class="table-scroll" role="region" tabindex="0" aria-label="Матрица ошибок"><table class="matrix"><thead><tr><th scope="col">Исход</th><th v-for="name in matrixNames" :key="name" scope="col" class="num">{{ name }}</th></tr></thead><tbody>
          <tr v-for="(row,i) in report.metrics[phase].MLP.confusion" :key="i"><th scope="row">{{ matrixNames[i] }}</th><td v-for="(value,j) in row" :key="j" class="num" :class="{diagonal:i===j}">{{ number(value) }}</td></tr>
        </tbody></table></div>
        <details class="tech"><summary>Как читать матрицу</summary><p>По диагонали — верные прогнозы. Вне диагонали — ложные тревоги и пропущенные активации.</p></details>
      </section>
    </div>
    <details class="panel spaced compact-disclosure"><summary>Калибровка · тестовая выборка</summary><ChartPanel :config="calibration" title="Калибровка оценок на тестовых данных" /></details>
    <details class="panel compact-disclosure"><summary>Границы выборок · МСК</summary>
      <div class="table-scroll" role="region" tabindex="0" aria-label="Границы временных выборок"><table><thead><tr><th scope="col">Выборка</th><th scope="col">Первая регистрация</th><th scope="col">Последняя регистрация</th><th scope="col" class="num">Всего</th><th scope="col" class="num">Класс 0</th><th scope="col" class="num">Класс 1</th></tr></thead>
        <tbody><tr v-for="name in ['train','validation','test']" :key="name"><th scope="row">{{ label(name) }}</th><td>{{ date(report.partitions[name].first) }}</td><td>{{ date(report.partitions[name].last) }}</td><td class="num">{{ number(report.partitions[name].size) }}</td><td class="num">{{ number(report.partitions[name].classes['0']) }}</td><td class="num">{{ number(report.partitions[name].classes['1']) }}</td></tr></tbody></table></div>
    </details>
    <p class="measure-context model-caution">Качество измерено на синтетических данных. Для реальных клиентов нужна отдельная проверка.</p>
  </template>
</template>
