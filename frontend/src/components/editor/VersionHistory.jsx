import { useCallback, useEffect, useState } from 'react'
import { Clock3, RefreshCw, RotateCcw, Save, X } from 'lucide-react'
import { request } from '../services/apiClient'

export default function VersionHistory({ roomId, isOwner, onClose }) {
  const [versions, setVersions] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [restoring, setRestoring] = useState(null)
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const items = await request(`/rooms/${roomId}/versions`)
      setVersions(items)
      setMessage('')
    } catch (error) {
      setMessage(error.message)
    } finally {
      setLoading(false)
    }
  }, [roomId])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load the list when the panel opens
    refresh()
  }, [refresh])

  const saveVersion = async () => {
    setSaving(true)
    try {
      const result = await request(`/rooms/${roomId}/versions`, { method: 'POST' })
      await refresh()
      setMessage(result.saved ? 'Version saved.' : 'This version is already saved.')
    } catch (error) {
      setMessage(error.message)
    } finally {
      setSaving(false)
    }
  }

  const restore = async (versionId) => {
    if (!window.confirm(`Restore Version #${versionId}? The current code will be saved as a backup.`)) return
    setRestoring(versionId)
    setMessage('')
    try {
      const result = await request(`/rooms/${roomId}/versions/${versionId}/restore`, { method: 'POST' })
      if (result.restored) {
        window.location.reload()
        return
      }
      setMessage('This version is already the current version.')
    } catch (error) {
      setMessage(error.message)
    } finally {
      setRestoring(null)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60" role="presentation" onMouseDown={(e) => {
      if (e.target === e.currentTarget) onClose()
    }}>
      <section role="dialog" aria-modal="true" aria-label="Version history" className="flex h-full w-full max-w-sm flex-col border-l border-white/15 bg-[#10121e] p-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-lg font-semibold"><Clock3 size={18} /> Version History</h2>
          <button type="button" onClick={onClose} aria-label="Close history" className="rounded p-2 hover:bg-white/10"><X size={18} /></button>
        </div>
        <p className="mt-2 text-sm text-gray-400">Saved checkpoints for this room.</p>
        <div className="mt-5 flex gap-2">
          {isOwner && (
            <button type="button" disabled={saving} onClick={saveVersion} className="flex items-center gap-2 rounded-lg bg-orange-400 px-3 py-2 text-sm font-semibold text-[#1a1208] disabled:opacity-50">
              <Save size={15} /> {saving ? 'Saving...' : 'Save Version'}
            </button>
          )}
          <button type="button" onClick={refresh} disabled={loading} className="flex items-center gap-2 rounded-lg border border-white/20 px-3 py-2 text-sm text-gray-200 disabled:opacity-50">
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
        {message && <p role="status" className="mt-3 text-sm text-orange-200">{message}</p>}
        <div className="mt-5 min-h-0 flex-1 space-y-2 overflow-y-auto">
          {loading ? (
            <p className="text-sm text-gray-400">Loading versions...</p>
          ) : versions.length === 0 ? (
            <p className="text-sm text-gray-400">No saved versions yet.</p>
          ) : (
            versions.map((version) => (
              <div key={version.id} className="rounded-lg border border-white/10 bg-white/5 p-3">
                <p className="text-sm font-medium">Version #{version.id}</p>
                <p className="mt-1 text-xs text-gray-400">{new Date(version.created_at).toLocaleString()}</p>
                <p className="text-xs text-gray-500">{(version.size_bytes / 1024).toFixed(1)} KB</p>
                {isOwner && (
                  <button type="button" disabled={restoring !== null || saving} onClick={() => restore(version.id)} className="mt-2 flex items-center gap-2 rounded border border-orange-400/40 px-2 py-1 text-xs text-orange-200 disabled:opacity-50">
                    <RotateCcw size={13} /> {restoring === version.id ? 'Restoring...' : 'Restore'}
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}
