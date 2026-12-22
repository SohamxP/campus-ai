// Bound each event, including a final unterminated line. Decode across UTF-8 chunk boundaries.
export async function readSse(body, onEvent, signal) {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let buffer = ''
  let kind = ''
  let data = []
  let size = 0
  const cancel = () => reader.cancel().catch(() => {})
  signal?.addEventListener('abort', cancel, { once: true })
  try {
    signal?.throwIfAborted()
    while (true) {
      const { value, done } = await reader.read()
      signal?.throwIfAborted()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let index
      while ((index = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, index).replace(/\r$/, '')
        buffer = buffer.slice(index + 1)
        size += line.length + 1
        if (size > 524288) throw new Error('Stream frame too large.')
        if (!line) {
          if (data.length) onEvent(kind || 'message', JSON.parse(data.join('\n')))
          else if (kind) throw new Error('Missing stream data.')
          signal?.throwIfAborted()
          kind = ''
          data = []
          size = 0
        } else if (line.startsWith('event:')) kind = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
      }
      if (size + buffer.length > 524288) throw new Error('Stream frame too large.')
    }
    buffer += decoder.decode()
    if (buffer.trim() || kind || data.length) throw new Error('Incomplete stream frame.')
  } finally {
    signal?.removeEventListener('abort', cancel)
    await cancel()
    reader.releaseLock()
  }
}
