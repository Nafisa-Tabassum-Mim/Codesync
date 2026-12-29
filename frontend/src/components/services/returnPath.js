// Where to go after logging in: the page they tried to open, with its invite code
export function returnPath(state, fallback) {
  const from = state?.from
  // a path on this site only ("//host" would be another site)
  if (!from?.pathname?.startsWith('/') || from.pathname.startsWith('//')) return fallback
  return `${from.pathname}${from.search || ''}${from.hash || ''}`
}
