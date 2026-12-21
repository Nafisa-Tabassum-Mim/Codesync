// Feature 9: offline edits that could not be merged because the room was
// restored (Feature 15) while this browser was away. They are kept on this
// device, never sent to the room, until the user adds them back or deletes them.
import * as Y from 'yjs'
import { createWorkspaceFile } from './workspaceFiles.js'
import { createWorkspaceZip } from './workspaceZip.js'

const recoveredKey = (slug) => `codesync-recovered-${slug}`
const generationKey = (slug) => `codesync-room-generation-${slug}`
const unsyncedKey = (slug) => `codesync-unsynced-${slug}`

const toBase64 = (bytes) => {
  let s = ''
  for (const b of bytes) s += String.fromCharCode(b)
  return btoa(s)
}
const fromBase64 = (str) => Uint8Array.from(atob(str), (c) => c.charCodeAt(0))

function read(key) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function write(key, value) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
    return true
  } catch {
    return false // storage blocked or full
  }
}

// ---- which copy of the room this browser holds (see backend room_generations)
export const getKnownGeneration = (slug) => read(generationKey(slug))
export const setKnownGeneration = (slug, generation) => write(generationKey(slug), generation)

// ---- "this browser has edits the server may not have yet"
export const hasUnsyncedEdits = (slug) => read(unsyncedKey(slug)) === '1'
export const setUnsyncedEdits = (slug, value) => write(unsyncedKey(slug), value ? '1' : null)

// ---- the saved copy itself
export function saveRecoveredEdits(slug, ydoc) {
  const saved = { savedAt: new Date().toISOString(), update: toBase64(Y.encodeStateAsUpdate(ydoc)) }
  return write(recoveredKey(slug), JSON.stringify(saved))
}

export function loadRecoveredEdits(slug) {
  const raw = read(recoveredKey(slug))
  if (!raw) return null
  try {
    const { savedAt, update } = JSON.parse(raw)
    const doc = new Y.Doc()
    Y.applyUpdate(doc, fromBase64(update))
    return { savedAt, doc }
  } catch {
    write(recoveredKey(slug), null) // unreadable: nothing to offer
    return null
  }
}

export const deleteRecoveredEdits = (slug) => write(recoveredKey(slug), null)

// Files whose text in the saved copy differs from the room as it is now.
export function changedRecoveredFiles(recovered, current, mainFileName) {
  const changed = []
  const savedMain = recovered.getText('text').toString()
  if (savedMain && savedMain !== current.getText('text').toString()) {
    changed.push({ name: mainFileName, text: savedMain })
  }
  const nowFiles = current.getMap('workspaceFiles')
  recovered.getMap('workspaceFiles').forEach((file, id) => {
    const name = file.get('name')
    const text = file.get('content')?.toString() ?? ''
    if (typeof name !== 'string') return
    const now = nowFiles.get(id)
    if (!now || now.get('content')?.toString() !== text) changed.push({ name, text })
  })
  return changed
}

function recoveredName(name, taken) {
  const dot = name.lastIndexOf('.')
  const base = dot > 0 ? name.slice(0, dot) : name
  const ext = dot > 0 ? name.slice(dot) : ''
  for (let n = 1; ; n++) {
    const candidate = `${base} (recovered${n > 1 ? ` ${n}` : ''})${ext}`
    if (!taken.has(candidate.toLowerCase())) return candidate
  }
}

// "Add as new files": each changed file goes into the room's root as "<name> (recovered).<ext>".
export function addRecoveredAsFiles(current, files) {
  const taken = new Set()
  current.getMap('workspaceFiles').forEach((file) => taken.add(String(file.get('name')).toLowerCase()))
  const added = []
  const failed = []
  for (const file of files) {
    const name = recoveredName(file.name, taken)
    try {
      createWorkspaceFile(current, name, file.text)
      taken.add(name.toLowerCase())
      added.push(name)
    } catch (error) {
      failed.push(`${file.name}: ${error.message}`)
    }
  }
  return { added, failed }
}

// "Download": the whole saved copy, with its folders, as a .zip.
export function downloadRecoveredZip(recovered, mainFileName, slug) {
  const content = createWorkspaceZip(recovered, mainFileName)
  const url = URL.createObjectURL(new Blob([content], { type: 'application/zip' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `codesync-${String(slug).replace(/[^a-zA-Z0-9_-]/g, '_')}-recovered.zip`
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
