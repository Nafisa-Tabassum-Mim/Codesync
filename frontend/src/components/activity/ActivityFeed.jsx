import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { getActivity } from '../services/activityService'
import ActivityList from './ActivityList.jsx'

// Feature 13f: the dashboard's "Recent Activity" tab. Every row names its room,
// and the filter narrows it down to one room.
const ActivityFeed = ({ onOpenRoom }) => {
  const [room, setRoom] = useState('') // '' = all rooms
  const [reload, setReload] = useState(0)
  const [rooms, setRooms] = useState([]) // for the filter
  const [loaded, setLoaded] = useState({ key: null, items: [], error: null })
  const key = `${room}|${reload}`

  useEffect(() => {
    let cancelled = false
    getActivity({ room: room || undefined })
      .then((feed) => {
        if (cancelled) return
        setLoaded({ key, items: feed.items, error: null })
        if (!room) setRooms(feed.rooms)
      })
      .catch((err) => {
        if (!cancelled) setLoaded({ key, items: [], error: err.message || 'Could not load the activity' })
      })
    return () => {
      cancelled = true
    }
  }, [key, room])

  const loading = loaded.key !== key
  const roomName = rooms.find((r) => r.slug === room)?.name

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Recent Activity</h1>
          <p className="mt-1 text-sm text-gray-400">
            Who changed what in the rooms you own or joined: edited, added, renamed and deleted files,
            language changes, saved and restored versions, and who joined.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="activity-room" className="sr-only">
            Room
          </label>
          <select
            id="activity-room"
            value={room}
            onChange={(e) => setRoom(e.target.value)}
            className="max-w-[16rem] rounded-lg border border-white/15 bg-[#10121e] px-3 py-2 text-sm text-gray-200 outline-none focus:border-orange-400/60"
          >
            <option value="">All rooms</option>
            {rooms.map((r) => (
              <option key={r.slug} value={r.slug}>
                {r.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setReload((n) => n + 1)}
            title="Refresh"
            aria-label="Refresh activity"
            className="rounded-lg border border-white/15 p-2 text-gray-300 hover:border-orange-400/50 hover:text-orange-200"
          >
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>
      </div>

      <div className="mt-5">
        {loaded.error ? (
          <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
            {loaded.error}
          </p>
        ) : loading && loaded.key === null ? (
          <p className="py-10 text-center text-sm text-gray-400">Loading activity…</p>
        ) : (
          <ActivityList
            items={loaded.items}
            showRoom={!room}
            onOpenRoom={onOpenRoom}
            emptyText={roomName ? `Nothing has happened in "${roomName}" yet.` : 'No activity yet.'}
          />
        )}
      </div>
    </>
  )
}

export default ActivityFeed
