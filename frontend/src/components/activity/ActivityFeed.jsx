import { useEffect, useState } from 'react'
import { RefreshCw, Users } from 'lucide-react'
import { getActivity, getMemberActivity } from '../services/activityService'
import ActivityList from './ActivityList.jsx'
import MemberActivitySection from './MemberActivitySection.jsx'
import RoomAccessRequests from './RoomAccessRequests.jsx'

// #feature114 the dashboard's "Recent Activity" tab
const ActivityFeed = ({ onOpenRoom }) => {
  const [room, setRoom] = useState('') // '' = all rooms
  const [reload, setReload] = useState(0)
  const [rooms, setRooms] = useState([]) // for the filter
  const [loaded, setLoaded] = useState({ key: null, items: [], error: null })
  const [memberLoaded, setMemberLoaded] = useState({ key: null, members: [], summary: null, error: '' })
  const key = `${room}|${reload}`

  useEffect(() => {
    let cancelled = false
    Promise.allSettled([
      getActivity({ room: room || undefined }),
      getMemberActivity({ room: room || undefined }),
    ]).then(([feedRes, memberRes]) => {
      if (cancelled) return
      if (feedRes.status === 'fulfilled') {
        setLoaded({ key, items: feedRes.value.items, error: null })
        if (!room) setRooms(feedRes.value.rooms)
      } else {
        setLoaded({
          key,
          items: [],
          error: feedRes.reason?.message || 'Could not load the activity',
        })
      }

      if (memberRes.status === 'fulfilled') {
        setMemberLoaded({
          key,
          members: memberRes.value.members || [],
          summary: memberRes.value.summary || null,
          error: '',
        })
      } else {
        setMemberLoaded({
          key,
          members: [],
          summary: null,
          error: memberRes.reason?.message || 'Could not load member status',
        })
      }
    })
    return () => {
      cancelled = true
    }
  }, [key, room])

  const loading = loaded.key !== key
  const roomName = rooms.find((r) => r.slug === room)?.name

  return (
    <>
      <RoomAccessRequests onReviewed={() => setReload((n) => n + 1)} />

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

      {/* Member status table & per-member activity panels */}
      <section className="mt-8 border-t border-white/10 pt-6">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-xl font-bold text-white">
              <Users size={20} className="text-orange-300" /> Member Status & Activity Panels
            </h2>
            <p className="mt-1 text-sm text-gray-400">
              Track everyone&apos;s live status (online, offline, pending approval, removed), review emails for rooms you own, remove members, and inspect each member&apos;s activity panel.
            </p>
          </div>
        </div>

        <MemberActivitySection
          members={memberLoaded.members}
          summary={memberLoaded.summary}
          loading={memberLoaded.key !== key}
          error={memberLoaded.error}
          showRoom={!room}
          defaultView="both"
          onOpenRoom={onOpenRoom}
          onChanged={() => setReload((n) => n + 1)}
        />
      </section>
    </>
  )
}

export default ActivityFeed
