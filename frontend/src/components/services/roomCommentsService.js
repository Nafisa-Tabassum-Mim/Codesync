import { request } from './apiClient'

// Feature 23: line comments
const base = (slug) => `/rooms/${encodeURIComponent(slug)}/comments`

export const getLineComments = (slug, fileId) =>
  request(`${base(slug)}?file_id=${encodeURIComponent(fileId)}`)

export const addLineComment = (slug, data) =>
  request(base(slug), { method: 'POST', body: data })

export const replyToLineComment = (slug, id, text) =>
  request(`${base(slug)}/${id}/replies`, { method: 'POST', body: { text } })

export const setLineCommentResolved = (slug, id, resolved) =>
  request(`${base(slug)}/${id}/resolved`, { method: 'PATCH', body: { resolved } })

export const deleteLineComment = (slug, id) =>
  request(`${base(slug)}/${id}`, { method: 'DELETE' })
