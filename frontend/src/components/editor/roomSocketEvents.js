// subscribe(ALL_MESSAGES, fn) hears every message, e.g. room chat
export const ALL_MESSAGES = '*'

export function createRoomEventBus() {
  const listeners = new Map()

  const subscribe = (type, callback) => {
    if (!type || typeof callback !== 'function') {
      throw new TypeError('A message type and callback are required')
    }
    if (!listeners.has(type)) listeners.set(type, new Set())
    const group = listeners.get(type)
    group.add(callback)

    return () => {
      group.delete(callback)
      if (group.size === 0) listeners.delete(type)
    }
  }

  const emit = (message) => {
    if (!message || typeof message.type !== 'string') return
    const callbacks = [
      ...(listeners.get(message.type) ?? []),
      ...(listeners.get(ALL_MESSAGES) ?? []),
    ]
    for (const callback of callbacks) {
      try {
        callback(message)
      } catch (error) {
        console.error('Room event callback failed', error)
      }
    }
  }

  return { subscribe, emit }
}
