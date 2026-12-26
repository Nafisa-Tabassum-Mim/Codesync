import test from 'node:test'
import assert from 'node:assert/strict'
import { normalizeVoiceState, otherVoicePeers, voiceIsFull, voiceSignal } from '../src/components/editor/voiceProtocol.js'

test('voice state filters untrusted entries', () => {
  assert.deepEqual(normalizeVoiceState({ maximum: 6, peers: [null, {}, { conn: 'a', name: 'A', muted: true }] }),
    { maximum: 6, count: 1, peers: [{ conn: 'a', name: 'A', muted: true }] })
})

test('voice count defaults safely on bad state', () => {
  assert.deepEqual(normalizeVoiceState(null), { maximum: 6, count: 0, peers: [] })
  assert.equal(normalizeVoiceState({ maximum: 99, peers: [] }).maximum, 6)
})

test('joining calls only existing other peers', () => {
  const voice = normalizeVoiceState({ peers: [{ conn: 'me', name: 'Me' }, { conn: 'other', name: 'Other' }] })
  assert.deepEqual(otherVoicePeers(voice, 'me').map((item) => item.conn), ['other'])
})

test('voice capacity is calculated per tab', () => {
  const voice = normalizeVoiceState({ maximum: 2, peers: [{ conn: 'a', name: 'A' }, { conn: 'b', name: 'A' }] })
  assert.equal(voiceIsFull(voice), true)
  assert.equal(voiceIsFull(normalizeVoiceState({ maximum: 2, peers: [{ conn: 'a', name: 'A' }] })), false)
})

test('targeted signal uses the correct event shape', () => {
  assert.deepEqual(voiceSignal('conn-b', { candidate: { candidate: 'candidate:1' } }),
    { type: 'voice_signal', to: 'conn-b', signal: { candidate: { candidate: 'candidate:1' } } })
})
