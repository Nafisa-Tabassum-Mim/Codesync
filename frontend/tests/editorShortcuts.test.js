import assert from 'node:assert/strict'
import test from 'node:test'
import { isRunShortcut, isSaveShortcut, safeFileName } from '../src/components/editor/editorShortcuts.js'

const key = (k, mods = {}) => ({ key: k, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...mods })

test('Ctrl+Enter and Cmd+Enter run the code', () => {
  assert.equal(isRunShortcut(key('Enter', { ctrlKey: true })), true)
  assert.equal(isRunShortcut(key('Enter', { metaKey: true })), true)
  assert.equal(isRunShortcut(key('Enter')), false) // plain Enter is a new line
  assert.equal(isRunShortcut(key('Enter', { ctrlKey: true, altKey: true })), false)
})

test('Ctrl+S and Cmd+S download, other keys do not', () => {
  assert.equal(isSaveShortcut(key('s', { ctrlKey: true })), true)
  assert.equal(isSaveShortcut(key('S', { metaKey: true })), true) // Caps Lock on
  assert.equal(isSaveShortcut(key('s')), false)
  assert.equal(isSaveShortcut(key('s', { ctrlKey: true, shiftKey: true })), false) // "Save as" stays the browser's
  assert.equal(isSaveShortcut(key('a', { ctrlKey: true })), false)
})

test('downloaded file names are safe on every computer', () => {
  assert.equal(safeFileName('main.py'), 'main.py')
  assert.equal(safeFileName('Main.java'), 'Main.java')
  assert.equal(safeFileName('src/utils/helper.js'), 'helper.js')
  assert.equal(safeFileName('..\\..\\evil.py'), 'evil.py')
  assert.equal(safeFileName('a:b*c?.py'), 'a_b_c_.py')
  assert.equal(safeFileName('main (recovered).py'), 'main (recovered).py')
  assert.equal(safeFileName('...'), 'main.txt')
  assert.equal(safeFileName(''), 'main.txt')
})
