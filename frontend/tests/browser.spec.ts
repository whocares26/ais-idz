import { test, expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const base = process.env.BROWSER_URL || 'http://localhost:18080'
const analyst = process.env.ANALYST_PASSWORD || ''
const admin = process.env.ADMIN_PASSWORD || ''
const screenshots = resolve('../tender-artifacts/screenshots/compact')

async function signIn(page: Page, login: string, pass: string) {
  await page.getByLabel('Логин').fill(login)
  await page.getByLabel('Пароль').fill(pass)
  await page.getByRole('button', {name:'Войти',exact:true}).click()
  await expect(page.getByRole('heading', {name:'Обзор активации'})).toBeVisible()
}

async function audit(page: Page, width: number, height: number, name: string) {
  await page.evaluate(() => window.scrollTo(0, 0))
  const dimensions = await page.evaluate(() => ({
    available: document.documentElement.clientWidth,
    actual: document.documentElement.scrollWidth,
  }))
  expect(dimensions.actual, name).toBeLessThanOrEqual(dimensions.available)
  const result = await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa']).analyze()
  expect(result.violations.map(v => ({id:v.id,targets:v.nodes.map(n=>n.target)})), name).toEqual([])
  const file = `${width}x${height}-${name}`
  await page.screenshot({path:resolve(screenshots, file + '.png')})
  if ((width === 1440 && ['model','detail','about'].includes(name)) || (width === 390 && name === 'overview')) {
    await page.screenshot({path:resolve(screenshots, file + '-full.png'), fullPage:true})
  }
}

for (const [width, height] of [[1920,1080],[1440,900],[1280,720],[390,844]]) {
  test(`рабочие экраны и доступность ${width}×${height}`, async ({browser}) => {
    const context = await browser.newContext({viewport:{width,height},reducedMotion:'reduce',locale:'ru-RU'})
    const page = await context.newPage()
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    await mkdir(screenshots,{recursive:true})
    await page.goto(base + '/')
    await expect(page.getByRole('heading',{name:'Вход в систему'})).toBeVisible()
    await page.keyboard.press('Tab')
    await expect(page.getByLabel('Логин')).toBeFocused()
    await audit(page,width,height,'login')
    if (width === 1440) {
      await page.getByLabel('Логин').fill('analyst')
      await page.getByLabel('Пароль').fill('incorrect')
      await page.getByRole('button',{name:'Войти',exact:true}).click()
      await expect(page.getByRole('alert')).toContainText('Неверный логин')
    }
    await signIn(page,'analyst',analyst)
    await expect(page.getByRole('heading',{name:'Регистрации и активации'})).toBeVisible()
    await expect(page.getByText('Собрано событий')).toBeVisible()
    await expect(page.getByRole('combobox',{name:'Данные',exact:true})).toHaveCount(0)
    await expect(page.getByRole('heading',{name:'Что считается активацией'})).toHaveCount(0)
    if (width === 1920) {
      await expect(page.getByRole('heading',{name:'Регистрации и активации'})).toBeInViewport()
      await expect(page.getByRole('heading',{name:'Воронка',exact:true})).toBeInViewport()
    }
    await audit(page,width,height,'overview')
    const nav = page.getByRole('navigation')
    async function openSection(name: string) {
      if (width === 390) await page.getByRole('button',{name:'Разделы',exact:true}).click()
      await nav.getByRole('link',{name,exact:true}).click()
    }
    await openSection('Воронка')
    await expect(page.getByRole('heading',{name:'Прохождение сценария'})).toBeVisible()
    await audit(page,width,height,'funnel')
    if (width === 390) {
      const table = page.getByRole('region',{name:'Таблица шагов воронки'})
      await table.focus()
      await expect(table).toBeFocused()
      await page.keyboard.press('ArrowRight')
      await expect.poll(() => table.evaluate(element => element.scrollLeft)).toBeGreaterThan(0)
    }
    if (width === 1440) {
      await page.getByText('Фильтры периода и клиентов').click()
      await page.getByLabel('Регистрация с').fill('2025-01-01')
      await page.getByLabel('Регистрация по').fill('2025-01-02')
      await page.getByRole('button',{name:'Применить'}).click()
      await expect(page.getByText('В выбранный период с такими фильтрами нет регистраций.')).toBeVisible()
    }
    await openSection('Пользователи')
    await page.getByLabel('Статус').selectOption('eligible')
    await page.getByRole('button',{name:'Найти клиентов'}).click()
    const userLinks = page.locator('tbody a')
    await expect(userLinks.first()).toBeVisible()
    await audit(page,width,height,'users')
    await userLinks.first().click()
    await expect(page.getByRole('heading',{name:'Что получила нейросеть'})).toBeVisible()
    await page.getByRole('button',{name:'Рассчитать прогноз'}).click()
    await expect(page.getByText('Оценка сохранена.')).toBeVisible()
    await page.getByText('Все входные признаки').click()
    await expect(page.getByText('Минут с последней активности')).toBeVisible()
    await page.getByText('Все входные признаки').click()
    await audit(page,width,height,'detail')
    await openSection('ИИ-прогнозы')
    await expect(page.getByRole('combobox',{name:'Режим',exact:true})).toHaveCount(0)
    await page.getByRole('button',{name:'Рассчитать прогнозы'}).click()
    await expect(page.getByRole('heading',{name:'Результат расчёта'})).toBeVisible()
    await expect(page.locator('tbody tr')
      .filter({has:page.getByRole('cell',{name:/^35\s*%$/})})
      .filter({hasText:'Высокий'})).toHaveCount(0)
    await audit(page,width,height,'predictions')
    await openSection('Качество модели')
    await expect(page.getByRole('heading',{name:'Сравнение моделей'})).toBeVisible()
    await page.getByText('Почему часть клиентов исключена').click()
    await expect(page.getByText(/В сохранённый набор подходящих примеров/)).toBeVisible()
    await page.getByText('Почему часть клиентов исключена').click()
    if (width === 1920) {
      await page.evaluate(() => window.scrollTo(0,0))
      for (const name of ['Архитектура MLP','Выборки','Сравнение моделей','Функция потерь','ROC-кривая','Матрица ошибок MLP']) {
        await expect(page.getByRole('heading',{name,exact:true})).toBeInViewport()
      }
    }
    await audit(page,width,height,'model')
    await openSection('События')
    await expect(page.getByRole('columnheader',{name:'Тип события'})).toBeVisible()
    await audit(page,width,height,'events')
    await page.getByText('Пакеты и CLI').click()
    await expect(page.getByRole('button',{name:'Копировать команду'})).toBeVisible()
    await openSection('О системе')
    await expect(page.getByRole('heading',{name:'О системе'})).toBeVisible()
    await audit(page,width,height,'about')
    await page.getByRole('link',{name:'Начать знакомство с системой'}).click()
    await expect(page.getByRole('heading',{name:'Маршрут первого знакомства'})).toBeVisible()
    await page.locator('.account summary').click()
    await page.getByRole('button',{name:'Выйти',exact:true}).click()
    await expect(page.getByRole('heading',{name:'Вход в систему'})).toBeVisible()
    expect(errors).toEqual([])
    await context.close()
  })
}

test('администратор видит источники и журнал приёма', async ({page}) => {
  await page.setViewportSize({width:1920,height:1080})
  await page.goto(base + '/login')
  await signIn(page,'admin',admin)
  await page.getByRole('link',{name:'Администрирование'}).click()
  await expect(page.getByText('Тендерный имитатор · история',{exact:true})).toBeVisible()
  await audit(page,1920,1080,'admin')
})

test('истёкшая сессия возвращает аналитика к форме входа', async ({page}) => {
  await page.goto(base + '/login')
  await signIn(page,'analyst',analyst)
  await page.context().clearCookies()
  await page.getByRole('navigation').getByRole('link',{name:'Воронка',exact:true}).click()
  await expect(page.getByRole('alert')).toContainText('Сессия завершилась')
  await expect(page).toHaveURL(/\/login/)
})

test('фильтры и действия первого знакомства', async ({page, context}) => {
  await page.setViewportSize({width:1440,height:900})
  await page.goto(base + '/login')
  await signIn(page,'analyst',analyst)
  const nav = page.getByRole('navigation')
  await page.getByText('Фильтры периода и клиентов').click()
  await page.getByRole('combobox',{name:'Устройство',exact:true}).selectOption('mobile')
  await page.getByRole('combobox',{name:'Способ регистрации',exact:true}).selectOption('email')
  await page.getByRole('combobox',{name:'Канал привлечения',exact:true}).selectOption('organic')
  await page.getByLabel('Только с полными 7 сутками').check()
  await page.getByRole('button',{name:'Применить',exact:true}).click()
  await expect(page.getByText('Телефон · Эл. почта · Органика · Полные 7 суток',{exact:true})).toBeVisible()

  await nav.getByRole('link',{name:'Пользователи',exact:true}).click()
  await page.getByLabel('Поиск клиента').fill('03203')
  await page.getByLabel('Риск').selectOption('low')
  await page.getByRole('combobox',{name:'Регистрация',exact:true}).selectOption({label:'Сначала ранние'})
  await page.getByRole('button',{name:'Найти клиентов'}).click()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.getByRole('link',{name:'Клиент 03203'})).toBeVisible()

  await nav.getByRole('link',{name:'ИИ-прогнозы',exact:true}).click()
  await page.getByLabel('Риск').selectOption('high')
  await page.getByRole('button',{name:'Показать'}).click()
  await expect(page.locator('tbody .status').first()).toHaveText('Высокий')
  await page.getByRole('button',{name:'Рассчитать прогнозы'}).click()
  await expect(page.getByRole('heading',{name:'Результат расчёта'})).toBeVisible()

  await nav.getByRole('link',{name:'Качество модели',exact:true}).click()
  await page.getByLabel('Выборка').selectOption('validation')
  await expect(page.getByText('Валидация · строки — фактический класс, столбцы — прогноз')).toBeVisible()

  await nav.getByRole('link',{name:'События',exact:true}).click()
  await page.getByLabel('Тип события').selectOption('registration')
  await page.getByRole('button',{name:'Применить',exact:true}).click()
  await expect(page.locator('tbody tr').first()).toContainText('Регистрация')
  await page.getByRole('button',{name:'Обновить',exact:true}).click()
  await page.getByText('Пакеты и CLI').click()
  const secure = await page.evaluate(() => window.isSecureContext)
  if (secure) await context.grantPermissions(['clipboard-read','clipboard-write'])
  await page.getByRole('button',{name:'Копировать команду'}).click()
  await expect(page.getByText(secure ? 'Команда скопирована.' : 'Выделите команду и скопируйте её вручную.')).toBeVisible()

  await nav.getByRole('link',{name:'О системе',exact:true}).click()
  for (const [title,value] of [['Высокая вероятность','86,4'],['Средняя вероятность','54,2'],['Низкая вероятность','22']]) {
    await page.getByRole('link',{name:title,exact:true}).click()
    await expect(page.locator('.score')).toContainText(value)
    await nav.getByRole('link',{name:'О системе',exact:true}).click()
  }
})

