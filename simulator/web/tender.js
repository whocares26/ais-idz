const heading = document.querySelector('#heading')
const body = document.querySelector('#body')
const feedback = document.querySelector('#feedback')
const identity = document.querySelector('#identity')
const reset = document.querySelector('#reset')
const steps = [...document.querySelectorAll('#progress li')]
const money = new Intl.NumberFormat('ru-RU', {style:'currency',currency:'RUB',maximumFractionDigits:0})
let state

function element(tag, text, parent = body) {
  const node = document.createElement(tag)
  node.textContent = text
  parent.append(node)
  return node
}

async function request(path, data) {
  const result = await fetch('/demo' + path, data == null ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data),
  })
  const payload = await result.json()
  if (!result.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Проверьте значения полей.')
  return payload
}

function notify(text) {
  feedback.textContent = text
  feedback.hidden = !text
}

async function change(path, data, button) {
  button.disabled = true
  notify('Передаём действие в Activation AI…')
  try {
    state = {...state, ...await request(path, data)}
    if (path === "/reset") { state.external_id = null; state.profile = null; state.collection = [] }
    render()
    heading.focus({preventScroll:true})
    notify(path === '/reset' ? 'Готово к новой демонстрации. Предыдущие события остались в журнале.' : 'Действие подтверждено и доступно в журнале Activation AI.')
  } catch (error) {
    notify(error.message || 'Не удалось выполнить действие. Повторите попытку.')
    button.disabled = false
  }
}

function select(form, name, title, choices) {
  const label = element('label', title, form)
  const field = element('select', '', label)
  field.name = name
  for (const [value,name] of choices) element('option', name, field).value = value
}

function formAction(path, text, configure = () => {}, payload = () => ({})) {
  const form = element('form', '')
  configure(form)
  const button = element('button', text, form)
  form.addEventListener('submit', event => {
    event.preventDefault()
    const data = payload(new FormData(form))
    if (data) void change(path, data, button)
  })
}

function render() {
  body.replaceChildren()
  const index = ['new','registered','signed_in','profile','received'].indexOf(state.stage)
  steps.forEach((step,i) => {
    step.classList.toggle('done', i < index)
    if (i === index) step.setAttribute('aria-current','step')
    else step.removeAttribute('aria-current')
  })
  reset.hidden = state.stage === 'new'
  identity.hidden = !state.external_id
  identity.textContent = state.external_id ? 'ID клиента в журнале: ' + state.external_id : ''
  document.querySelector('#analytics').href = state.analytics + '/events' + (state.external_id ? '?q=' + encodeURIComponent(state.external_id) : '')

  if (state.stage === 'new') {
    heading.textContent = 'Зарегистрировать компанию'
    element('p','Выберите вымышленную компанию. Контактные данные для демонстрации не нужны.')
    formAction('/register','Зарегистрироваться', form => {
      select(form,'company','Учебная компания',state.companies.map((name,i)=>[i,name]))
      select(form,'method','Способ регистрации',[['email','Электронная почта'],['phone','Телефон'],['other','Другой']])
    }, data => ({company:Number(data.get('company')),method:data.get('method'),device:matchMedia('(max-width:680px)').matches?'mobile':'desktop'}))
  } else if (state.stage === 'registered') {
    heading.textContent = 'Вход в сервис'
    element('p','Вы зарегистрировали ' + state.company + '. Продолжите в этой демо-сессии.')
    formAction('/login','Войти в сервис')
  } else if (state.stage === 'signed_in') {
    heading.textContent = 'Профиль компании'
    element('p','Выберите регион и направления деятельности. По ним сервис отберёт подходящие тендеры.')
    formAction('/profile','Сохранить профиль', form => {
      select(form,'region','Регион поиска',[['all','Все регионы'],...Object.entries(state.regions)])
      const fieldset = element('fieldset','',form)
      element('legend','Направления деятельности',fieldset)
      for (const [key,name] of Object.entries(state.sectors)) {
        const label = element('label','',fieldset)
        const box = element('input','',label)
        box.type = 'checkbox'
        box.name = 'sectors'
        box.value = key
        label.append(document.createTextNode(name))
      }
    }, data => {
      const sectors = data.getAll('sectors')
      if (!sectors.length) { notify('Укажите хотя бы одно направление.'); return null }
      return {region:data.get('region'),sectors}
    })
  } else if (state.stage === 'profile') {
    heading.textContent = 'Получить подборку'
    const {region,sectors} = state.profile
    element('p','Регион: ' + (state.regions[region] || 'все регионы') + '. Направления: ' + sectors.map(key=>state.sectors[key]).join(', ') + '.')
    element('p','Сервис отфильтрует синтетические тендеры и передаст в аналитику событие получения подборки.')
    formAction('/collection','Получить подборку')
  } else {
    heading.textContent = 'Первая подборка получена'
    element('p','Подходящих тендеров: ' + state.collection.length + '. В Activation AI передано одно событие получения подборки.')
    const hint = element('p','На узком экране таблицу можно прокручивать вправо.')
    hint.className = 'table-hint'
    const wrapper = element('div','')
    wrapper.className = 'table-scroll'
    wrapper.tabIndex = 0
    wrapper.setAttribute('role','region')
    wrapper.setAttribute('aria-label','Персональная подборка')
    const table = element('table','',wrapper)
    const header = element('tr','',element('thead','',table))
    for (const name of ['Тендер','Заказчик','Начальная цена','Регион','Подать заявку до']) element('th',name,header).scope = 'col'
    const rows = element('tbody','',table)
    for (const item of state.collection) {
      const row = element('tr','',rows)
      const date = new Intl.DateTimeFormat('ru-RU',{timeZone:'UTC'}).format(new Date(item.deadline))
      ;[item.title,item.buyer,money.format(item.price),item.region,date].forEach((value,i)=>{
        const cell = element('td',value,row)
        if (i === 2) cell.className = 'price'
      })
    }
  }
}

reset.addEventListener('click',()=>void change('/reset',{},reset).finally(()=>{ reset.disabled = false }))
request('').then(data=>{
  state = data
  render()
}).catch(()=>{
  heading.textContent = 'Загрузка не удалась'
  element('p','Проверьте запуск контейнера simulator и обновите страницу.')
})
