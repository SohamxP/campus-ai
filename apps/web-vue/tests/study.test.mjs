import test from 'node:test'
import assert from 'node:assert/strict'
import { answerBlocks, conversationBody, inlineParts, pollDelay, validatePdf, validateReply } from '../src/lib/study.ts'
import { readSse } from '../src/lib/stream-events.mjs'

const encode = value => new TextEncoder().encode(value)
function stream(...chunks) {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
}

test('stream parser preserves UTF-8, CRLF and multiple messages per read', async () => {
  const bytes = encode('event: delta\r\ndata: {"text":"Δ"}\r\n\r\nevent: status\ndata: {"stage":"generating"}\n\n')
  const split = bytes.indexOf(0xce) + 1
  const events = []
  await readSse(stream(bytes.slice(0, split), bytes.slice(split)), (...event) => events.push(event))
  assert.deepEqual(events, [['delta', { text: 'Δ' }], ['status', { stage: 'generating' }]])
})

test('broken, incomplete and oversized events fail closed', async () => {
  for (const value of ['event: complete\n\n', 'data: {\n\n', 'data: {}\n', 'x'.repeat(524289)]) {
    await assert.rejects(readSse(stream(encode(value)), () => {}))
  }
  assert.throws(() => validateReply({ question: 'q', answer: 'a', sources: [null] }))
})

test('cancellation releases a pending reader and stops buffered events', async () => {
  const controller = new AbortController()
  let cancelled = false
  const stalled = new ReadableStream({ cancel() { cancelled = true } })
  const pending = readSse(stalled, () => {}, controller.signal)
  controller.abort()
  await assert.rejects(pending, { name: 'AbortError' })
  assert(cancelled && !stalled.locked)
  const next = new AbortController()
  let count = 0
  await assert.rejects(readSse(stream(encode('data: {}\n\ndata: {}\n\n')), () => {
    count++
    next.abort()
  }, next.signal), { name: 'AbortError' })
  assert.equal(count, 1)
})

test('citation chips only reference available passages and leave inline and fenced code literal', () => {
  const parts = inlineParts('**Read [Source 1]** [Source 0] [Source 3] `[Source 2]` <img>', 2)
  assert.deepEqual(parts.filter(p => p.citation).map(p => p.citation), [1])
  assert(parts.some(p => p.code && p.text === '[Source 2]'))
  assert(parts.some(p => p.text.includes('<img>')))
  const blocks = answerBlocks({ answer: '## Title\n- Item\n```js\n[Source 1]\n```\nGeneral academic background: Example' })
  assert.deepEqual(blocks.map(b => b.kind), ['heading', 'bullet', 'code', 'background'])
  assert.equal(blocks.at(-1).text, 'Example')
})

test('temporary context retains topic root, saved requests use only ID and revision', () => {
  const turns = ['old', 'root', 'a', 'b', 'c'].map((question, i) => ({
    question, answer: 'x'.repeat(1600), context_mode: i < 2 ? 'standalone' : 'followup',
  }))
  const body = conversationBody('c', 'next', 'auto', turns)
  assert.deepEqual(body.history.map(t => t.question), ['root', 'b', 'c'])
  assert.equal(body.history[0].answer.length, 1500)
  const saved = { id: 's', revision: 2 }
  assert.deepEqual(conversationBody('c', 'next', 'auto', turns, saved), {
    course_id: 'c', question: 'next', limit: 5, mode: 'auto', conversation_id: 's', expected_revision: 2,
  })
  const reply = { question: 'next', answer: 'text', sources: [], conversation: saved }
  assert.throws(() => validateReply(reply, saved), /Reload/)
  validateReply({ ...reply, conversation: { id: 's', revision: 3 } }, saved)
})

test('PDF validation rejects empty, non-PDF and multi-file drops', () => {
  const pdf = new File(['%PDF-1.7'], 'lecture.pdf', { type: 'application/pdf' })
  assert.equal(validatePdf([pdf]), '')
  assert.equal(validatePdf([new File(['%PDF'], 'lecture.PDF')]), '')
  assert(validatePdf([pdf, pdf]))
  assert(validatePdf([new File([], 'empty.pdf')]))
  assert(validatePdf([new File(['bad'], 'notes.pdf', { type: 'text/plain' })]))
})

test('document polling backs off while pending and ends at terminal states', () => {
  for (const status of ['processing', 'queued']) {
    assert.equal(pollDelay([{ status }], 0), 2000)
    assert.equal(pollDelay([{ status }], 3), 4000)
    assert.equal(pollDelay([{ status }], 100), 30000)
  }
  assert.equal(pollDelay([{ status: 'failed' }, { status: 'ready' }], 0), 0)
  assert.equal(pollDelay([], 0), 0)
})
