import { request } from './apiClient'

export const getRoomInfo = (slug) =>
  request(`/rooms/${encodeURIComponent(slug)}/info`)

export const updateRoomDescription = (slug, description) =>
  request(`/rooms/${encodeURIComponent(slug)}/description`, {
    method: 'PATCH',
    body: { description },
  })
