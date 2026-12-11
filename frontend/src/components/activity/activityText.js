// Feature 13f: how one activity feed item reads, e.g.
//   "Nafisa ran main.py · finished"
//   "You changed the language from Python to Java"

const LANGUAGE_NAMES = {
  python: 'Python',
  javascript: 'JavaScript',
  typescript: 'TypeScript',
  java: 'Java',
}

const LIMIT_VERDICTS = new Set([
  'time_limit',
  'cpu_time_limit',
  'memory_limit',
  'process_limit',
  'output_limit',
])

export const languageName = (id) => LANGUAGE_NAMES[id] ?? id ?? 'another language'

// how a run ended -> short text and a tone for its colour
function runResult(detail) {
  const verdict = detail.verdict
  if (verdict === 'ok') return { result: 'finished', tone: 'ok' }
  if (verdict === 'runtime_error') return { result: 'ended with an error', tone: 'error' }
  if (LIMIT_VERDICTS.has(verdict)) {
    return { result: detail.message || 'stopped at a limit', tone: 'warn' }
  }
  if (verdict === 'cancelled') return { result: 'was stopped', tone: 'neutral' }
  if (verdict === 'system_error') return { result: 'could not run', tone: 'error' }
  return { result: '', tone: 'neutral' }
}

// -> { who, action, result, tone }; the list shows "<who> <action> · <result>"
export function describeActivity(item) {
  const who = item.user?.isYou ? 'You' : item.user?.name || 'Someone'
  const detail = item.detail ?? {}
  switch (item.kind) {
    case 'run':
      return { who, action: `ran ${detail.file || 'the code'}`, ...runResult(detail) }
    case 'language':
      return {
        who,
        action: `changed the language from ${languageName(detail.from)} to ${languageName(detail.to)}`,
        result: '',
        tone: 'neutral',
      }
    case 'version_saved':
      return { who, action: `saved version #${detail.version ?? '?'}`, result: '', tone: 'neutral' }
    case 'version_restored':
      return { who, action: `restored version #${detail.version ?? '?'}`, result: '', tone: 'warn' }
    case 'joined':
      return { who, action: 'joined the room', result: '', tone: 'neutral' }
    case 'created':
      return { who, action: 'created the room', result: '', tone: 'neutral' }
    default:
      return { who, action: 'did something', result: '', tone: 'neutral' }
  }
}

// "just now", "5m ago", "3h ago", "2d ago", then the date
export function timeAgo(iso, now = Date.now()) {
  const seconds = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  return new Date(iso).toLocaleDateString()
}
