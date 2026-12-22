// Run with Playwright available to Node and a local-fixture Vite build (see backlog).
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import path from 'node:path'

const { chromium } = createRequire(import.meta.url)('playwright')

const origin = 'http://127.0.0.1:4317'
const api = 'http://127.0.0.1:8001'
const courses = [
  ['Data Structures', 'CSE 3318'],
  ['Linear Algebra', 'MATH 3330'],
  ['Operating Systems', 'CSE 3320'],
  ['Database Systems', 'CSE 3330'],
  ['Technical Writing', ''],
].map(([name, code], index) => ({
  id: 'c' + index, name, code, user_id: 'student', created_at: '2026-01-0' + (5 - index),
}))
const metrics = Object.fromEntries(courses.map(({ id }, i) => [id, {
  documents: [7, 4, 9, 6, 0][i],
  attempts: [12, 8, 10, 0, 0][i],
  accuracy: [83, 75, 90, null, null][i],
}]))

async function checkDashboard(page, width, theme) {
  const errors = []
  let overviewCalls = 0
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(theme => {
    localStorage.theme = theme
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      user: { id: 'student', email: 'student@example.invalid' },
      access_token: 'fixture', refresh_token: 'fixture', token_type: 'bearer',
      expires_at: Math.floor(Date.now() / 1000) + 3600,
    }))
  }, theme)
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === origin) {
      const filename = url.pathname === '/' ? 'index.html' : url.pathname
      return route.fulfill({ path: path.join(process.env.DASHBOARD_DIST || 'dist', filename) })
    }
    if (url.href === api + '/courses/dashboard/overview') {
      overviewCalls++
      return route.fulfill({ json: { courses, metrics } })
    }
    if (url.href === api + '/query/courses/c0/conversations') {
      return route.fulfill({ json: { conversations: [] } })
    }
    if (url.href === api + '/courses/c0/workspace') {
      return route.fulfill({ json: { course: courses[0], documents: [] } })
    }
    errors.push(url.pathname)
    return route.abort()
  })
  await page.goto(origin)
  const card = page.locator('article.course-card').first()
  const open = card.getByRole('button', { name: 'Open Data Structures' })
  await open.waitFor()
  await page.evaluate(() => document.fonts.ready)
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), theme)
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  const tops = await page.locator('.stat-cell').evaluateAll(cells => cells.map(cell => cell.offsetTop))
  assert.equal(tops.length, 3)
  assert.equal(new Set(tops).size, 1)
  if (width === 375) assert((await page.locator('.stats-strip').boundingBox()).height < 110)
  // Check the full-card hit area without activating the nested menu.
  assert(await open.evaluate(button => {
    const { left, right, top, bottom } = button.closest('article').getBoundingClientRect()
    return [[left + 8, top + 12], [right - 12, bottom - 12]].every(([x, y]) =>
      document.elementFromPoint(x, y)?.closest('button') === button)
  }))
  // Frappe's neutral tokens use OKLCH with zero chroma, so relative luminance is L cubed.
  const contrast = await card.evaluate(el => {
    const luminance = color => Number(color.match(/^oklch\(([0-9.]+) 0 0\)$/)[1]) ** 3
    const text = luminance(getComputedStyle(el.querySelector('.course-date')).color)
    const panel = luminance(getComputedStyle(el).backgroundColor)
    return (Math.max(text, panel) + 0.05) / (Math.min(text, panel) + 0.05)
  })
  assert(contrast >= 4.5)
  if (process.env.DASHBOARD_SHOTS) {
    await page.screenshot({ path: path.join(process.env.DASHBOARD_SHOTS, 'dashboard-' + width + '-' + theme + '.png'), fullPage: true })
  }
  if (width < 820) await page.getByRole('button', { name: 'Open navigation' }).click()
  const navigation = page.locator('.side-item--course:visible')
  assert.equal(await navigation.first().innerText(), 'Data Structures\nCSE 3318')
  assert.equal(await navigation.last().innerText(), 'Technical Writing')
  if (width < 820) await page.getByRole('button', { name: 'Close navigation' }).click()

  const menu = card.getByRole('button', { name: 'Options for Data Structures' })
  for (const action of ['Edit course', 'Delete course']) {
    await menu.click()
    await page.getByText(action, { exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(page.url(), origin + '/')
  }
  assert.equal(overviewCalls, 1)
  await menu.focus()
  await page.keyboard.press('Tab')
  assert(await open.evaluate(el => el.matches(':focus-visible') && getComputedStyle(el, '::after').outlineStyle !== 'none'))
  await page.keyboard.press('Enter')
  await page.waitForURL('**/courses/c0')
  await page.getByRole('button', { name: 'Back to courses' }).click()
  await page.getByRole('radio', { name: 'List view' }).click()
  await page.locator('article[data-view="list"]').first().waitFor()
  await card.click({ position: { x: 8, y: 12 } })
  await page.waitForURL('**/courses/c0')
  assert.deepEqual(errors, [])
}

test('dashboard layout, navigation and independent card controls', async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN })
  t.after(() => browser.close())
  for (const [width, height] of [[375, 812], [768, 1024], [1440, 900]]) {
    for (const theme of ['light', 'dark']) {
      await t.test(width + 'px ' + theme, async t => {
        const page = await browser.newPage({ viewport: { width, height } })
        t.after(() => page.close())
        page.setDefaultTimeout(3000)
        await checkDashboard(page, width, theme)
      })
    }
  }
})
