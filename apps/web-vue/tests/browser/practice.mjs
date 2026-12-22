// Use the /fixture Vite build from the migration backlog. All requests are intercepted.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import path from 'node:path'
import { test } from 'node:test'
const { chromium } = createRequire(import.meta.url)('playwright')

const origin = 'http://127.0.0.1:4317'
const course = { id: 'systems', name: 'Operating Systems', user_id: 'student', code: 'CSE 3320' }
const pdf = { id: 'doc', course_id: course.id, status: 'ready', filename: 'Virtual memory.pdf', page_count: 16 }
const card = {
  id: 'f1', front: 'What is a page fault?', topic: 'Virtual memory', source_page: 7,
  back: 'A trap raised when a process accesses a page missing from physical memory.', version: 3, due_at: null,
}
const cards = [card, { ...card, id: 'f2', front: 'What does a TLB cache?', back: 'Recent address translations.' }]
const question = {
  id: 'q1', topic: card.topic, source_page: 8, question: 'Which policy evicts the page that has gone unused the longest?',
  options: ['First in, first out', 'Least recently used', 'Random replacement', 'Most recently used'],
}
const adaptiveQuestions = [
  question,
  ...[
    ['What maps a virtual page to a physical frame?', 'Page table'],
    ['What caches recent address translations?', 'TLB'],
    ['What loads pages only when accessed?', 'Demand paging'],
    ['Which policy gives each process a time slice?', 'Round robin'],
  ].map(([prompt, correct], i) => ({
    ...question, question: prompt, id: 'adaptive-' + i, topic: i === 3 ? 'Scheduling' : card.topic,
    options: [correct, 'Semaphore', 'System clock', 'File descriptor'],
  })),
]
const focus = [{ topic: card.topic, count: 4, difficulty: 'fundamentals' }]
const mastery = [
  { topic: card.topic, correct: 3, attempts: 6, mastery_score: 0.5 },
  { topic: 'Scheduling', correct: 4, attempts: 4, mastery_score: 1 },
  { topic: 'Synchronization', correct: 1, attempts: 2, mastery_score: 0.5 },
]
const topics = [
  { topic: card.topic, distinct_questions: 5, estimated_mastery: 0.46, level: 'needs_practice', review_due: true },
  { topic: 'Scheduling', distinct_questions: 4, estimated_mastery: 0.83, level: 'strong', review_due: false, review_in_days: 6 },
  { topic: 'Synchronization', distinct_questions: 2, level: 'insufficient_evidence' },
]

