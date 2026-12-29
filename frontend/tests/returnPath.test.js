import test from 'node:test'
import assert from 'node:assert/strict'
import { returnPath } from '../src/components/services/returnPath.js'

test('keeps the invite code of a room link', () => {
  const state = { from: { pathname: '/room/abc', search: '?invite=XYZ', hash: '' } }
  assert.equal(returnPath(state, '/dashboard'), '/room/abc?invite=XYZ')
})

test('uses the fallback when there is no page to go back to', () => {
  assert.equal(returnPath(undefined, '/dashboard'), '/dashboard')
  assert.equal(returnPath({}, '/'), '/')
  assert.equal(returnPath({ from: {} }, '/'), '/')
})

test('never sends to another site', () => {
  assert.equal(returnPath({ from: { pathname: 'https://evil.example' } }, '/dashboard'), '/dashboard')
  assert.equal(returnPath({ from: { pathname: '//evil.example' } }, '/dashboard'), '/dashboard')
})
