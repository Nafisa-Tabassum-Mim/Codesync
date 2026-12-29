// Where to go after logging in or signing up: the page they tried to open,
// with its ?query, because a room link carries its invite code there.
export function returnPath(state, fallback) {
  const from = state?.from
  // a path on this site only ("//host" would be another site)
  if (!from?.pathname?.startsWith('/') || from.pathname.startsWith('//')) return fallback
  return `${from.pathname}${from.search || ''}${from.hash || ''}`
}
