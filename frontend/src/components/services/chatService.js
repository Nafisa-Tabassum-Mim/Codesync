import { request } from './apiClient.js'

export function getRoomMessages(slug, { before } = {}) {
  const qs = before ? `?before=${encodeURIComponent(before)}` : ''
  return request(`/rooms/${encodeURIComponent(slug)}/messages${qs}`)
}

export function sendRoomMessage(slug, text) {
  return request(`/rooms/${encodeURIComponent(slug)}/messages`, {
    method: 'POST',
    body: { text },
  })
}
