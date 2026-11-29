export const MAX_CODE_CHARS = 50_000
export const MAX_CODE_BYTES = 50_000
export const MAX_LINE_COUNT = 5_000
export const MAX_OUTPUT_BYTES = 65_536

const ALLOWED_LANGUAGES = new Set(['python', 'javascript', 'typescript', 'java'])
const SAFE_FILENAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/
// eslint-disable-next-line no-control-regex
const ANSI_ESCAPE_RE = /\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~]|\][^\x07\x1B]*(?:\x07|\x1B\\))/g

const CLIENT_BLOCK_PATTERNS = [
  {
    code: 'NULL_BYTE',
    // eslint-disable-next-line no-control-regex
    regex: /\x00/,
    message: 'Null bytes are not permitted in source code.',
  },
  {
    code: 'FORK_BOMB',
    regex: /:\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:/,
    message: 'Fork-bomb pattern detected and blocked before submission.',
  },
  {
    code: 'REVERSE_SHELL',
    regex: /(\/dev\/(tcp|udp)\/|\b(nc|ncat|netcat)\b[^\n]{0,80}\s+-e\b|\bmkfifo\b)/i,
    message: 'Reverse-shell / named-pipe pattern is not allowed.',
  },
  {
    code: 'REMOTE_PIPE_EXEC',
    regex: /\b(curl|wget)\b[^\n]{0,120}\|\s*(sh|bash|zsh|dash|python|node)\b/i,
    message: 'Piping remote downloads into a shell is blocked.',
  },
]

export function getUtf8ByteLength(text = '') {
  return new TextEncoder().encode(text).length
}

export function formatByteSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`
  const kb = bytes / 1024
  return `${kb.toFixed(kb >= 10 ? 0 : 1)} KB`
}

export function sanitizeOutputText(text = '') {
  const withoutAnsi = String(text).replace(ANSI_ESCAPE_RE, '')
  let cleaned = ''
  for (let i = 0; i < withoutAnsi.length; i += 1) {
    const code = withoutAnsi.charCodeAt(i)
    if (code === 9 || code === 10 || code === 13 || code >= 32) {
      cleaned += withoutAnsi[i]
    }
  }
  return cleaned
}

export function validateCodeClientSide(sourceCode, language, filename = null) {
  const code = typeof sourceCode === 'string' ? sourceCode : ''
  const chars = code.length
  const bytes = getUtf8ByteLength(code)
  const lines = code ? code.split('\n').length : 0
  const issues = []

  if (!code.trim()) {
    issues.push({
      code: 'EMPTY_CODE',
      message: 'Please enter some code before running.',
    })
  }

  if (!ALLOWED_LANGUAGES.has(String(language || '').toLowerCase())) {
    issues.push({
      code: 'UNSUPPORTED_LANGUAGE',
      message: `Unsupported language "${language}".`,
    })
  }

  if (filename && !SAFE_FILENAME_RE.test(filename)) {
    issues.push({
      code: 'UNSAFE_FILENAME',
      message: 'Filename contains disallowed path or shell characters.',
    })
  }

  if (chars > MAX_CODE_CHARS) {
    issues.push({
      code: 'CODE_CHAR_LIMIT_EXCEEDED',
      message: `Code exceeds ${MAX_CODE_CHARS.toLocaleString()} characters (${chars.toLocaleString()} submitted).`,
    })
  } else if (bytes > MAX_CODE_BYTES) {
    issues.push({
      code: 'CODE_BYTE_LIMIT_EXCEEDED',
      message: `Code exceeds ${formatByteSize(MAX_CODE_BYTES)} byte limit (${formatByteSize(bytes)} submitted).`,
    })
  }

  if (lines > MAX_LINE_COUNT) {
    issues.push({
      code: 'CODE_LINE_LIMIT_EXCEEDED',
      message: `Code exceeds ${MAX_LINE_COUNT.toLocaleString()} lines (${lines.toLocaleString()} lines).`,
    })
  }

  for (const rule of CLIENT_BLOCK_PATTERNS) {
    if (rule.regex.test(code)) {
      issues.push({ code: rule.code, message: rule.message })
    }
  }

  return {
    valid: issues.length === 0,
    chars,
    bytes,
    lines,
    issues,
  }
}

function parseRateHeaders(headers) {
  const limit = Number(headers.get('X-RateLimit-Limit'))
  const remaining = Number(headers.get('X-RateLimit-Remaining'))
  const reset = Number(headers.get('X-RateLimit-Reset'))
  const retryAfter = Number(headers.get('Retry-After'))
  return {
    limit: Number.isFinite(limit) ? limit : null,
    remaining: Number.isFinite(remaining) ? remaining : null,
    resetSeconds: Number.isFinite(reset) ? reset : null,
    retryAfter: Number.isFinite(retryAfter) ? retryAfter : null,
  }
}

async function securityFetch(path, options = {}) {
  const res = await fetch(`/api/security${path}`, {
    method: options.method || 'GET',
    credentials: 'include',
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })

  const data = res.status === 204 ? null : await res.json().catch(() => null)
  const rateHeaders = parseRateHeaders(res.headers)

  if (!res.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail)
      ? detail.map((d) => d.msg).join(', ')
      : detail || 'Security check failed'
    const error = new Error(message)
    error.status = res.status
    error.rateHeaders = rateHeaders
    throw error
  }

  return { data, rateHeaders }
}

export async function getRateLimitStatus() {
  const { data } = await securityFetch('/rate-limit')
  return data
}

export async function validateCodeRemote({ language, sourceCode, filename = null, stdin = '' }) {
  const { data } = await securityFetch('/validate', {
    method: 'POST',
    body: { language, sourceCode, filename, stdin },
  })
  return data
}

export async function executeProtectedCode({ language, sourceCode, filename = null, stdin = '' }) {
  const { data } = await securityFetch('/execute', {
    method: 'POST',
    body: { language, sourceCode, filename, stdin },
  })
  return data
}
