// Feature 13a: the Run limits, as the backend applies them.

export const MAX_CODE_CHARS = 50_000 // execution_service.MAX_CODE
export const SIZE_WARNING_CHARS = 40_000 // show the counter from here on

// Characters the way the server counts them (Python len): an emoji is 1, not 2.
export function countChars(text) {
  return Array.from(text ?? '').length
}

export function codeTooLargeMessage(chars) {
  return `Code too large: ${chars.toLocaleString('en-US')} characters (${MAX_CODE_CHARS.toLocaleString('en-US')} maximum)`
}

// The run limit's 429 answer, or null for any other error (the 2-job quota is
// a 429 too, but it has no retryAfter and needs no countdown).
export function readRunLimit(error, now = Date.now()) {
  const detail = error?.response?.data?.detail
  if (error?.response?.status !== 429 || !detail || typeof detail !== 'object') return null
  const seconds = Math.max(1, Number(detail.retryAfter) || 60)
  return {
    until: now + seconds * 1000,
    cooldown: detail.reason === 'cooldown',
    message: detail.message ?? 'Too many runs. Please wait a moment.',
  }
}

export function secondsLeft(limit, now = Date.now()) {
  if (!limit) return 0
  return Math.max(0, Math.ceil((limit.until - now) / 1000))
}

// 45 -> "45s", 105 -> "1:45"
export function formatWait(seconds) {
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`
}

// error text for a toast; the backend sends a string, or {message} for the run limit
export function errorText(error) {
  if (error?.response?.status === 401) return 'Please log in to run code'
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (detail?.message) return detail.message
  return error?.message || 'Unable to run code'
}
