import test from 'node:test'
import assert from 'node:assert/strict'
import * as Y from 'yjs'
import { createLineAnchor, getCommentLine } from '../src/components/editor/commentAnchors.js'

function setup() {
  const doc = new Y.Doc()
  const text = doc.getText('text')
  text.insert(0, 'first\nsecond\nthird')
  const comment = { anchor: createLineAnchor(doc, text, 6), line_text: 'second' }
  return { doc, text, comment }
}

test('line anchor starts on the correct line', () => {
  const { doc, text, comment } = setup()
  assert.deepEqual(getCommentLine(doc, text, comment), { state: 'current', line: 2 })
})

test('line anchor follows inserted lines', () => {
  const { doc, text, comment } = setup()
  text.insert(0, 'new line\n')
  assert.deepEqual(getCommentLine(doc, text, comment), { state: 'current', line: 3 })
})

test('editing a commented line shows code changed', () => {
  const { doc, text, comment } = setup()
  text.insert(10, ' edited')
  assert.deepEqual(getCommentLine(doc, text, comment), { state: 'changed', line: 2 })
})

test('anchor from unrelated restored document reports removed', () => {
  const { comment } = setup()
  const restored = new Y.Doc()
  const text = restored.getText('text')
  text.insert(0, 'first')
  assert.deepEqual(getCommentLine(restored, text, comment), { state: 'removed', line: null })
})

test('invalid saved anchors do not crash the UI', () => {
  const { doc, text } = setup()
  assert.deepEqual(getCommentLine(doc, text, { anchor: 'invalid###' }), { state: 'removed', line: null })
})
