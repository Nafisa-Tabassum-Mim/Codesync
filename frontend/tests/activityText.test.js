import assert from 'node:assert/strict'
import test from 'node:test'
import { describeActivity, timeAgo } from '../src/components/activity/activityText.js'

const item = (kind, detail = {}, user = { name: 'Nafisa', isYou: false }) => ({ kind, detail, user })
const line = (i) => {
  const { who, action, result } = describeActivity(i)
  return `${who} ${action}${result ? ` · ${result}` : ''}`
}

test('file changes say who changed which file', () => {
  assert.equal(line(item('edited', { file: 'main.py' })), 'Nafisa edited main.py')
  assert.equal(line(item('file_created', { file: 'utils.py' })), 'Nafisa added the file utils.py')
  assert.equal(line(item('file_renamed', { from: 'a.py', to: 'b.py' })), 'Nafisa renamed a.py to b.py')
  assert.equal(line(item('file_deleted', { file: 'old.py' })), 'Nafisa deleted the file old.py')
  assert.equal(describeActivity(item('file_deleted', { file: 'old.py' })).tone, 'error')
})

test('language, versions, joins and new rooms', () => {
  assert.equal(line(item('language', { from: 'python', to: 'java' })), 'Nafisa changed the language from Python to Java')
  assert.equal(line(item('version_saved', { version: 3 })), 'Nafisa saved version #3')
  assert.equal(line(item('version_restored', { version: 2 })), 'Nafisa restored version #2')
  assert.equal(line(item('joined')), 'Nafisa joined the room')
  assert.equal(line(item('created')), 'Nafisa created the room')
})

test('your own actions say "You"', () => {
  assert.equal(line(item('edited', { file: 'main.py' }, { name: 'Dania', isYou: true })), 'You edited main.py')
})

test('times read as how long ago', () => {
  const now = Date.parse('2026-12-11T12:00:00Z')
  assert.equal(timeAgo('2026-12-11T11:59:30Z', now), 'just now')
  assert.equal(timeAgo('2026-12-11T11:55:00Z', now), '5m ago')
  assert.equal(timeAgo('2026-12-11T09:00:00Z', now), '3h ago')
  assert.equal(timeAgo('2026-12-09T12:00:00Z', now), '2d ago')
})
