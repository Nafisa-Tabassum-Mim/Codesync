import assert from 'node:assert/strict'
import test from 'node:test'
import * as Y from 'yjs'
import { createWorkspaceFile } from '../src/components/editor/workspaceFiles.js'
import {
  createWorkspaceFolder,
  deleteWorkspaceFolder,
  getWorkspaceFolders,
  listWorkspaceFolders,
  renameWorkspaceFolder,
  MAX_FOLDER_DEPTH,
} from '../src/components/editor/workspaceFolders.js'

test('nested folders can be created and renamed without losing their children', () => {
  const doc = new Y.Doc()
  const src = createWorkspaceFolder(doc, 'src')
  const nested = createWorkspaceFolder(doc, 'components', src)
  renameWorkspaceFolder(doc, src, 'source')
  assert.equal(listWorkspaceFolders(doc).find((folder) => folder.id === nested).path, 'source/components')
  assert.equal(getWorkspaceFolders(doc).size, 2)
  doc.destroy()
})

test('folders sync to another Yjs client and survive a fresh document load', () => {
  const first = new Y.Doc()
  const second = new Y.Doc()
  const id = createWorkspaceFolder(first, 'src')
  Y.applyUpdate(second, Y.encodeStateAsUpdate(first))
  assert.equal(listWorkspaceFolders(second)[0].name, 'src')
  renameWorkspaceFolder(second, id, 'source')
  Y.applyUpdate(first, Y.encodeStateAsUpdate(second))
  assert.equal(listWorkspaceFolders(first)[0].name, 'source')
  first.destroy()
  second.destroy()
})

test('names and sibling duplicates are validated', () => {
  const doc = new Y.Doc()
  const parent = createWorkspaceFolder(doc, 'src')
  createWorkspaceFolder(doc, 'assets', parent)
  assert.throws(() => createWorkspaceFolder(doc, 'assets', parent), /already exists/)
  assert.throws(() => createWorkspaceFolder(doc, '../unsafe'), /valid folder/)
  assert.throws(() => renameWorkspaceFolder(doc, parent, 'foo/bar'), /valid folder/)
  const sameNameOtherParent = createWorkspaceFolder(doc, 'assets')
  assert.ok(sameNameOtherParent)
  doc.destroy()
})

test('empty folders delete but folders with descendants or files cannot be removed', () => {
  const doc = new Y.Doc()
  const parent = createWorkspaceFolder(doc, 'src')
  const child = createWorkspaceFolder(doc, 'utils', parent)
  assert.throws(() => deleteWorkspaceFolder(doc, parent), /folders inside/)
  deleteWorkspaceFolder(doc, child)
  const fileId = createWorkspaceFile(doc, 'temp.txt')
  doc.transact(() => doc.getMap('workspaceFiles').get(fileId).set('folderId', parent))
  assert.throws(() => deleteWorkspaceFolder(doc, parent), /files inside/)
  doc.transact(() => doc.getMap('workspaceFiles').get(fileId).set('folderId', null))
  deleteWorkspaceFolder(doc, parent)
  assert.equal(listWorkspaceFolders(doc).length, 0)
  doc.destroy()
})

test('depth limit and collision with root files are enforced', () => {
  const doc = new Y.Doc()
  createWorkspaceFile(doc, 'README.md')
  assert.throws(() => createWorkspaceFolder(doc, 'readme.md'), /file with this name/)
  let parentId = null
  for (let i = 0; i < MAX_FOLDER_DEPTH; i++) parentId = createWorkspaceFolder(doc, `level${i}`, parentId)
  assert.throws(() => createWorkspaceFolder(doc, 'too-deep', parentId), /nested/)
  doc.destroy()
})
