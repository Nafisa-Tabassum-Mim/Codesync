import assert from 'node:assert/strict'
import test from 'node:test'
import { describeActivity, timeAgo } from '../src/components/activity/activityText.js'

const item = (kind, detail = {}, user = { name: 'Nafisa', isYou: false }) => ({ kind, detail, user })
const line = (i) => {
  const { who, action, result } = describeActivity(i)
  return `${who} ${action}${result ? ` · ${result}` : ''}`
}

test('runs say which file and how they ended', () => {
  assert.equal(line(item('run', { file: 'main.py', verdict: 'ok' })), 'Nafisa ran main.py · finished')
  assert.equal(line(item('run', { file: 'Main.java', verdict: 'runtime_error' })), 'Nafisa ran Main.java · ended with an error')
  assert.equal(
    line(item('run', { file: 'main.py', verdict: 'memory_limit', message: 'Memory limit exceeded: more than 128 MB.' })),
    'Nafisa ran main.py · Memory limit exceeded: more than 128 MB.',
  )
  assert.equal(line(item('run', { verdict: 'cancelled' })), 'Nafisa ran the code · was stopped')
  assert.equal(describeActivity(item('run', { verdict: 'ok' })).tone, 'ok')
  assert.equal(describeActivity(item('run', { verdict: 'time_limit' })).tone, 'warn')
})

test('language, versions, joins and new rooms', () => {
  assert.equal(line(item('language', { from: 'python', to: 'java' })), 'Nafisa changed the language from Python to Java')
  assert.equal(line(item('version_saved', { version: 3 })), 'Nafisa saved version #3')
  assert.equal(line(item('version_restored', { version: 2 })), 'Nafisa restored version #2')
  assert.equal(line(item('joined')), 'Nafisa joined the room')
  assert.equal(line(item('created')), 'Nafisa created the room')
})

test('your own actions say "You"', () => {
  assert.equal(line(item('run', { file: 'main.py', verdict: 'ok' }, { name: 'Dania', isYou: true })), 'You ran main.py · finished')
})

test('times read as how long ago', () => {
  const now = Date.parse('2026-12-11T12:00:00Z')
  assert.equal(timeAgo('2026-12-11T11:59:30Z', now), 'just now')
  assert.equal(timeAgo('2026-12-11T11:55:00Z', now), '5m ago')
  assert.equal(timeAgo('2026-12-11T09:00:00Z', now), '3h ago')
  assert.equal(timeAgo('2026-12-09T12:00:00Z', now), '2d ago')
})
