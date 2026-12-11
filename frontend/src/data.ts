import { ref } from 'vue'

export interface Account { id: number; login: string; role: 'ADMIN' | 'ANALYST'; is_active: boolean; created_at: string }
export interface Page<T> { items: T[]; page: number; page_size: number; total: number }
export type Features = Record<string, string | number | null>
export interface Prediction {
  id: number; service_user_id: number; external_id?: string; model_run_id: string; as_of: string
  feature_snapshot: Features
  activation_score: number; risk_level: string; mode: string; status?: string; horizon?: string
}
export interface ServiceUser {
  id: number; external_id: string; registered_at: string; device_type: string
  registration_method: string; acquisition_source: string; status: string; steps: number; prediction?: Prediction
}
export interface EventRow { id: number; external_id: string; event_type: string; occurred_at: string; received_at: string; source: string; external_event_id?: string; service_user_id: number; source_available_at?: string; properties?: unknown }
export interface UserDetails extends ServiceUser {
  cutoff: string; horizon: string; observation: string; features: Features | null; prediction_state: string
  events: EventRow[]; predictions: Prediction[]; architectures: Record<string, number[]>; current_model_version: string | null
}
export interface FunnelStep { code: string; count: number; from_registration: number | null; from_previous: number | null; lost: number; not_reached_next: number | null }
export interface Overview {
  registered: number; activated: number; conversion: number | null; high: number; scored: number; immature: number
  event_count: number; saved_clients: number; observation: string; funnel: FunnelStep[]; cohorts: {week: string; registered: number; activated: number}[]
}
export interface Receipt { id: number; source: string; created_at: string; accepted: number; duplicate: number; rejected: number; reasons: Record<string, number> }
export interface Intake { totals: Pick<Receipt, 'accepted' | 'duplicate' | 'rejected'>; recent: Receipt[] }
export interface Source { id: number; name: string; historical: boolean; is_active: boolean }
export interface ModelMetric { accuracy: number; precision: number; recall: number; f1: number; roc_auc: number; average_precision: number; brier: number; confusion: number[][] }
export interface ModelReport {
  version: string; observation: string; seed: number; feature_version: string; sklearn: string
  threshold: number; parameters: {hidden_layer_sizes: number[]; alpha: number; max_iter: number}
  input_units: number; iterations: number; eligible_rows: number; embargo_rows: number; loss: number[]
  partitions: Record<string, {size: number; classes: Record<string, number>; first: string; last: string}>
  metrics: Record<string, Record<string, ModelMetric>>
  roc: Record<string, {fpr: number[]; tpr: number[]}>
  calibration: Record<string, {mean_score: number[]; fraction_positive: number[]}>
}

