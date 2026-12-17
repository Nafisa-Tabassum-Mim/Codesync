// Shared listeners for the room socket (Step 0 for chat, voice and line comments).
// Every JSON message the server sends is passed to every listener. A listener
// that throws is skipped, so one broken feature cannot stop the editor's sync.

export function createSocketListeners() {
  const listeners = new Set()

  // add a listener; the returned function removes it (use it as an effect cleanup)
  const subscribe = (fn) => {
    if (typeof fn !== 'function') return () => {}
    listeners.add(fn)
    return () => {
      listeners.delete(fn)
    }
  }

  const emit = (msg) => {
    for (const fn of [...listeners]) {
      try {
        fn(msg)
      } catch (err) {
        console.error('room socket listener failed', err)
      }
    }
  }

  return { subscribe, emit, size: () => listeners.size }
}
