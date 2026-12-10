import assert from 'node:assert/strict'
import test from 'node:test'
import { createWorkspaceZip } from '../src/components/editor/workspaceZip.js'

function item(fields) { return { get(name) { return fields[name] } } }
function document({ folders = [], files = [], main = '' } = {}) {
  const maps = {
    workspaceFolders: new Map(folders),
    workspaceFiles: new Map(files),
  }
  return {
    getMap(name) { return maps[name] },
    getText() { return { toString: () => main } },
  }
}
function decode(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const output = new Map()
  let pos = 0
  while (view.getUint32(pos, true) === 0x04034b50) {
    assert.equal(view.getUint16(pos + 8, true), 0)
    const nameLength = view.getUint16(pos + 26, true)
    const dataLength = view.getUint32(pos + 18, true)
    const name = new TextDecoder().decode(bytes.slice(pos + 30, pos + 30 + nameLength))
    output.set(name, new TextDecoder().decode(bytes.slice(pos + 30 + nameLength, pos + 30 + nameLength + dataLength)))
    pos += 30 + nameLength + dataLength
  }
  assert.equal(view.getUint32(pos, true), 0x02014b50)
  const footer = bytes.byteLength - 22
  assert.equal(view.getUint32(footer, true), 0x06054b50)
  assert.equal(view.getUint16(footer + 10, true), output.size)
  return output
}

test('ZIP contains main file, nested files, folders, and empty folders', () => {
  const doc = document({
    main: 'console.log("main")',
    folders: [
      ['a', item({ name: 'src', parentId: null })],
      ['b', item({ name: 'components', parentId: 'a' })],
      ['c', item({ name: 'empty', parentId: null })],
    ],
    files: [
      ['1', item({ name: 'app.js', folderId: 'b', content: { toString: () => 'const value = 123' } })],
      ['2', item({ name: 'readme.md', content: { toString: () => '# Hello' } })],
    ],
  })
  assert.deepEqual([...decode(createWorkspaceZip(doc, 'main.js'))].sort(), [
    ['empty/', ''], ['main.js', 'console.log("main")'], ['readme.md', '# Hello'],
    ['src/', ''], ['src/components/', ''], ['src/components/app.js', 'const value = 123'],
  ])
})

test('ZIP includes the latest content and Unicode names', () => {
  let text = 'previous'
  const doc = document({ files: [['1', item({ name: 'বাংলা.txt', content: { toString: () => text } })]] })
  text = 'নতুন content 🐱'
  const entries = decode(createWorkspaceZip(doc, 'main.py'))
  assert.equal(entries.get('বাংলা.txt'), 'নতুন content 🐱')
})

test('ZIP refuses missing folder, duplicate main file and invalid names', () => {
  assert.throws(() => createWorkspaceZip(document({ files: [
    ['1', item({ name: 'x.py', folderId: 'missing', content: { toString: () => 'x' } })],
  ] }), 'main.py'), /missing folder/)
  assert.throws(() => createWorkspaceZip(document({ files: [
    ['1', item({ name: 'MAIN.JS', content: { toString: () => '' } })],
  ] }), 'main.js'), /same export path/)
  assert.throws(() => createWorkspaceZip(document({ folders: [
    ['1', item({ name: '../bad' })],
  ] }), 'main.js'), /invalid name/)
})

test('ZIP refuses cyclic folders', () => {
  const doc = document({ folders: [
    ['a', item({ name: 'a', parentId: 'b' })],
    ['b', item({ name: 'b', parentId: 'a' })],
  ] })
  assert.throws(() => createWorkspaceZip(doc, 'main.js'), /Invalid folder structure/)
})
