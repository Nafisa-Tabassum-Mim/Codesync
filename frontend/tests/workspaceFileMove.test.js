import assert from 'node:assert/strict'
import test from 'node:test'
import * as Y from 'yjs'
import {
  createWorkspaceFile,
  getWorkspaceFileText,
  listWorkspaceFiles,
  moveWorkspaceFile,
  renameWorkspaceFile,
} from '../src/components/editor/workspaceFiles.js'
import {
  createWorkspaceFolder,
  deleteWorkspaceFolder,
  listWorkspaceFolders,
  renameWorkspaceFolder,
} from '../src/components/editor/workspaceFolders.js'

const record = (doc, id) => listWorkspaceFiles(doc).find((file) => file.id === id)

test('file moves into nested folder without changing ID or content', () => {
  const doc = new Y.Doc()
  const src = createWorkspaceFolder(doc, 'src')
  const components = createWorkspaceFolder(doc, 'components', src)
  const id = createWorkspaceFile(doc, 'app.js', 'const x = 42')
  const text = getWorkspaceFileText(doc, id)
  assert.equal(moveWorkspaceFile(doc, id, components), true)
  assert.equal(record(doc, id).folderId, components)
  assert.equal(getWorkspaceFileText(doc, id), text)
  assert.equal(text.toString(), 'const x = 42')
  assert.throws(() => deleteWorkspaceFolder(doc, components), /Move or delete/)
  doc.destroy()
})

test('file can be moved back to root and empty folder deleted', () => {
  const doc = new Y.Doc()
  const folder = createWorkspaceFolder(doc, 'src')
  const id = createWorkspaceFile(doc, 'main2.py', 'print(1)', folder)
  assert.equal(moveWorkspaceFile(doc, id, null), true)
  assert.equal(record(doc, id).folderId, null)
  deleteWorkspaceFolder(doc, folder)
  assert.equal(getWorkspaceFileText(doc, id).toString(), 'print(1)')
  doc.destroy()
})

test('collision checks only files and folders in destination', () => {
  const doc = new Y.Doc()
  const a = createWorkspaceFolder(doc, 'a')
  const b = createWorkspaceFolder(doc, 'b')
  const f1 = createWorkspaceFile(doc, 'readme.md', 'one', a)
  const f2 = createWorkspaceFile(doc, 'README.md', 'two', b)
  assert.throws(() => moveWorkspaceFile(doc, f2, a), /already exists/)
  assert.equal(record(doc, f2).folderId, b)
  renameWorkspaceFile(doc, f2, 'README2.md')
  assert.equal(moveWorkspaceFile(doc, f2, a), true)
  assert.equal(record(doc, f1).folderId, a)
  const nested = createWorkspaceFolder(doc, 'assets', a)
  assert.throws(() => createWorkspaceFile(doc, 'ASSETS', '', a), /folder with this name/)
  assert.throws(() => renameWorkspaceFile(doc, f1, 'assets'), /folder with this name/)
  assert.ok(nested)
  doc.destroy()
})

test('missing file or folder rejected and no-op leaves content alone', () => {
  const doc = new Y.Doc()
  const id = createWorkspaceFile(doc, 'app.js', 'abc')
  assert.equal(moveWorkspaceFile(doc, id, null), false)
  assert.throws(() => moveWorkspaceFile(doc, id, 'missing'), /folder no longer exists/)
  assert.throws(() => moveWorkspaceFile(doc, 'missing', null), /file no longer exists/)
  assert.equal(record(doc, id).folderId, null)
  assert.equal(getWorkspaceFileText(doc, id).toString(), 'abc')
  doc.destroy()
})

test('moves synchronize between Yjs clients and survive document reload', () => {
  const first = new Y.Doc()
  const second = new Y.Doc()
  const folder = createWorkspaceFolder(first, 'src')
  const id = createWorkspaceFile(first, 'shared.txt', 'saved')
  Y.applyUpdate(second, Y.encodeStateAsUpdate(first))
  moveWorkspaceFile(first, id, folder)
  Y.applyUpdate(second, Y.encodeStateAsUpdate(first))
  assert.equal(record(second, id).folderId, folder)
  const reloaded = new Y.Doc()
  Y.applyUpdate(reloaded, Y.encodeStateAsUpdate(second))
  assert.equal(record(reloaded, id).folderId, folder)
  assert.equal(getWorkspaceFileText(reloaded, id).toString(), 'saved')
  first.destroy()
  second.destroy()
  reloaded.destroy()
})

test('renaming parent folder preserves file association', () => {
  const doc = new Y.Doc()
  const src = createWorkspaceFolder(doc, 'src')
  const id = createWorkspaceFile(doc, 'code.js', 'let a = 1', src)
  renameWorkspaceFolder(doc, src, 'source')
  assert.equal(record(doc, id).folderId, src)
  assert.equal(listWorkspaceFolders(doc).find((folder) => folder.id === src).path, 'source')
  assert.equal(getWorkspaceFileText(doc, id).toString(), 'let a = 1')
  doc.destroy()
})
