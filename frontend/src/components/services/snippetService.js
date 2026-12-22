import { request } from './apiClient.js'

export function listSnippets({ q = '', language = '' } = {}) {
  const params = new URLSearchParams()
  if (q.trim()) params.set('q', q.trim())
  if (language.trim()) params.set('language', language.trim())
  const qs = params.toString()
  return request(`/snippets${qs ? `?${qs}` : ''}`)
}

export function createSnippet({ title, language, code }) {
  return request('/snippets', {
    method: 'POST',
    body: { title, language, code },
  })
}

export function updateSnippet(id, data) {
  return request(`/snippets/${id}`, {
    method: 'PATCH',
    body: data,
  })
}

export function deleteSnippet(id) {
  return request(`/snippets/${id}`, { method: 'DELETE' })
}
