// Feature 13c: the same password rule as registering, checked again on the server
export const PASSWORD_RULES = [
  { id: 'length', label: 'At least 8 characters', test: (p) => p.length >= 8 },
]

export const passwordOk = (password) => PASSWORD_RULES.every((rule) => rule.test(password))