test('тендерный имитатор отправляет реальные события до получения подборки', async ({page}) => {
  const visual = process.env.SIMULATOR_URL || 'http://localhost:18081'
  const dimensions = [[1440,900],[390,844]]
  for (const [width,height] of dimensions) {
    await page.setViewportSize({width,height})
    await page.goto(visual)
    const reset = page.getByRole('button',{name:'Начать новую демонстрацию'})
    if (await reset.isVisible()) await reset.click()
    await expect(page.getByRole('heading',{name:'Зарегистрировать компанию'})).toBeVisible()
    await audit(page,width,height,'simulator-registration')
    await page.getByRole('button',{name:'Зарегистрироваться'}).click()
    await expect(page.getByRole('button',{name:'Войти в сервис'})).toBeVisible()
    await page.reload()
    await page.getByRole('button',{name:'Войти в сервис'}).click()
    await page.getByLabel('Регион поиска').selectOption('center')
    await page.getByRole('checkbox',{name:'ИТ и связь'}).check()
    await page.getByRole('checkbox',{name:'Оборудование'}).check()
    await audit(page,width,height,'simulator-profile')
    await page.getByRole('button',{name:'Сохранить профиль'}).click()
    await page.getByRole('button',{name:'Получить подборку'}).click()
    await expect(page.getByRole('heading',{name:'Первая подборка получена'})).toBeVisible()
    await expect(page.locator('tbody tr')).toHaveCount(2)
    await audit(page,width,height,'simulator-collection')
    const link = new URL((await page.getByRole('link',{name:/Журнал событий/}).getAttribute('href'))!)
    expect(link.searchParams.get('q')).toMatch(/^browser-/)
    await page.goto(base + link.pathname + link.search)
    if (await page.getByRole('button',{name:'Войти',exact:true}).isVisible()) {
      await page.getByLabel('Логин').fill('analyst')
      await page.getByLabel('Пароль').fill(analyst)
      await page.getByRole('button',{name:'Войти',exact:true}).click()
    }
    await expect(page.locator('tbody tr')).toHaveCount(6)
    await expect(page.getByRole('cell',{name:'Получение первой подборки тендеров',exact:true})).toHaveCount(1)
    await expect(page.getByRole('cell',{name:'Выбор направлений деятельности',exact:true})).toBeVisible()
  }
})
