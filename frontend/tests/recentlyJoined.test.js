import test from 'node:test'
import assert from 'node:assert/strict'

import { mergeRecentlyJoined } from '../src/components/services/inviteLinkService.js'

// shared = what the server says you are a member of now
const shared = [
  { slug: 'room-aaaa', name: 'Still in', joined_at: '2026-12-01T10:00:00Z' },
  { slug: 'room-cccc', name: 'Also in', joined_at: '2026-12-20T10:00:00Z' },
]

test('a room only in the browser copy is not shown (left, removed, deleted, other account)', () => {
  const local = [{ slug: 'room-bbbb', name: 'Left it', last_joined_at: '2026-12-29T10:00:00Z' }]
  const merged = mergeRecentlyJoined(shared, local)
  assert.deepEqual(merged.map((r) => r.slug), ['room-cccc', 'room-aaaa'])
})

test('the browser copy still moves a room up when you opened it more recently', () => {
  const local = [{ slug: 'room-aaaa', name: 'Still in', last_joined_at: '2026-12-28T10:00:00Z' }]
  const merged = mergeRecentlyJoined(shared, local)
  assert.deepEqual(merged.map((r) => r.slug), ['room-aaaa', 'room-cccc'])
  assert.equal(merged[0].last_joined_at, '2026-12-28T10:00:00Z')
})

test('no shared rooms means an empty list, whatever the browser saved', () => {
  const local = [{ slug: 'room-bbbb', name: 'Someone else', last_joined_at: '2026-12-29T10:00:00Z' }]
  assert.deepEqual(mergeRecentlyJoined([], local), [])
})
