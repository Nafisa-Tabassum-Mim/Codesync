import assert from 'node:assert/strict'
import test from 'node:test'
import {
  aiErrorText,
  canExplain,
  inlinePieces,
  outputForAi,
  readAiLimit,
  splitAnswer,
} from '../src/components/editor/aiExplain.js'

const refused = (status, detail) => ({ response: { status, data: { detail } } })

test('the button shows only under a finished run that failed', () => {
  const failed = { text: "NameError: name 'nam' is not defined", isError: true }
  assert.equal(canExplain(failed, false), true)
  assert.equal(canExplain(failed, true), false) // still running
  assert.equal(canExplain({ text: 'Hello', isError: false }, false), false)
  assert.equal(canExplain(null, false), false)
  assert.equal(canExplain({ text: '  ', isError: true }, false), false) // nothing to explain
  // a limit stopped the program (Feature 11): the message is enough
  assert.equal(canExplain({ text: '', isError: true, message: 'Time limit exceeded' }, false), true)
})

test('the AI gets the limit message and the output, and long output keeps its end', () => {
  assert.equal(
    outputForAi({ message: 'Time limit exceeded: more than 5 s.', text: 'tick\ntick' }),
    'Time limit exceeded: more than 5 s.\ntick\ntick',
  )
  assert.equal(outputForAi({ text: 'only output' }), 'only output')
  const long = outputForAi({ text: 'x'.repeat(30_000) + 'ERROR AT THE END' })
  assert.equal(long.length, 20_000)
  assert.ok(long.endsWith('ERROR AT THE END'))
})

test('code blocks in the answer are split out from the text', () => {
  const answer = 'Line 2 uses `nam`.\n\n```python\nprint("Hello, " + name)\n```\n\nThat is all.'
  assert.deepEqual(splitAnswer(answer), [
    { type: 'text', value: 'Line 2 uses `nam`.' },
    { type: 'code', value: 'print("Hello, " + name)' },
    { type: 'text', value: 'That is all.' },
  ])
})

test('an answer with no code is one piece of text, and an unclosed block still shows', () => {
  assert.deepEqual(splitAnswer('Just text.'), [{ type: 'text', value: 'Just text.' }])
  assert.deepEqual(splitAnswer('Fix:\n```\nx = 1'), [
    { type: 'text', value: 'Fix:' },
    { type: 'code', value: 'x = 1' },
  ])
  assert.deepEqual(splitAnswer(''), [])
})

test('HTML in the answer stays text (the component never renders HTML)', () => {
  const [piece] = splitAnswer('<img src=x onerror=alert(1)>')
  assert.deepEqual(piece, { type: 'text', value: '<img src=x onerror=alert(1)>' })
})

test('the AI limit becomes a countdown; other errors do not', () => {
  const now = 1_000_000
  assert.deepEqual(readAiLimit(refused(429, { message: 'wait', retryAfter: 90, reason: 'ai_rate' }), now), {
    until: now + 90_000,
    daily: false,
    message: 'wait',
  })
  assert.equal(readAiLimit(refused(429, { message: 'busy', retryAfter: 60, reason: 'ai_daily' }), now).daily, true)
  assert.equal(readAiLimit(refused(503, { message: 'down', reason: 'unavailable' }), now), null)
  assert.equal(readAiLimit(refused(400, 'too long'), now), null)
})

test('error messages are readable', () => {
  assert.equal(aiErrorText(refused(503, { message: 'AI help is not set up', reason: 'not_configured' })), 'AI help is not set up')
  assert.equal(aiErrorText(refused(400, 'AI help works on code up to 12,000 characters.')), 'AI help works on code up to 12,000 characters.')
  assert.equal(aiErrorText(refused(401, 'Not authenticated')), 'Please log in to use AI help')
  assert.equal(aiErrorText(new Error('Network Error')), 'Could not reach the server. Check your connection.')
  assert.equal(aiErrorText(refused(500, null)), 'AI help is unavailable right now. Please try again later.')
})

test('**bold** and `code` inside text become their own pieces', () => {
  assert.deepEqual(inlinePieces('**What went wrong:** Line 2 uses `nam`.'), [
    { type: 'bold', value: 'What went wrong:' },
    { type: 'text', value: ' Line 2 uses ' },
    { type: 'code', value: 'nam' },
    { type: 'text', value: '.' },
  ])
  assert.deepEqual(inlinePieces('plain'), [{ type: 'text', value: 'plain' }])
  assert.deepEqual(inlinePieces('a ** b'), [{ type: 'text', value: 'a ** b' }]) // no pair: left as it is
  assert.deepEqual(inlinePieces('**<b>x</b>**'), [{ type: 'bold', value: '<b>x</b>' }]) // still text
})
