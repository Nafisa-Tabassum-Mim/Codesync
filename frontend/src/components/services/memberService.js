import { request } from './apiClient.js'

export function getMembers(slug) {
  return request(`/rooms/${slug}/members`)
}

export function leaveRoom(slug) {
  return request(`/rooms/${slug}/leave`, { method: 'POST' })
}

export function removeMember(slug, userId) {
  return request(`/rooms/${slug}/members/${userId}`, { method: 'DELETE' })
}

export function getRemovedMembers(slug) {
  return request(`/rooms/${slug}/removed`)
}

export function allowMemberBack(slug, userId) {
  return request(`/rooms/${slug}/removed/${userId}`, { method: 'DELETE' })
}
