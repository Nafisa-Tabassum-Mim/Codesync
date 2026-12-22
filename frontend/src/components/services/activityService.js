import { request } from './apiClient'

// Feature 13f: the activity feed of every room you are in, or of one room
export const getActivity = ({ room, limit } = {}) => {
  const params = new URLSearchParams()
  if (room) params.set('room', room)
  if (limit) params.set('limit', String(limit))
  const query = params.toString()
  return request(`/activity${query ? `?${query}` : ''}`)
}

export const getMemberActivity = ({ room, limitPerMember } = {}) => {
  const params = new URLSearchParams()
  if (room) params.set('room', room)
  if (limitPerMember) params.set('limit_per_member', String(limitPerMember))
  const query = params.toString()
  return request(`/activity/members${query ? `?${query}` : ''}`)
}
