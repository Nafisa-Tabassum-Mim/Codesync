import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, Download, FilePlus2, LifeBuoy, Trash2 } from 'lucide-react'
import {
  addRecoveredAsFiles,
  changedRecoveredFiles,
  deleteRecoveredEdits,
  downloadRecoveredZip,
  loadRecoveredEdits,
} from './recoveredEdits.js'

// Feature 9: offline edits kept on this device because the room was restored
// while this browser was away. Shown above the editor until the user deletes them.
export default function RecoveredEdits({ slug, ydoc, mainFileName, isLive, isViewer = false }) {
  const [saved, setSaved] = useState(() => loadRecoveredEdits(slug))
  const [open, setOpen] = useState(true)
  const [message, setMessage] = useState('')

  // compare with the room only once we hold the room's current code
  const changed = useMemo(
    () => (saved && isLive ? changedRecoveredFiles(saved.doc, ydoc, mainFileName) : null),
    [saved, isLive, ydoc, mainFileName],
  )

  // nothing differs from the room: there is nothing to recover
  useEffect(() => {
    if (changed && changed.length === 0) deleteRecoveredEdits(slug)
  }, [changed, slug])

  if (!saved || !changed || changed.length === 0) return null

  const count = `${changed.length} changed file${changed.length === 1 ? '' : 's'}`

  const addAsFiles = () => {
    const { added, failed } = addRecoveredAsFiles(ydoc, changed)
    setMessage(
      [added.length ? `Added ${added.join(', ')}.` : '', failed.length ? `Not added: ${failed.join('; ')}` : '']
        .filter(Boolean)
        .join(' '),
    )
  }

  const download = () => {
    try {
      downloadRecoveredZip(saved.doc, mainFileName, slug)
    } catch (error) {
      setMessage(error.message)
    }
  }

  const remove = () => {
    if (!window.confirm('Delete your recovered edits from this device? This cannot be undone.')) return
    deleteRecoveredEdits(slug)
    setSaved(null)
  }

  if (!open) {
    return (
      <div className="flex justify-end border-b border-white/10 bg-amber-400/5 px-3 py-1">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="flex items-center gap-1.5 rounded px-2 py-1 text-xs text-amber-200 hover:bg-amber-400/10"
        >
          <LifeBuoy size={13} /> Recovered edits ({changed.length})
        </button>
      </div>
    )
  }

  return (
    <div role="status" className="border-b border-amber-400/30 bg-amber-400/10 px-4 py-3 text-sm text-amber-50">
      <p className="flex items-center gap-2 font-medium">
        <LifeBuoy size={15} className="text-amber-300" />
        This room was restored while you were offline.
      </p>
      <p className="mt-1 text-xs text-amber-100/80">
        Your offline edits ({count}, saved {new Date(saved.savedAt).toLocaleString()}) were kept on this
        device and not added to the room.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        {!isViewer && (
          <button type="button" onClick={addAsFiles} className="flex items-center gap-1.5 rounded-lg bg-amber-400 px-3 py-1.5 text-xs font-semibold text-[#1a1208] hover:bg-amber-300">
            <FilePlus2 size={13} /> Add as new files
          </button>
        )}
        <button type="button" onClick={download} className="flex items-center gap-1.5 rounded-lg border border-amber-300/40 px-3 py-1.5 text-xs text-amber-100 hover:bg-amber-400/10">
          <Download size={13} /> Download .zip
        </button>
        <button type="button" onClick={() => setOpen(false)} className="flex items-center gap-1.5 rounded-lg border border-white/15 px-3 py-1.5 text-xs text-gray-200 hover:bg-white/10">
          <ChevronDown size={13} /> Hide
        </button>
        <button type="button" onClick={remove} className="flex items-center gap-1.5 rounded-lg border border-white/15 px-3 py-1.5 text-xs text-gray-300 hover:border-red-400/50 hover:text-red-300">
          <Trash2 size={13} /> Delete
        </button>
      </div>
      {message && <p className="mt-2 text-xs text-amber-100">{message}</p>}
    </div>
  )
}
