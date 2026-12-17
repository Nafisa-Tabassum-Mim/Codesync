import assert from 'node:assert/strict'
import test from 'node:test'
import { createSocketListeners } from '../src/components/editor/socketListeners.js'

test('every listener gets every message', () => {
  const { subscribe, emit } = createSocketListeners()
  const a = []
  const b = []
  subscribe((msg) => a.push(msg.type))
  subscribe((msg) => b.push(msg.type))
  emit({ type: 'chat' })
  emit({ type: 'presence' })
  assert.deepEqual(a, ['chat', 'presence'])
  assert.deepEqual(b, ['chat', 'presence'])
})

test('the returned function stops listening', () => {
  const { subscribe, emit, size } = createSocketListeners()
  const got = []
  const stop = subscribe((msg) => got.push(msg.type))
  emit({ type: 'one' })
  stop()
  emit({ type: 'two' })
  assert.deepEqual(got, ['one'])
  assert.equal(size(), 0)
  stop() // calling it twice is harmless
})

test('a listener that throws does not stop the others', () => {
  const { subscribe, emit } = createSocketListeners()
  const got = []
  const quiet = console.error
  console.error = () => {}
  try {
    subscribe(() => {
      throw new Error('broken feature')
    })
    subscribe((msg) => got.push(msg.type))
    emit({ type: 'chat' })
  } finally {
    console.error = quiet
  }
  assert.deepEqual(got, ['chat'])
})

test('a listener that unsubscribes itself does not skip the next one', () => {
  const { subscribe, emit } = createSocketListeners()
  const got = []
  const stop = subscribe(() => {
    got.push('first')
    stop()
  })
  subscribe(() => got.push('second'))
  emit({ type: 'x' })
  emit({ type: 'y' })
  assert.deepEqual(got, ['first', 'second', 'second'])
})

test('a non-function is ignored', () => {
  const { subscribe, emit, size } = createSocketListeners()
  const stop = subscribe(null)
  assert.equal(size(), 0)
  stop()
  emit({ type: 'x' })
})
