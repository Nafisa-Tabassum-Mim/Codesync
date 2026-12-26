import { request } from './apiClient.js'

export function getRoomAccess(slug) {
  return request(`/rooms/${encodeURIComponent(slug)}/access`)
}

export function setRoomPassword(slug, password) {
  return request(`/rooms/${encodeURIComponent(slug)}/access/password`, {
    method: 'PUT',
    body: { password: password || '' },
  })
}

export function changeMemberRole(slug, userId, role) {
  return request(`/rooms/${encodeURIComponent(slug)}/members/${userId}/role`, {
    method: 'PATCH',
    body: { role },
  })
}

export function regenerateInvitation(slug, inviteType) {
  return request(`/rooms/${encodeURIComponent(slug)}/access/regenerate/${encodeURIComponent(inviteType)}`, {
    method: 'POST',
  })
}

export function setJoinApproval(slug, requireApproval) {
  return request(`/rooms/${encodeURIComponent(slug)}/access/approval`, {
    method: 'PUT',
    body: { require_approval: requireApproval },
  })
}
