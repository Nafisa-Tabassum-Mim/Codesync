import assert from 'node:assert/strict'
import test from 'node:test'
import { passwordOk } from '../src/components/settings/passwordRules.js'

test('a new password needs at least 8 characters, like registering', () => {
  assert.equal(passwordOk(''), false)
  assert.equal(passwordOk('Abc1234'), false)
  assert.equal(passwordOk('password'), true)
  assert.equal(passwordOk('Good-pass1'), true)
})
