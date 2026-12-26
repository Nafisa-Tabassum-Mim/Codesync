import test from 'node:test'
import assert from 'node:assert/strict'
import {
  formatDateLabel,
  getInitials,
  mergeServerMessages,
  reconcileMessage,
  shouldGroupWithPrevious,
} from '../src/components/chat/chatHelpers.js'

test('getInitials handles single, multi-word, and empty names', () => {
  assert.equal(getInitials('Alice'), 'AL')
  assert.equal(getInitials('Alice Bob'), 'AB')
  assert.equal(getInitials('  '), '?')
})

test('formatDateLabel returns Today, Yesterday, or formatted date', () => {
  const now = new Date(2026, 11, 22, 12, 0, 0)
  const earlierToday = new Date(2026, 11, 22, 8, 0, 0)
  const yesterday = new Date(2026, 11, 21, 20, 0, 0)
  const older = new Date(2026, 11, 10, 10, 0, 0)
  assert.equal(formatDateLabel(earlierToday.toISOString(), now), 'Today')
  assert.equal(formatDateLabel(yesterday.toISOString(), now), 'Yesterday')
  assert.match(formatDateLabel(older.toISOString(), now), /Dec|12/)
})

test('shouldGroupWithPrevious groups same sender within 5 minutes', () => {
  const base = { user_id: 1, user_name: 'Mim', created_at: '2026-12-22T10:00:00Z' }
  const soon = { user_id: 1, user_name: 'Mim', created_at: '2026-12-22T10:04:00Z' }
  const later = { user_id: 1, user_name: 'Mim', created_at: '2026-12-22T10:06:00Z' }
  const other = { user_id: 2, user_name: 'Zabin', created_at: '2026-12-22T10:01:00Z' }

  assert.equal(shouldGroupWithPrevious(base, soon), true)
  assert.equal(shouldGroupWithPrevious(base, later), false)
  assert.equal(shouldGroupWithPrevious(base, other), false)
})

test('reconcileMessage replaces optimistic item and deduplicates by id', () => {
  const list = [
    { id: 1, user_id: 1, text: 'hi', created_at: '2026-12-22T10:00:00Z', status: 'sent' },
    { id: 'tmp-1', clientId: 'tmp-1', user_id: 1, text: 'hello', created_at: '2026-12-22T10:00:01Z', status: 'pending' },
  ]
  const saved = { id: 2, user_id: 1, text: 'hello', created_at: '2026-12-22T10:00:02Z' }
  const next = reconcileMessage(list, saved, 'tmp-1')
  assert.deepEqual(next.map((m) => m.id), [1, 2])
  assert.equal(next[1].status, 'sent')

  const deduped = reconcileMessage(next, saved, 'tmp-1')
  assert.deepEqual(deduped.map((m) => m.id), [1, 2])
})

test('mergeServerMessages preserves pending items and sorts chronologically', () => {
  const existing = [
    { id: 2, text: 'second', created_at: '2026-12-22T10:02:00Z', status: 'sent' },
    { id: 'tmp-9', clientId: 'tmp-9', text: 'pending', created_at: '2026-12-22T10:05:00Z', status: 'pending' },
  ]
  const older = [
    { id: 1, text: 'first', created_at: '2026-12-22T10:01:00Z' },
    { id: 2, text: 'second', created_at: '2026-12-22T10:02:00Z' },
  ]
  const merged = mergeServerMessages(existing, older)
  assert.deepEqual(merged.map((m) => m.id), [1, 2, 'tmp-9'])
})
