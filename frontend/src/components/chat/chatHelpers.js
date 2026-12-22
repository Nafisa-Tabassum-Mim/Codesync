export const MAX_CHAT_CHARS = 1000
export const CHAT_COUNTER_THRESHOLD = 800
const GROUP_WINDOW_MS = 5 * 60 * 1000

const AVATAR_STYLES = [
  'bg-orange-400/20 text-orange-200 ring-orange-400/30',
  'bg-sky-400/20 text-sky-200 ring-sky-400/30',
  'bg-emerald-400/20 text-emerald-200 ring-emerald-400/30',
  'bg-violet-400/20 text-violet-200 ring-violet-400/30',
  'bg-amber-400/20 text-amber-200 ring-amber-400/30',
  'bg-rose-400/20 text-rose-200 ring-rose-400/30',
  'bg-teal-400/20 text-teal-200 ring-teal-400/30',
  'bg-indigo-400/20 text-indigo-200 ring-indigo-400/30',
]

export function avatarStyleFor(userId, name = '') {
  if (typeof userId === 'number' && Number.isFinite(userId)) {
    return AVATAR_STYLES[Math.abs(userId) % AVATAR_STYLES.length]
  }
  let hash = 0
  for (const ch of String(name)) hash = (hash * 31 + ch.charCodeAt(0)) | 0
  return AVATAR_STYLES[Math.abs(hash) % AVATAR_STYLES.length]
}

export function getInitials(name = '?') {
  const parts = String(name).trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function formatMessageTime(iso) {
  try {
    const date = new Date(iso)
    if (Number.isNaN(date.getTime())) return ''
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  } catch {
    return ''
  }
}

export function formatDateKey(iso) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return 'unknown'
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

export function formatDateLabel(iso, now = new Date()) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const dayKey = formatDateKey(iso)
  const todayKey = formatDateKey(now.toISOString())
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (dayKey === todayKey) return 'Today'
  if (dayKey === formatDateKey(yesterday.toISOString())) return 'Yesterday'
  return date.toLocaleDateString([], {
    month: 'short',
    day: 'numeric',
    ...(date.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}),
  })
}

export function isSameSender(a, b) {
  if (!a || !b) return false
  if (a.user_id != null && b.user_id != null) return a.user_id === b.user_id
  return a.user_name === b.user_name
}

export function shouldGroupWithPrevious(prev, curr) {
  if (!prev || !curr) return false
  if (!isSameSender(prev, curr)) return false
  if (formatDateKey(prev.created_at) !== formatDateKey(curr.created_at)) return false
  const prevMs = new Date(prev.created_at).getTime()
  const currMs = new Date(curr.created_at).getTime()
  if (Number.isNaN(prevMs) || Number.isNaN(currMs)) return false
  return currMs - prevMs <= GROUP_WINDOW_MS
}

export function reconcileMessage(list, savedMsg, clientId = null) {
  const filtered = list.filter((m) => {
    if (m.id === savedMsg.id) return false
    if (clientId && m.clientId === clientId) return false
    return true
  })
  const next = [...filtered, { ...savedMsg, status: 'sent' }]
  return sortMessages(next)
}

export function mergeServerMessages(existing, incoming) {
  const byId = new Map()
  const pending = []

  for (const m of existing) {
    if (m.status === 'pending' || m.status === 'failed') {
      pending.push(m)
    } else if (m.id != null) {
      byId.set(m.id, m)
    }
  }
  for (const m of incoming) {
    if (m.id != null) {
      byId.set(m.id, { ...m, status: 'sent' })
    }
  }

  return sortMessages([...byId.values(), ...pending])
}

export function sortMessages(messages) {
  return [...messages].sort((a, b) => {
    const ta = new Date(a.created_at).getTime()
    const tb = new Date(b.created_at).getTime()
    if (!Number.isNaN(ta) && !Number.isNaN(tb) && ta !== tb) return ta - tb
    const aNum = typeof a.id === 'number'
    const bNum = typeof b.id === 'number'
    if (aNum && bNum) return a.id - b.id
    if (aNum !== bNum) return aNum ? -1 : 1
    return 0
  })
}
