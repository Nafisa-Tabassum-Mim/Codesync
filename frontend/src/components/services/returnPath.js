// Where to go after logging in or signing up.
// ProtectedRoute passes the page the person tried to open as state.from. Keep
// its ?query and #hash too: a room invite link carries its code in ?invite=,
// and without it the person could not join after logging in.
export function returnPath(state, fallback) {
  const from = state?.from
  // a path on this site only ("//host" would be another site)
  if (!from?.pathname?.startsWith('/') || from.pathname.startsWith('//')) return fallback
  return `${from.pathname}${from.search || ''}${from.hash || ''}`
}
