import { request } from './apiClient'

// Feature 15: saved versions of a room
export const listVersions = (roomId) => request(`/rooms/${roomId}/versions`)

export const saveVersion = (roomId) =>
  request(`/rooms/${roomId}/versions`, { method: 'POST' })

export const restoreVersion = (roomId, versionId) =>
  request(`/rooms/${roomId}/versions/${versionId}/restore`, { method: 'POST' })
