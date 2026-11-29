import { request } from './apiClient'

const VALID_SLUG_RE = /^[A-Za-z0-9_-]{4,64}$/

export const SHARED_LANGUAGES = ['all', 'python', 'javascript', 'typescript', 'java']

export const LANG_BADGE_STYLES = {
  python: 'bg-sky-500/20 text-sky-300',
  javascript: 'bg-yellow-400/20 text-yellow-300',
  typescript: 'bg-blue-500/20 text-blue-300',
  java: 'bg-red-500/20 text-red-300',
}

export function extractSlugFromInviteInput(rawInput = '') {
  const raw = String(rawInput).trim()
  if (!raw) return null

  let slug
  if (raw.includes('://')) {
    try {
      const parsed = new URL(raw)
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null
      const parts = parsed.pathname.split('/').filter(Boolean)
      if (parts.length >= 2 && parts[parts.length - 2] === 'room') {
        slug = parts[parts.length - 1]
      } else {
        return null
      }
    } catch {
      return null
    }
  } else if (raw.startsWith('/')) {
    const cleanPath = raw.split('?')[0].split('#')[0]
    const parts = cleanPath.split('/').filter(Boolean)
    if (parts.length >= 2 && parts[parts.length - 2] === 'room') {
      slug = parts[parts.length - 1]
    } else {
      return null
    }
  } else if (raw.includes('/room/')) {
    const tail = raw.split('/room/')[1] || ''
    slug = tail.split('?')[0].split('#')[0].replace(/^\/+|\/+$/g, '')
  } else {
    slug = raw.split('?')[0].split('#')[0].replace(/^\/+|\/+$/g, '')
  }

  return VALID_SLUG_RE.test(slug) ? slug : null
}

export function formatRelativeTime(iso) {
  if (!iso) return 'Unknown'
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000))
  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  return new Date(iso).toLocaleDateString()
}

export const joinRoomByInviteLink = (inviteLink) =>
  request('/rooms/shared/join-link', {
    method: 'POST',
    body: { invite_link: inviteLink },
  })

export const getRecentlyJoinedRooms = (limit = 6) =>
  request(`/rooms/shared/recent?limit=${encodeURIComponent(limit)}`)

export const getEnhancedSharedRooms = ({ q = '', language = 'all', sortBy = 'recent' } = {}) => {
  const params = new URLSearchParams()
  if (q.trim()) params.set('q', q.trim())
  if (language && language !== 'all') params.set('language', language)
  if (sortBy) params.set('sort_by', sortBy)
  const qs = params.toString()
  return request(`/rooms/shared/list${qs ? `?${qs}` : ''}`)
}

export const getSharedRecentActivity = (limit = 20) =>
  request(`/rooms/shared/activity?limit=${encodeURIComponent(limit)}`)

export const getRoomInformation = (slug) =>
  request(`/rooms/shared/${encodeURIComponent(slug)}/info`)

export const recordRoomVisit = (slug) =>
  request(`/rooms/shared/${encodeURIComponent(slug)}/visit`, { method: 'POST' })

export const leaveSharedRoom = (slug) =>
  request(`/rooms/shared/${encodeURIComponent(slug)}/leave`, { method: 'DELETE' })