async function exercise(page, width, theme) {
  const errors = []
  const ratings = []
  const submissions = []
  let failPlan = true
  let failDeck = true
  let personalized = true
  let empty = false
  let reviewed = false
  let hold = Promise.withResolvers()
  let waitingFor = '/flashcards'
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(theme => {
    localStorage.theme = theme
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      user: { id: 'student', email: 'student@example.invalid' }, access_token: 'fixture',
      refresh_token: 'fixture', token_type: 'bearer', expires_at: Date.now() / 1000 + 3600,
    }))
  }, theme)
  await page.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== origin) {
      errors.push(url.origin)
      return route.abort()
    }
    if (!url.pathname.startsWith('/fixture/')) {
      const filename = request.isNavigationRequest() ? 'index.html' : url.pathname
      return route.fulfill({ path: path.join(process.env.STUDY_DIST || 'dist', filename) })
    }
    const reply = json => route.fulfill({ json })
    const fail = (detail, status = 503) => route.fulfill({ status, json: { detail } })
    if (request.headers().authorization !== 'Bearer fixture') return fail('Session changed', 403)
    const endpoint = url.pathname.replace(/^\/fixture(\/courses\/systems)?/, '')
    if (endpoint === waitingFor) await hold.promise
    if (endpoint.startsWith('/quiz/adaptive-')) {
      const item = adaptiveQuestions.find(q => endpoint === '/quiz/' + q.id + '/answer')
      assert.equal(request.postDataJSON().selected_answer, item.options[0])
      return reply({ is_correct: true, correct_answer: item.options[0], explanation: 'Correct choice.', topic: item.topic })
    }
    switch (endpoint) {
      case '/workspace': return reply({ course, documents: [pdf] })
      case '/query/courses/systems/conversations': return reply({ conversations: [] })
      case '/flashcards':
        if (failDeck) return fail('Deck temporarily unavailable.')
        return reply({ flashcards: empty ? [] : cards })
      case '/flashcards/generate':
        assert.deepEqual(request.postDataJSON(), { count: 5 })
        return reply({ flashcards: cards })
      case '/flashcards/due':
        return reply({ cards: reviewed || empty ? [] : [card], due_count: reviewed || empty ? 0 : 1 })
      case '/flashcards/f1/review':
        ratings.push(request.postDataJSON())
        if (ratings.length === 1) return route.abort()
        reviewed = true
        return reply({ due_at: '2027-01-15T12:00:00Z', interval_minutes: 1440, version: 4, last_rating: 'good' })
      case '/quiz': return reply({ questions: empty ? [] : [question] })
      case '/quiz/adaptive':
        assert.deepEqual(request.postDataJSON(), { count: 5 })
        return reply({ questions: adaptiveQuestions, plan: personalized ? { focus, general_count: 1 } : { focus: [], general_count: 5 }, personalized })
      case '/quiz/generate':
        assert.deepEqual(request.postDataJSON(), { count: 5 })
        return reply({ questions: [{ ...question, id: 'q2', question: 'Standard practice question' }] })
      case '/quiz/q2/answer': return route.abort()
      case '/quiz/q1/answer':
        submissions.push(request.postDataJSON())
        if (submissions.length === 1) return fail('Try again shortly.', 429)
        return reply({ is_correct: false, correct_answer: question.options[1], explanation: 'LRU uses the time of the last access.', topic: card.topic })
      case '/mastery': return reply({ mastery: empty ? [] : mastery })
      case '/study-plan':
        if (failPlan) return fail('Recommendations temporarily unavailable.')
        return reply({ topics: empty ? [] : topics, next_quiz: { focus: empty ? [] : focus, general_count: empty ? 5 : 1 } })
      default:
        errors.push(endpoint)
        return route.abort()
    }
  })

  const button = name => page.getByRole('button', { name, exact: true })
  const tab = name => page.getByRole('radio', { name, exact: true })
  const text = value => page.getByText(value, { exact: typeof value === 'string' }).first().waitFor()
  const capture = async name => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll('.practice')].every(el => el.scrollWidth <= el.clientWidth)))
    if (process.env.STUDY_SHOTS) await page.screenshot({
      path: path.join(process.env.STUDY_SHOTS, width + '-' + theme + '-' + name + '.png'), animations: 'disabled',
    })
  }
  const doubleSubmit = el => el.evaluate(button => { button.click(); button.click() })
  await page.goto(origin + '/courses/systems')
  await text('What would you like to understand?')
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), theme)
  await tab('Flashcards').click()
  await text('Loading flashcards…')
  await capture('cards-loading')
  hold.resolve()
  await text('Deck temporarily unavailable.')
  await capture('cards-error')
  failDeck = false
  await button('Reload cards').click()
  await text(card.front)
  await capture('front')
  await page.locator('.card').press('Space')
  await text(card.back)
  await capture('back')
  await page.keyboard.press('ArrowRight')
  await text(cards[1].front)
  await button('Finish').click()
  await text('Deck complete')
  await button('Browse again').click()
  await tab('Review · 1 due').click()
  await page.locator('.card').click()
  await capture('rating')
  await page.keyboard.press('3')
  await text('Review not confirmed')
  await doubleSubmit(button('3 · Good'))
  await text('You’re caught up')
  await text(/Next review/)
  assert.equal(ratings.length, 2)
  assert.equal(ratings[0].expected_version, 3)
  assert.equal(ratings[0].rating, 'good')
  assert(ratings[0].request_id)
  assert.deepEqual(ratings[0], ratings[1])
  await capture('reviewed')

  waitingFor = '/quiz'
  hold = Promise.withResolvers()
  await tab('Quiz').click()
  await text('Loading quiz…')
  await capture('quiz-loading')
  hold.resolve()
  await text(question.question)
  await button('Adaptive quiz').click()
  await text('Personalized practice')
  await page.getByText(question.options[0], { exact: true }).click()
  await capture('quiz')
  await doubleSubmit(button('Check answer'))
  await text('Try again shortly.')
  await capture('quiz-error')
  await doubleSubmit(button('Check answer'))
  await text('Incorrect')
  await text('LRU uses the time of the last access.')
  assert.deepEqual(submissions, Array(2).fill({ selected_answer: question.options[0] }))
  await capture('feedback')
  await tab('Flashcards').click()
  await tab('Quiz').click()
  for (const item of adaptiveQuestions.slice(1)) {
    await button('Next question').click()
    await text(item.question)
    await page.getByText(item.options[0], { exact: true }).click()
    await button('Check answer').click()
    await text('Correct')
  }
  await button('View results').click()
  await text('4 of 5 correct')
  await text('Review missed topics · Virtual memory')
  await capture('results')
  personalized = false
  await button('Adaptive quiz').click()
  await text('General practice')
  await button('Generate 5').click()
  await text('Standard practice question')
  await page.getByText(question.options[0], { exact: true }).click()
  await button('Check answer').click()
  await text(/Grade unconfirmed/)
  assert.equal(await button('Check answer').count(), 0)

  waitingFor = '/mastery'
  hold = Promise.withResolvers()
  await tab('Progress').click()
  await text('Loading progress…')
  await capture('progress-loading')
  hold.resolve()
  await text('Some progress data is unavailable')
  await text('67%')
  await capture('progress-error')
  failPlan = false
  await button('Refresh').click()
  await text('46% estimate')
  await text('Quiz accuracy · 8/12 correct')
  await text('Review due')
  await text('More evidence needed')
  await capture('progress')
  await page.getByText('Review in 6d').scrollIntoViewIfNeeded()
  await capture('schedule')

  empty = true
  await page.reload()
  await text('What would you like to understand?')
  await tab('Progress').click()
  await text(/Answer a quiz question/)
  await capture('progress-empty')
  await tab('Quiz').click()
  await text('No questions yet')
  await capture('quiz-empty')
  await tab('Flashcards').click()
  await text('No flashcards yet')
  await capture('cards-empty')
  await button('Generate 5').click()
  await text(card.front)

  waitingFor = '/mastery'
  hold = Promise.withResolvers()
  await tab('Progress').click()
  await text('Loading progress…')
  await page.evaluate(() => {
    const channel = new BroadcastChannel('sb-127-auth-token')
    channel.postMessage({ event: 'SIGNED_IN', session: { user: { id: 'other' }, access_token: 'other' } })
    channel.close()
  })
  await text('Could not open course')
  hold.resolve()
  assert.equal(await page.locator('.practice').count(), 0)
  assert.deepEqual(errors, [])
}

test('practice modes with synthetic course data', async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN })
  t.after(() => browser.close())
  for (const [width, height] of [[375, 812], [768, 1024], [1440, 900]]) {
    for (const theme of ['light', 'dark']) {
      await t.test(width + 'px ' + theme, { timeout: 25000 }, async t => {
        const page = await browser.newPage({ viewport: { width, height } })
        t.after(() => page.close())
        page.setDefaultTimeout(3000)
        await exercise(page, width, theme)
      })
    }
  }
})
