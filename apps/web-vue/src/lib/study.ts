import type { AnswerBlock, ConversationReply, DocumentItem, SavedChat } from './api'

export function validatePdf(files: File[]) {
  if (files.length !== 1) return 'Choose one PDF at a time.'
  const [file] = files
  if (!file.size) return 'The file is empty. Choose another PDF.'
  if (file.type !== 'application/pdf' && (file.type || !/\.pdf$/i.test(file.name))) {
    return 'Only PDF files are supported.'
  }
  return ''
}

export function pendingDocument(doc: DocumentItem) {
  return doc.status === 'processing' || doc.status === 'queued'
}

export function pollDelay(docs: DocumentItem[], attempts: number) {
  if (!docs.some(pendingDocument)) return 0
  return Math.min(2000 * 2 ** Math.floor(attempts / 3), 30000)
}

export function conversationBody(courseId: string, question: string, mode: string, turns: ConversationReply[], saved?: SavedChat) {
  const request = { course_id: courseId, question, limit: 5, mode }
  if (saved) return { ...request, conversation_id: saved.id, expected_revision: saved.revision }
  // Keep the root question and two most recent turns from the current topic.
  let root = turns.length - 1
  while (root > 0 && turns[root].context_mode !== 'standalone') root--
  const thread = turns.slice(Math.max(0, root))
  const recent = thread.length > 3 ? [thread[0], ...thread.slice(-2)] : thread
  const history = recent.map(turn => ({
    question: turn.question.slice(0, 2000), answer: turn.answer.slice(0, 1500), mode: turn.context_mode,
  }))
  return { ...request, history }
}

export function validateReply(reply: ConversationReply, saved?: SavedChat) {
  if (!reply || typeof reply.question !== 'string' || typeof reply.answer !== 'string' || !reply.answer.trim()
    || !Array.isArray(reply.sources) || reply.sources.some(s => !s || typeof s.chunk_id !== 'string'
      || typeof s.document_id !== 'string' || typeof s.filename !== 'string' || !Number.isInteger(s.page_number))
    || (reply.blocks != null && (!Array.isArray(reply.blocks) || reply.blocks.some(b => typeof b?.text !== 'string')))
    || (reply.cited_source_numbers != null && !Array.isArray(reply.cited_source_numbers))) {
    throw new Error('Invalid completed answer.')
  }
  if (saved && (reply.conversation?.id !== saved.id || reply.conversation.revision !== saved.revision + 1)) {
    throw new Error('Saved chat changed. Reload it before continuing.')
  }
  return reply
}

// Older responses may only contain plain Markdown. Keep text as text, including HTML and URLs.
export function answerBlocks(reply: ConversationReply): AnswerBlock[] {
  if (reply.blocks?.length) return reply.blocks
  const blocks: AnswerBlock[] = []
  let code: string[] | null = null
  for (const raw of reply.answer.split(/\r?\n/)) {
    const line = raw.trim()
    if (line.startsWith('```')) {
      if (code) blocks.push({ kind: 'code', text: code.join('\n') })
      code = code ? null : []
    } else if (code) code.push(raw)
    else if (/^general academic background:/i.test(line)) blocks.push({ kind: 'background', text: line.slice(28).trim() })
    else if (/^#{1,6}\s/.test(line)) blocks.push({ kind: 'heading', text: line.replace(/^#+\s+/, '') })
    else if (/^[-*]\s/.test(line)) blocks.push({ kind: 'bullet', text: line.slice(2) })
    else if (line) blocks.push({ kind: 'paragraph', text: line })
  }
  if (code) blocks.push({ kind: 'code', text: code.join('\n') })
  return blocks
}

export function inlineParts(text: string, sourceCount: number) {
  const parts: { text: string; bold?: boolean; code?: boolean; citation?: number }[] = []
  for (const span of text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g)) {
    if (span.length > 1 && span.startsWith('`') && span.endsWith('`')) {
      parts.push({ text: span.slice(1, -1), code: true })
      continue
    }
    const bold = span.length > 4 && span.startsWith('**') && span.endsWith('**')
    const content = bold ? span.slice(2, -2) : span
    for (const token of content.split(/(\[Source \d+\])/g)) {
      if (!token) continue
      const n = Number(/^\[Source (\d+)\]$/.exec(token)?.[1])
      if (n >= 1 && n <= sourceCount) parts.push({ text: token, citation: n })
      else parts.push({ text: token, bold })
    }
  }
  return parts
}
