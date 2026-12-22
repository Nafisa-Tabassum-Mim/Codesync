import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, FileCode2, FilePlus2, Folder, FolderInput, FolderPlus, Pencil, Trash2 } from 'lucide-react'
import {
  createWorkspaceFolder,
  deleteWorkspaceFolder,
  getWorkspaceFolders,
  listWorkspaceFolders,
  renameWorkspaceFolder,
} from './workspaceFolders.js'

export default function FolderTree({ ydoc, files, selectedFileId, onSelectFile, onCreateFile,
  onRenameFile, onDeleteFile, onMoveFile, isViewer = false }) {
  const [folders, setFolders] = useState([])
  const [collapsed, setCollapsed] = useState([])

  useEffect(() => {
    const shared = getWorkspaceFolders(ydoc)
    const refresh = () => setFolders(listWorkspaceFolders(ydoc))
    shared.observeDeep(refresh)
    refresh()
    return () => shared.unobserveDeep(refresh)
  }, [ydoc])

  const visible = useMemo(() => {
    const children = new Map()
    const nestedFiles = new Map()
    folders.forEach((folder) => {
      const key = folder.parentId ?? null
      if (!children.has(key)) children.set(key, [])
      children.get(key).push(folder)
    })
    files.forEach((file) => {
      if (file.folderId === null) return
      if (!nestedFiles.has(file.folderId)) nestedFiles.set(file.folderId, [])
      nestedFiles.get(file.folderId).push(file)
    })
    for (const group of children.values()) group.sort((a, b) => a.name.localeCompare(b.name))
    for (const group of nestedFiles.values()) group.sort((a, b) => a.name.localeCompare(b.name))
    const result = []
    const visit = (parentId, depth) => {
      for (const folder of children.get(parentId) ?? []) {
        const hasChildren = children.has(folder.id) || nestedFiles.has(folder.id)
        result.push({ kind: 'folder', ...folder, depth, hasChildren })
        if (!collapsed.includes(folder.id)) visit(folder.id, depth + 1)
      }
      if (parentId !== null) {
        for (const file of nestedFiles.get(parentId) ?? []) {
          result.push({ kind: 'file', ...file, depth })
        }
      }
    }
    visit(null, 0)
    return result
  }, [folders, files, collapsed])

  const run = (action) => {
    try {
      action()
    } catch (error) {
      window.alert(error.message)
    }
  }

  const create = (parentId = null) => {
    const name = window.prompt(parentId ? 'New subfolder name' : 'New folder name')
    if (name !== null) run(() => {
      createWorkspaceFolder(ydoc, name, parentId)
      setCollapsed((old) => old.filter((id) => id !== parentId))
    })
  }

  const rename = (folder) => {
    const name = window.prompt('Rename folder', folder.name)
    if (name !== null) run(() => renameWorkspaceFolder(ydoc, folder.id, name))
  }

  const remove = (folder) => {
    if (!window.confirm(`Delete empty folder "${folder.name}" for everyone in this room?`)) return
    run(() => deleteWorkspaceFolder(ydoc, folder.id))
  }

  return (
    <div className="mb-3 border-b border-white/10 pb-3">
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-semibold text-slate-300">Folders ({folders.length})</span>
        {!isViewer && (
          <button type="button" title="Create folder" aria-label="Create folder" onClick={() => create()}
            className="rounded p-1 text-slate-300 hover:bg-white/10 hover:text-white">
            <FolderPlus size={16} />
          </button>
        )}
      </div>
      {visible.map((entry) => entry.kind === 'folder' ? (
        <div key={entry.id} className="group flex min-w-0 items-center rounded hover:bg-white/10"
          style={{ paddingLeft: `${Math.min(entry.depth, 6) * 12}px` }}>
          <button type="button" title={`Toggle ${entry.name}`} aria-label={`Toggle ${entry.name}`}
            className="rounded p-1 text-slate-400" onClick={() => setCollapsed((old) =>
              old.includes(entry.id) ? old.filter((id) => id !== entry.id) : [...old, entry.id])}>
            {entry.hasChildren && collapsed.includes(entry.id) ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
          </button>
          <Folder size={14} className="shrink-0 text-orange-300" />
          <span className="min-w-0 flex-1 truncate px-1 text-xs" title={entry.path}>{entry.name}</span>
          {!isViewer && (
            <>
              <button type="button" title={`New file in ${entry.name}`} aria-label={`New file in ${entry.name}`}
                onClick={() => onCreateFile(entry.id)} className="rounded p-1 text-slate-300 hover:text-white">
                <FilePlus2 size={12} />
              </button>
              <button type="button" title={`New subfolder in ${entry.name}`} aria-label={`New subfolder in ${entry.name}`}
                onClick={() => create(entry.id)} className="rounded p-1 text-slate-300 hover:text-white">
                <FolderPlus size={12} />
              </button>
              <button type="button" title={`Rename ${entry.name}`} aria-label={`Rename ${entry.name}`}
                onClick={() => rename(entry)} className="rounded p-1 text-slate-300 hover:text-white">
                <Pencil size={12} />
              </button>
              <button type="button" title={`Delete ${entry.name}`} aria-label={`Delete ${entry.name}`}
                onClick={() => remove(entry)} className="rounded p-1 text-slate-300 hover:text-red-300">
                <Trash2 size={12} />
              </button>
            </>
          )}
        </div>
      ) : (
        <div key={entry.id} className={`group flex min-w-0 items-center rounded hover:bg-white/10 ${selectedFileId === entry.id ? 'bg-orange-400/15 text-orange-200' : ''}`}
          style={{ paddingLeft: `${Math.min(entry.depth, 6) * 12}px` }}>
          <button type="button" onClick={() => onSelectFile(entry.id)} className="flex min-w-0 flex-1 items-center gap-1 rounded px-1 py-1 text-left text-xs" title={entry.name}>
            <FileCode2 size={13} className="shrink-0" />
            <span className="truncate">{entry.name}</span>
          </button>
          {!isViewer && (
            <>
              <button type="button" onClick={() => onMoveFile(entry)} title={`Move ${entry.name}`} aria-label={`Move ${entry.name}`} className="rounded p-1 text-slate-300 hover:text-white">
                <FolderInput size={12} />
              </button>
              <button type="button" onClick={() => onRenameFile(entry)} title={`Rename ${entry.name}`} aria-label={`Rename ${entry.name}`} className="rounded p-1 text-slate-300 hover:text-white">
                <Pencil size={12} />
              </button>
              <button type="button" onClick={() => onDeleteFile(entry)} title={`Delete ${entry.name}`} aria-label={`Delete ${entry.name}`} className="rounded p-1 text-slate-300 hover:text-red-300">
                <Trash2 size={12} />
              </button>
            </>
          )}
        </div>
      ))}
      {!folders.length && <p className="px-1 text-[11px] text-slate-500">Create a folder to organize files.</p>}
    </div>
  )
}
