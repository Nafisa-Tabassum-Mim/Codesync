import { useEffect, useState } from 'react'
import { Activity, X } from 'lucide-react'
import { getActivity } from '../services/activityService'
import ActivityList from './ActivityList.jsx'

const REFRESH_MS = 5000 // new changes show up while the panel is open

// Feature 13f: this room's activity feed, opened from the "Activity" button
const RoomActivityPanel = ({ slug, onClose }) => {
  const [feed, setFeed] = useState({ items: null, error: null })

  useEffect(() => {
    let cancelled = false
    const load = () =>
      getActivity({ room: slug })
        .then((data) => !cancelled && setFeed({ items: data.items, error: null }))
        .catch((err) => !cancelled && setFeed((old) => ({ ...old, error: err.message || 'Could not load the activity' })))
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [slug])

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label="Room activity"
        className="flex h-full w-full max-w-sm flex-col border-l border-white/15 bg-[#10121e] p-5 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Activity size={18} /> Activity
          </h2>
          <button type="button" onClick={onClose} aria-label="Close activity" className="rounded p-2 hover:bg-white/10">
            <X size={18} />
          </button>
        </div>
        <p className="mt-2 text-sm text-gray-400">What happened in this room, newest first.</p>
        <div className="mt-5 min-h-0 flex-1 overflow-y-auto pr-1">
          {feed.error && !feed.items ? (
            <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">{feed.error}</p>
          ) : feed.items === null ? (
            <p className="py-10 text-center text-sm text-gray-400">Loading activity…</p>
          ) : (
            <ActivityList items={feed.items} showRoom={false} emptyText="Nothing has happened here yet." />
          )}
        </div>
      </section>
    </div>
  )
}

export default RoomActivityPanel
