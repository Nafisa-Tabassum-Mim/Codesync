import { request } from './apiClient.js'

export function getJoinRequests(slug) {
  return request(`/rooms/${encodeURIComponent(slug)}/join-requests`)
}

export function getPendingJoinRequests() {
  return request('/rooms/join-requests/pending')
}

export function acceptJoinRequest(slug, requestId) {
  return request(`/rooms/${encodeURIComponent(slug)}/join-requests/${requestId}/accept`, {
    method: 'POST',
  })
}

export function rejectJoinRequest(slug, requestId, reason) {
  return request(`/rooms/${encodeURIComponent(slug)}/join-requests/${requestId}/reject`, {
    method: 'POST',
    body: reason ? { reason } : undefined,
  })
}

export function getCurrentJoinRequest(slug) {
  return request(`/rooms/${encodeURIComponent(slug)}/join-request`)
}
