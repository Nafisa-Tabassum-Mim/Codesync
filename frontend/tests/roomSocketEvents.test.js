import test from 'node:test'
import assert from 'node:assert/strict'
import { ALL_MESSAGES, createRoomEventBus } from '../src/components/editor/roomSocketEvents.js'

test('comments_changed notifies all subscribers', () => {
  const bus = createRoomEventBus()
  const received = []
  bus.subscribe('comments_changed', (message) => received.push(['a', message.type]))
  bus.subscribe('comments_changed', (message) => received.push(['b', message.type]))
  bus.emit({ type: 'comments_changed' })
  assert.deepEqual(received, [
    ['a', 'comments_changed'],
    ['b', 'comments_changed'],
  ])
})

test('unsubscribe removes just that callback', () => {
  const bus = createRoomEventBus()
  let countA = 0
  let countB = 0
  const unsubscribe = bus.subscribe('comments_changed', () => { countA += 1 })
  bus.subscribe('comments_changed', () => { countB += 1 })
  unsubscribe()
  bus.emit({ type: 'comments_changed' })
  assert.equal(countA, 0)
  assert.equal(countB, 1)
})

test('room events are filtered by type', () => {
  const bus = createRoomEventBus()
  const result = []
  bus.subscribe('comments_changed', () => result.push('comment'))
  bus.emit({ type: 'presence', count: 2 })
  bus.emit(null)
  bus.emit({ type: 'comments_changed' })
  assert.deepEqual(result, ['comment'])
})

test('a failing listener does not block other listeners', () => {
  const bus = createRoomEventBus()
  const oldError = console.error
  const result = []
  console.error = () => {}
  try {
    bus.subscribe('comments_changed', () => { throw new Error('unexpected') })
    bus.subscribe('comments_changed', () => result.push('ok'))
    bus.emit({ type: 'comments_changed' })
  } finally {
    console.error = oldError
  }
  assert.deepEqual(result, ['ok'])
})

test('ALL_MESSAGES hears every message type, in order', () => {
  const bus = createRoomEventBus()
  const all = []
  const typed = []
  bus.subscribe(ALL_MESSAGES, (message) => all.push(message.type))
  bus.subscribe('chat', (message) => typed.push(message.type))
  bus.emit({ type: 'presence', count: 1 })
  bus.emit({ type: 'chat', text: 'hi' })
  bus.emit(null)
  assert.deepEqual(all, ['presence', 'chat'])
  assert.deepEqual(typed, ['chat'])
})

test('an ALL_MESSAGES listener stops after unsubscribe', () => {
  const bus = createRoomEventBus()
  let count = 0
  const stop = bus.subscribe(ALL_MESSAGES, () => { count += 1 })
  bus.emit({ type: 'chat' })
  stop()
  bus.emit({ type: 'chat' })
  assert.equal(count, 1)
})
