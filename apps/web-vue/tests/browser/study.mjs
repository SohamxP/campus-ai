// Local fixture build only. Playwright handles static files and the API except for real streamed HTTP.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import path from 'node:path'
import { test } from 'node:test'
const { chromium } = createRequire(import.meta.url)('playwright')

const course = { id: 'systems', user_id: 'student', name: 'Operating Systems', code: 'CSE 3320' }
const pdf = { id: 'doc', course_id: course.id, filename: 'Virtual memory.pdf', page_count: 16, status: 'ready' }
const source = { chunk_id: 'chunk', document_id: pdf.id, filename: pdf.filename, page_number: 7 }
const answer = {
  question: 'What happens on a page fault?',
  answer: 'A **page fault** occurs when a process accesses a page that is missing from physical memory. [Source 1]\n- The CPU transfers control to the operating system.\n- The OS locates the page, updates the page table and restarts the instruction.',
  context_mode: 'standalone', sources: [source], cited_source_numbers: [1], citation_status: 'references_valid',
}
const sse = (event, data) => 'event: ' + event + '\ndata: ' + JSON.stringify(data) + '\n\n'

async function exercise(page, width, theme, t) {
  const errors = []
  let files = [pdf, { ...pdf, id: 'doc2', filename: 'Process scheduling.pdf', page_count: 12 }]
  let saved
  let workspaceError = false
  let polls = 0
  let uploads = 0
  let excerptRequests = 0
  let finish
  let connectionClosed
  const server = createServer(async (req, res) => {
    if (req.url !== '/fixture/query/conversation/stream' || req.headers.authorization !== 'Bearer fixture') {
      res.writeHead(403).end()
      return
    }
    let body = ''
    for await (const chunk of req) body += chunk
    const input = JSON.parse(body)
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    res.write(sse('status', { stage: 'generating' }))
    res.write(sse('delta', { text: 'A page fault occurs when a process accesses a page that is missing from physical memory.' }))
    connectionClosed = once(res, 'close')
    finish = () => {
      if (input.question === 'Interrupt') return res.end()
      if (input.question === 'Malformed') return res.end('event: complete\ndata: {bad}\n\n')
      const reply = { ...answer, question: input.question }
      if (input.question === 'Markup') reply.answer = '<img src=x onerror=alert(1)> [click](javascript:alert(1))'
      if (input.conversation_id) {
        assert.equal(input.expected_revision, saved.revision)
        assert.equal(input.history, undefined)
        saved = { ...saved, title: input.question, revision: saved.revision + 1 }
        reply.conversation = saved
      }
      res.end(sse('complete', reply))
    }
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(() => {
    server.closeAllConnections()
    server.close()
  })
  const origin = 'http://127.0.0.1:' + server.address().port
  const dist = process.env.STUDY_DIST || 'dist'
  page.on('pageerror', err => errors.push(err.message))
  await page.addInitScript(theme => {
    localStorage.theme = theme
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      user: { id: 'student', email: 'student@example.invalid' }, access_token: 'fixture',
      refresh_token: 'fixture', token_type: 'bearer', expires_at: Date.now() / 1000 + 3600,
    }))
  }, theme)
  await page.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== origin) {
      errors.push(url.origin)
      return route.abort()
    }
    if (!url.pathname.startsWith('/fixture/')) {
      const filename = request.isNavigationRequest() ? 'index.html' : url.pathname
      return route.fulfill({ path: path.join(dist, filename) })
    }
    if (request.headers().authorization !== 'Bearer fixture') return route.fulfill({ status: 403 })
    const endpoint = url.pathname.slice('/fixture'.length)
    if (endpoint === '/query/conversation/stream') return route.continue()
    if (endpoint === '/courses/dashboard/overview') {
      return route.fulfill({ json: { courses: [course], metrics: { systems: { documents: 1, attempts: 0, accuracy: null } } } })
    }
    if (endpoint === '/courses/systems/workspace') {
      if (workspaceError) return route.fulfill({ status: 503, json: { detail: 'Course service unavailable.' } })
      return route.fulfill({ json: { course, documents: files } })
    }
    if (endpoint === '/courses/systems/documents') {
      if (request.method() === 'POST') {
        assert.match(request.headers()['content-type'], /multipart\/form-data/)
        uploads++
        if (uploads === 1) return route.fulfill({ status: 400, json: { detail: 'Unreadable PDF.' } })
        files = [pdf]
        return route.fulfill({ json: { document_id: pdf.id, course_id: course.id, status: 'processing' } })
      }
      polls++
      return route.fulfill({ json: { documents: files } })
    }
    if (endpoint === '/documents/doc' && request.method() === 'DELETE') {
      files = []
      return route.fulfill({ json: { deleted: true } })
    }
    if (endpoint === '/query/courses/systems/conversations') {
      if (request.method() === 'POST') {
        saved = { id: 'saved', title: 'New conversation', revision: 0 }
        return route.fulfill({ json: saved })
      }
      return route.fulfill({ json: { conversations: saved ? [saved] : [] } })
    }
    if (endpoint === '/query/courses/systems/conversations/saved') {
      if (request.method() === 'DELETE') {
        saved = undefined
        return route.fulfill({ json: { deleted: true } })
      }
      return route.fulfill({ json: { ...saved, turns: [answer] } })
    }
    if (endpoint === '/query/courses/systems/sources/chunk') {
      excerptRequests++
      if (excerptRequests === 1) return route.abort()
      return route.fulfill({ json: { ...source, excerpt: 'A page fault transfers control to the operating system. The handler loads the requested page and updates the page table before resuming execution.' } })
    }
    errors.push(endpoint)
    return route.abort()
  })
  const button = name => page.getByRole('button', { name, exact: typeof name === 'string' })
  const question = page.getByRole('textbox', { name: 'Question', exact: true })
  const capture = async state => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    if (process.env.STUDY_SHOTS) {
      await page.screenshot({ path: path.join(process.env.STUDY_SHOTS, width + '-' + theme + '-' + state + '.png'), animations: 'disabled' })
    }
  }
  async function start(text) {
    await question.fill(text)
    await button('Send').click()
    await page.getByText('A page fault occurs when a process accesses a page that is missing from physical memory.', { exact: true }).waitFor()
  }
  await page.goto(origin + '/courses/systems')
  await page.getByText('What would you like to understand?').waitFor()
  await page.evaluate(() => document.fonts.ready)
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), theme)
  await start(answer.question)
  await capture('streaming')
  finish()
  await button('Inspect source 1').waitFor()
  assert(await page.locator('form textarea').evaluate(el => el.getBoundingClientRect().bottom < innerHeight))
  if (width === 1440) await page.locator('.sidebar').getByText('Operating Systems').waitFor()
  await capture('populated')
  await button('Inspect source 1').click()
  await page.getByText('Virtual memory.pdf · Page 7').waitFor()
  await button('Retry').click()
  await page.locator('blockquote').waitFor()
  await capture('citation')
  await page.keyboard.press('Escape')
  await start('Interrupt')
  finish()
  await page.getByText(/interrupted before completion/).waitFor()
  await capture('interrupted')
  assert.equal(await question.inputValue(), 'Interrupt')
  await start('Cancel')
  await button('Stop').click()
  await page.getByText('Generation stopped.').waitFor()
  await connectionClosed
  await start('Malformed')
  finish()
  await page.getByText(/invalid event/).waitFor()
  await start('Markup')
  finish()
  await page.getByText(/<img src=x/).waitFor()
  assert.equal(await page.locator('.answer img, .answer a').count(), 0)
  await button('History').click()
  await button('Start saved chat').click()
  assert.equal(saved, undefined)
  await button('Continue').click()
  await page.getByText('New conversation', { exact: true }).waitFor()
  await start(answer.question)
  finish()
  await page.getByText('Saved · 1/50 turns').waitFor()
  await start('Cancel saved')
  await button('Stop').click()
  await connectionClosed
  await button('Reload saved chat').waitFor()
  assert(await question.isDisabled())
  await button('Reload saved chat').click()
  await button('Reload saved chat').waitFor({ state: 'hidden' })
  await button('New temporary chat').click()
  await page.getByText('Temporary chat', { exact: true }).waitFor()
  await page.reload()
  await button('History').click()
  await button(/^What happens on a page fault/).waitFor()
  await capture('history')
  await button(/^What happens on a page fault/).click()
  await button('Inspect source 1').waitFor()
  await button('History').click()
  await button('Delete ' + answer.question).click()
  await button('Delete chat').click()
  await page.getByText('Temporary chat', { exact: true }).waitFor()
  assert.equal(saved, undefined)

  files = []
  await page.reload()
  await button('Add a PDF').waitFor()
  await capture('empty')
  await button('Add a PDF').click()
  await page.locator('input[type=file]').setInputFiles({ name: 'bad.txt', mimeType: 'text/plain', buffer: Buffer.from('x') })
  await page.getByText('Only PDF files are supported.').waitFor()
  await page.locator('.drop').evaluate(el => {
    const dataTransfer = new DataTransfer()
    dataTransfer.items.add(new File(['%PDF-1.7'], 'Virtual memory.pdf', { type: 'application/pdf' }))
    el.dispatchEvent(new DragEvent('drop', { dataTransfer, bubbles: true }))
  })
  await button('Upload PDF').click()
  await page.getByText('Unreadable PDF.').waitFor()
  await button('Upload PDF').click()
  await page.getByText('Processing', { exact: true }).waitFor()
  await capture('upload')
  await page.getByText('Ready', { exact: true }).waitFor({ timeout: 6000 })
  assert.equal(polls, 1)
  files = [{ ...pdf, status: 'failed' }]
  await button('Refresh files').click()
  await page.getByText(/Processing failed/).waitFor()
  await capture('failed')
  await button('Delete Virtual memory.pdf').click()
  await button('Delete document').click()
  await page.locator('.file-row').waitFor({ state: 'detached' })
  workspaceError = true
  await page.reload()
  await button('Try again').waitFor()
  await capture('error')
  workspaceError = false
  files = [pdf]
  await button('Try again').click()
  await start('Navigate away')
  await button('Back to courses').click()
  await connectionClosed
  await page.waitForURL(origin + '/')
  await page.getByRole('button', { name: 'Open Operating Systems', exact: true }).click()
  await page.getByText('What would you like to understand?').waitFor()
  await start('Change account')
  await page.evaluate(() => {
    const channel = new BroadcastChannel('sb-127-auth-token')
    channel.postMessage({ event: 'SIGNED_IN', session: { user: { id: 'other' }, access_token: 'other' } })
    channel.close()
  })
  await page.getByText('Could not open course').waitFor()
  await connectionClosed
  assert.equal(await page.getByText('Operating Systems', { exact: true }).count(), 0)
  assert.equal(await page.locator('.turn').count(), 0)
  assert.deepEqual(errors, [])
}

test('synthetic study workspace', { timeout: 120000 }, async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN })
  t.after(() => browser.close())
  for (const [width, height] of [[375, 812], [768, 1024], [1440, 900]]) {
    for (const theme of ['light', 'dark']) {
      await t.test(width + 'px ' + theme, { timeout: 20000 }, async t => {
        const page = await browser.newPage({ viewport: { width, height } })
        t.after(() => page.close())
        page.setDefaultTimeout(3500)
        await exercise(page, width, theme, t)
      })
    }
  }
})
