// Feature 26: Explain this error. Small helpers kept out of the component so
// they can be tested on their own.

export const AI_MAX_CODE_CHARS = 12_000 // ai_explain_service.MAX_CODE_CHARS
const MAX_OUTPUT_CHARS = 20_000 // schemas/ai.py ExplainRequest.output

// The button shows under a finished run that failed (an error or a limit).
export function canExplain(result, isActive) {
  if (isActive || !result?.isError) return false
  return Boolean((result.text ?? '').trim() || (result.message ?? '').trim())
}

// What the AI is told the run printed: the limit message (Feature 11) and the
// output. Long output keeps its end, where the error usually is.
export function outputForAi(result) {
  const parts = [result?.message, result?.text].filter((part) => part && part.trim())
  const text = parts.join('\n')
  return text.length > MAX_OUTPUT_CHARS ? text.slice(-MAX_OUTPUT_CHARS) : text
}

// Splits the answer into text and ``` code blocks, so code is shown in a box.
// Everything is shown as plain text (never as HTML).
export function splitAnswer(answer) {
  const pieces = []
  const pattern = /```[^\n`]*\n?([\s\S]*?)(?:```|$)/g
  let last = 0
  for (const match of (answer ?? '').matchAll(pattern)) {
    const before = answer.slice(last, match.index).trim()
    if (before) pieces.push({ type: 'text', value: before })
    const code = match[1].replace(/\n+$/, '')
    if (code.trim()) pieces.push({ type: 'code', value: code })
    last = match.index + match[0].length
  }
  const rest = (answer ?? '').slice(last).trim()
  if (rest) pieces.push({ type: 'text', value: rest })
  return pieces
}

// Inside a text piece: **bold** and `code` become their own pieces. The
// component shows them with <strong> and <code>, still as text, never as HTML.
export function inlinePieces(text) {
  const pieces = []
  const pattern = /\*\*(.+?)\*\*|`([^`\n]+)`/g
  let last = 0
  for (const match of (text ?? '').matchAll(pattern)) {
    if (match.index > last) pieces.push({ type: 'text', value: text.slice(last, match.index) })
    pieces.push(match[1] !== undefined ? { type: 'bold', value: match[1] } : { type: 'code', value: match[2] })
    last = match.index + match[0].length
  }
  if (last < (text ?? '').length) pieces.push({ type: 'text', value: text.slice(last) })
  return pieces
}

// The AI limit's 429 answer as {until, daily, message}, or null for any other error.
export function readAiLimit(error, now = Date.now()) {
  const detail = error?.response?.data?.detail
  if (error?.response?.status !== 429 || !detail || typeof detail !== 'object') return null
  const seconds = Math.max(1, Number(detail.retryAfter) || 60)
  return {
    until: now + seconds * 1000,
    daily: detail.reason === 'ai_daily',
    message: detail.message ?? 'AI help is busy. Please wait a moment.',
  }
}

export function aiErrorText(error) {
  if (error?.response?.status === 401) return 'Please log in to use AI help'
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (detail?.message) return detail.message
  if (!error?.response) return 'Could not reach the server. Check your connection.'
  return 'AI help is unavailable right now. Please try again later.'
}
