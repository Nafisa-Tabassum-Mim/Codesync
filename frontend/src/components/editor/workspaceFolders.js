import * as Y from 'yjs'
import { getWorkspaceFiles } from './workspaceFiles.js'

export const MAX_WORKSPACE_FOLDERS = 40
export const MAX_FOLDER_DEPTH = 6

export function getWorkspaceFolders(ydoc) {
  return ydoc.getMap('workspaceFolders')
}

function cleanName(value) {
  const name = String(value ?? '').trim()
  if (!name || name.length > 100 || name === '.' || name === '..' ||
    // eslint-disable-next-line no-control-regex -- block invisible characters in names
    /[\\/:*?"<>|\x00-\x1f]/.test(name) || name.endsWith('.')) {
    throw new Error('Enter a valid folder name (maximum 100 characters).')
  }
  return name
}

function requireFolder(folders, id) {
  const folder = folders.get(id)
  if (!folder) throw new Error('This folder no longer exists.')
  return folder
}

function folderChain(folders, parentId) {
  const seen = new Set()
  const chain = []
  let current = parentId
  while (current !== null && current !== undefined) {
    if (seen.has(current)) throw new Error('Invalid folder structure.')
    seen.add(current)
    const folder = requireFolder(folders, current)
    chain.unshift({ id: current, name: folder.get('name') })
    current = folder.get('parentId') ?? null
  }
  return chain
}

function ensureUnique(ydoc, folders, name, parentId, exceptId = null) {
  const key = name.toLocaleLowerCase()
  for (const [id, folder] of folders.entries()) {
    if (id !== exceptId && (folder.get('parentId') ?? null) === parentId &&
      String(folder.get('name')).toLocaleLowerCase() === key) {
      throw new Error('A folder with this name already exists here.')
    }
  }
  for (const file of getWorkspaceFiles(ydoc).values()) {
    if ((file.get('folderId') ?? null) === parentId &&
      String(file.get('name')).toLocaleLowerCase() === key) {
      throw new Error('A file with this name already exists here.')
    }
  }
}

export function listWorkspaceFolders(ydoc) {
  const folders = getWorkspaceFolders(ydoc)
  return Array.from(folders.entries()).map(([id, folder]) => {
    const parentId = folder.get('parentId') ?? null
    const chain = folderChain(folders, parentId)
    return {
      id,
      name: folder.get('name'),
      parentId,
      depth: chain.length,
      path: [...chain.map((entry) => entry.name), folder.get('name')].join('/'),
    }
  }).sort((a, b) => a.path.localeCompare(b.path))
}

export function createWorkspaceFolder(ydoc, value, parentId = null) {
  const name = cleanName(value)
  const folders = getWorkspaceFolders(ydoc)
  if (folders.size >= MAX_WORKSPACE_FOLDERS) {
    throw new Error(`Only ${MAX_WORKSPACE_FOLDERS} folders are allowed per room.`)
  }
  if (folderChain(folders, parentId).length >= MAX_FOLDER_DEPTH) {
    throw new Error(`Folders can be nested up to ${MAX_FOLDER_DEPTH} levels.`)
  }
  ensureUnique(ydoc, folders, name, parentId)

  const id = crypto.randomUUID()
  const folder = new Y.Map()
  ydoc.transact(() => {
    folder.set('name', name)
    folder.set('parentId', parentId)
    folders.set(id, folder)
  })
  return id
}

export function renameWorkspaceFolder(ydoc, id, value) {
  const name = cleanName(value)
  const folders = getWorkspaceFolders(ydoc)
  const folder = requireFolder(folders, id)
  ensureUnique(ydoc, folders, name, folder.get('parentId') ?? null, id)
  if (folder.get('name') !== name) {
    ydoc.transact(() => folder.set('name', name))
  }
}

export function deleteWorkspaceFolder(ydoc, id) {
  const folders = getWorkspaceFolders(ydoc)
  requireFolder(folders, id)
  for (const folder of folders.values()) {
    if (folder.get('parentId') === id) {
      throw new Error('Delete the folders inside this folder first.')
    }
  }
  for (const file of getWorkspaceFiles(ydoc).values()) {
    if (file.get('folderId') === id) {
      throw new Error('Move or delete the files inside this folder first.')
    }
  }
  ydoc.transact(() => folders.delete(id))
}
