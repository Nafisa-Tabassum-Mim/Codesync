import { request } from './apiClient'

// Feature 13c: Settings tab
export const changeName = (name) => request('/account/name', { method: 'PATCH', body: { name } })

export const changeEmail = (email, password) =>
  request('/account/email', { method: 'PATCH', body: { email, password } })

export const changePassword = (currentPassword, newPassword, confirmPassword) =>
  request('/account/password', {
    method: 'PATCH',
    body: {
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    },
  })
