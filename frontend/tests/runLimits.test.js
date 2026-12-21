import assert from 'node:assert/strict'
import test from 'node:test'
import {
  codeTooLargeMessage,
  countChars,
  errorText,
  formatWait,
  readRunLimit,
  secondsLeft,
} from '../src/components/editor/runLimits.js'

const refused = (detail, status = 429) => ({ response: { status, data: { detail } } })

test('characters are counted like the server does (an emoji is one)', () => {
  assert.equal(countChars('print(1)'), 8)
  assert.equal(countChars('😀😀'), 2)
  assert.equal(countChars(''), 0)
  assert.equal(countChars(undefined), 0)
})

test('the too-large message shows both numbers', () => {
  assert.equal(codeTooLargeMessage(52310), 'Code too large: 52,310 characters (50,000 maximum)')
})

test('the run limit answer becomes a countdown', () => {
  const limit = readRunLimit(refused({ message: 'Too many runs', retryAfter: 23, reason: 'rate' }), 1000)
  assert.deepEqual(limit, { until: 24000, cooldown: false, message: 'Too many runs' })
  assert.equal(secondsLeft(limit, 1000), 23)
  assert.equal(secondsLeft(limit, 23500), 1)
  assert.equal(secondsLeft(limit, 24000), 0)
})

test('the cooldown answer is marked as a pause', () => {
  const limit = readRunLimit(refused({ message: 'Paused', retryAfter: 120, reason: 'cooldown' }), 0)
  assert.equal(limit.cooldown, true)
  assert.equal(secondsLeft(limit, 0), 120)
})

test('the 2-job quota and other errors are not a countdown', () => {
  assert.equal(readRunLimit(refused('You already have 2 programs queued or running.')), null)
  assert.equal(readRunLimit(refused('Code too large (50,000 characters maximum)', 400)), null)
  assert.equal(readRunLimit(new Error('Network Error')), null)
})

test('waiting time is shown as seconds, then minutes', () => {
  assert.equal(formatWait(45), '45s')
  assert.equal(formatWait(105), '1:45')
  assert.equal(formatWait(120), '2:00')
})

test('error text works for plain and run-limit answers', () => {
  assert.equal(errorText(refused('Code too large (50,000 characters maximum)', 400)), 'Code too large (50,000 characters maximum)')
  assert.equal(errorText(refused({ message: 'Too many runs, try again in 5 seconds.' })), 'Too many runs, try again in 5 seconds.')
  assert.equal(errorText({ response: { status: 401 } }), 'Please log in to run code')
  assert.equal(errorText(new Error('Network Error')), 'Network Error')
})
