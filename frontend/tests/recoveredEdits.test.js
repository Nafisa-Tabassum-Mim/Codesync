import assert from 'node:assert/strict'
import test from 'node:test'
import * as Y from 'yjs'
import { addRecoveredAsFiles, changedRecoveredFiles } from '../src/components/editor/recoveredEdits.js'
import { createWorkspaceFile } from '../src/components/editor/workspaceFiles.js'

function roomWith(mainText, files = {}) {
  const doc = new Y.Doc()
  doc.getText('text').insert(0, mainText)
  const ids = {}
  for (const [name, text] of Object.entries(files)) ids[name] = createWorkspaceFile(doc, name, text)
  return { doc, ids }
}

// a copy of a room, as a browser holds it after syncing
function copyOf(doc) {
  const copy = new Y.Doc()
  Y.applyUpdate(copy, Y.encodeStateAsUpdate(doc))
  return copy
}

test('nothing changed offline: nothing to recover', () => {
  const { doc } = roomWith("print('a')", { 'util.py': 'x = 1' })
  assert.deepEqual(changedRecoveredFiles(copyOf(doc), doc, 'main.py'), [])
})

test('offline edits to the main file and to a workspace file are found', () => {
  const { doc, ids } = roomWith("print('a')", { 'util.py': 'x = 1', 'same.py': 'y = 2' })
  const offline = copyOf(doc)
  offline.getText('text').insert(0, '# offline\n')
  offline.getMap('workspaceFiles').get(ids['util.py']).get('content').insert(0, '# offline\n')
  const changed = changedRecoveredFiles(offline, doc, 'main.py')
  assert.deepEqual(changed.map((f) => f.name).sort(), ['main.py', 'util.py'])
  assert.equal(changed.find((f) => f.name === 'main.py').text, "# offline\nprint('a')")
})

test('a file created offline counts as changed', () => {
  const { doc } = roomWith("print('a')")
  const offline = copyOf(doc)
  createWorkspaceFile(offline, 'new.py', 'z = 3')
  assert.deepEqual(changedRecoveredFiles(offline, doc, 'main.py'), [{ name: 'new.py', text: 'z = 3' }])
})

test('after a restore the room differs, so the offline copy is offered', () => {
  const { doc } = roomWith("print('restored')")
  const offline = roomWith("print('typed offline')").doc
  assert.deepEqual(changedRecoveredFiles(offline, doc, 'main.py'), [{ name: 'main.py', text: "print('typed offline')" }])
})

test('add as new files: "(recovered)" names that never clash', () => {
  const { doc } = roomWith("print('a')", { 'main (recovered).py': 'old' })
  const { added, failed } = addRecoveredAsFiles(doc, [
    { name: 'main.py', text: "print('offline')" },
    { name: 'README', text: 'notes' },
  ])
  assert.deepEqual(failed, [])
  assert.deepEqual(added, ['main (recovered 2).py', 'README (recovered)'])
  const names = []
  doc.getMap('workspaceFiles').forEach((f) => names.push(f.get('name')))
  assert.ok(names.includes('main (recovered 2).py'))
})

test('add as new files reports a file that cannot be added', () => {
  const { doc } = roomWith('')
  const huge = 'x'.repeat(70 * 1024)
  const { added, failed } = addRecoveredAsFiles(doc, [{ name: 'big.py', text: huge }])
  assert.deepEqual(added, [])
  assert.equal(failed.length, 1)
  assert.match(failed[0], /^big\.py: /)
})
