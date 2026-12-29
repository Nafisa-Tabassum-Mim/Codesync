import { request } from './apiClient.js'

const SLUG_RE = /^[A-Za-z0-9_-]{4,64}$/
const RECENTLY_JOINED_STORAGE_KEY = 'codesync-recently-joined'
const MAX_RECENT_ROOMS = 6

export const INVALID_INVITE_ERROR = 'Invalid or expired invite link'

export function extractInviteSlug(rawInput = '') {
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

  return SLUG_RE.test(slug) ? slug : null
}

export function getRecentlyJoinedLocal() {
  try {
    const raw = localStorage.getItem(RECENTLY_JOINED_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function saveRecentlyJoinedRoom(room) {
  if (!room || !room.slug) return []
  const entry = {
    ...room,
    last_joined_at: room.joined_at || new Date().toISOString(),
  }
  const existing = getRecentlyJoinedLocal().filter((r) => r.slug !== room.slug)
  const updated = [entry, ...existing].slice(0, MAX_RECENT_ROOMS)
  try {
    localStorage.setItem(RECENTLY_JOINED_STORAGE_KEY, JSON.stringify(updated))
  } catch {
    // ignore storage quota / privacy mode errors
  }
  return updated
}

export function mergeRecentlyJoined(sharedRooms = [], localRooms = getRecentlyJoinedLocal()) {
  const bySlug = new Map()
  for (const room of sharedRooms) {
    if (!room?.slug) continue
    bySlug.set(room.slug, {
      ...room,
      last_joined_at: room.joined_at || room.created_at,
    })
  }
  for (const room of localRooms) {
    if (!room?.slug) continue
    const prev = bySlug.get(room.slug)
    // The browser copy is per browser, not per account, and it keeps rooms you
    // left, were removed from or that were deleted. Only rooms the server says
    // you are still in are shown; the copy just adds when you last opened one.
    if (!prev) continue
    const localTime = new Date(room.last_joined_at || 0).getTime()
    const prevTime = new Date(prev.last_joined_at || 0).getTime()
    if (localTime > prevTime) {
      bySlug.set(room.slug, { ...prev, last_joined_at: room.last_joined_at })
    }
  }
  return Array.from(bySlug.values())
    .sort(
      (a, b) =>
        new Date(b.last_joined_at || b.joined_at || 0).getTime() -
        new Date(a.last_joined_at || a.joined_at || 0).getTime(),
    )
    .slice(0, MAX_RECENT_ROOMS)
}

export async function joinRoomWithInviteLink(inviteInput, { password } = {}) {
  const slug = extractInviteSlug(inviteInput)
  if (!slug) {
    const error = new Error(INVALID_INVITE_ERROR)
    error.status = 400
    throw error
  }

  try {
    const body = { invite_link: inviteInput }
    if (password) body.password = password
    const room = await request('/rooms/join-invite', {
      method: 'POST',
      body,
    })
    if (room?.status !== 'pending') saveRecentlyJoinedRoom(room)
    return room
  } catch (err) {
    if (err.status === 404 || err.status === 400) {
      const error = new Error(err.message || INVALID_INVITE_ERROR)
      error.status = err.status
      throw error
    }
    throw err
  }
}

export function formatJoinedAgo(iso) {
  if (!iso) return 'just now'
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