export const session = ref<Account | null>(null)
export const expired = ref(0)
export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message) }
}
export async function api<T>(path: string, body?: object): Promise<T> {
  const res = await fetch('/api/v1' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Activation-Request': '1' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const info = await res.json().catch(() => ({}))
    if (res.status === 401 && path !== '/auth/login') {
      if (session.value) expired.value++
      session.value = null
    }
    throw new ApiError(res.status, typeof info.detail === 'string' ? info.detail : 'Сервер недоступен. Повторите запрос.')
  }
  return res.json()
}
export function params(values: Record<string, string | number | boolean>) {
  return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== '').map(([key, value]) => [key, String(value)])).toString()
}
export const errorText = (error: unknown) => error instanceof Error ? error.message : 'Не удалось выполнить запрос'
export const number = new Intl.NumberFormat('ru-RU').format
const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 1 })
export const pct = (value?: number | null) => value == null ? '—' : percent.format(value)
export function scorePct(value?: number | null) {
  const formatted = pct(value)
  if (value == null) return formatted
  for (const boundary of [.35, .70, 1]) {
    if (value < boundary && formatted === pct(boundary)) return '< ' + formatted
  }
  return value > 0 && formatted === pct(0) ? '> ' + formatted : formatted
}
const moscowDateTime = new Intl.DateTimeFormat('ru-RU', {dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Moscow'})
export const date = (value: string) => moscowDateTime.format(new Date(value))
export const labels: Record<string, string> = {
  registration: 'Регистрация', first_login: 'Первый вход', profile_saved: 'Сохранение профиля компании', interests_selected: 'Выбор направлений деятельности', collection_requested: 'Запрос подборки',
  collection_received: 'Получение первой подборки тендеров', step_error: 'Ошибка шага', page_view: 'Просмотр страницы', session_started: 'Начало сессии', login: 'Повторный вход',
  activated: 'Первая подборка получена', waiting: 'Прошло менее 24 ч', eligible: 'Срок активации ещё не истёк', closed: 'Подборка не получена за 7 суток',
  high: 'Высокий', medium: 'Средний', low: 'Низкий', email: 'Эл. почта', phone: 'Телефон', other: 'Другой',
  desktop: 'Компьютер', mobile: 'Телефон', tablet: 'Планшет', organic: 'Органика', ads: 'Реклама', referral: 'Рекомендация',
  demo: 'Демо-срез', live: 'Текущие', historical: 'Исторические',
  registration_method: 'Способ регистрации', device_type: 'Устройство', acquisition_source: 'Канал привлечения',
  login_count_24h: 'Входы', session_count_24h: 'Сессии', page_view_count_24h: 'Просмотры страниц', completed_steps_24h: 'Пройденные шаги',
  profile_saved_24h: 'Профиль компании сохранён', interests_selected_24h: 'Направления деятельности выбраны', step_error_count_24h: 'Ошибки',
  minutes_to_first_login: 'Минут до первого входа', minutes_since_last_activity_at_cutoff: 'Минут с последней активности',
  empty_collection: 'Подборка пуста', missing_collection_prerequisites: 'Сначала нужны первый вход, профиль и направления', scenario_mismatch: 'Другой сценарий', invalid_schema: 'Неверный формат', invalid_source_availability: 'Некорректное время доступности', future_event: 'Событие из будущего',
  unknown_registration: 'Регистрация отсутствует', before_registration: 'Событие до регистрации', event_id_conflict: 'Конфликт ID события',
  registration_conflict: 'Регистрация уже есть', invalid_registration_segment: 'Некорректный сегмент',
  registration_unavailable: 'Регистрация стала доступна после среза', early_activation: 'Активирован к срезу', immature: 'Окно ещё открыто', not_found: 'Пользователь отсутствует в режиме',
  train: 'Обучение', validation: 'Валидация', test: 'Тест', ANALYST: 'Аналитик', ADMIN: 'Администратор',
}
export const label = (key: string) => labels[key] || key
export const steps = ['registration', 'first_login', 'profile_saved', 'collection_received']

export const dataFlow = [
  {name:'Вымышленный SaaS-сервис', note:'Компания ищет подходящие тендеры'},
  {name:'События пользователей', note:'Имитатор отправляет действия'},
  {name:'PostgreSQL', note:'Хранит проверенные события'},
  {name:'Анализ поведения', note:'Строит воронку и признаки'},
  {name:'Нейронная сеть', note:'Обрабатывает первые 24 часа'},
  {name:'Прогноз активации', note:'Оценивает достижение цели'},
]
export const forecastFlow = [
  {name:'Регистрация', note:'Начинается отсчёт семи суток'},
  {name:'Через 24 часа', note:'По доступным действиям формируется прогноз'},
  {name:'Конец 7-х суток', note:'Проверяем, получена ли первая подборка'},
]
export const examples = [
  {id:3204, label:'Высокая вероятность', external:'tender-42-20261201-03203'},
  {id:3408, label:'Средняя вероятность', external:'tender-42-20261201-03407'},
  {id:3290, label:'Низкая вероятность', external:'tender-42-20261201-03289'},
]

export const defaultSimulatorUrl = 'http://localhost:18081'

export const workspaceMode = 'workspace'
export const clientName = (externalId: string) => {
  const suffix = externalId.startsWith('browser-') ? externalId.slice(-7) : externalId.split('-').at(-1)
  return 'Клиент ' + (suffix || externalId)
}
