// Feature 13f: how one activity feed item reads, e.g.
//   "Nafisa edited main.py"
//   "You renamed helper.py to utils.py"

const LANGUAGE_NAMES = {
  python: 'Python',
  javascript: 'JavaScript',
  typescript: 'TypeScript',
  java: 'Java',
}

export const languageName = (id) => LANGUAGE_NAMES[id] ?? id ?? 'another language'

// -> { who, action, result, tone }; the list shows "<who> <action> · <result>"
export function describeActivity(item) {
  const who = item.user?.isYou ? 'You' : item.user?.name || 'Someone'
  const detail = item.detail ?? {}
  switch (item.kind) {
    case 'edited':
      return { who, action: `edited ${detail.file || 'a file'}`, result: '', tone: 'neutral' }
    case 'file_created':
      return { who, action: `added the file ${detail.file || ''}`.trim(), result: '', tone: 'ok' }
    case 'file_renamed':
      return { who, action: `renamed ${detail.from || 'a file'} to ${detail.to || 'a new name'}`, result: '', tone: 'neutral' }
    case 'file_deleted':
      return { who, action: `deleted the file ${detail.file || ''}`.trim(), result: '', tone: 'error' }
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
