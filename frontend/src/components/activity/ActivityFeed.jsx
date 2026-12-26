import { useEffect, useState } from 'react'
import { Check, Mail, RefreshCw, Users, X } from 'lucide-react'
import { toast } from 'react-toastify'
import { getActivity, getMemberActivity } from '../services/activityService'
import { acceptJoinRequest, getPendingJoinRequests, rejectJoinRequest } from '../services/joinRequestService'
import ActivityList from './ActivityList.jsx'
import MemberActivitySection from './MemberActivitySection.jsx'

// Feature 13f: the dashboard's "Recent Activity" tab. Every row names its room,
// and the filter narrows it down to one room.
const ActivityFeed = ({ onOpenRoom }) => {
  const [room, setRoom] = useState('') // '' = all rooms
  const [reload, setReload] = useState(0)
  const [rooms, setRooms] = useState([]) // for the filter
  const [loaded, setLoaded] = useState({ key: null, items: [], error: null })
  const [memberLoaded, setMemberLoaded] = useState({ key: null, members: [], summary: null, error: '' })
  const [requests, setRequests] = useState([])
  const [requestError, setRequestError] = useState('')
  const [decision, setDecision] = useState(null)
  const [reviewing, setReviewing] = useState(false)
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

  useEffect(() => {
    let cancelled = false
    const refreshRequests = () => {
      getPendingJoinRequests()
        .then((items) => {
          if (!cancelled) {
            setRequests(items)
            setRequestError('')
          }
        })
        .catch((err) => {
          if (!cancelled) setRequestError(err.message || 'Could not load join requests')
        })
    }
    refreshRequests()
    const timer = window.setInterval(refreshRequests, 5000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [])

  const confirmReview = async () => {
    if (!decision || reviewing) return
    setReviewing(true)
    try {
      if (decision.action === 'accept') {
        await acceptJoinRequest(decision.request.room_slug, decision.request.id)
        toast.success(`${decision.request.name} can now enter "${decision.request.room_name}"`)
      } else {
        await rejectJoinRequest(decision.request.room_slug, decision.request.id)
        toast.success(`Rejected ${decision.request.name}'s request`)
      }
      setRequests((current) => current.filter((item) => item.id !== decision.request.id))
      setDecision(null)
      setReload((n) => n + 1)
    } catch (err) {
      toast.error(err.message || 'Could not review the join request')
    } finally {
      setReviewing(false)
    }
  }

  const loading = loaded.key !== key
  const roomName = rooms.find((r) => r.slug === room)?.name

  return (
    <>
      <section className="mb-6 rounded-xl border border-orange-400/25 bg-orange-400/[0.05] p-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Room access requests</h2>
            <p className="mt-1 text-sm text-gray-400">
              Accept or reject requests before anyone can enter your rooms.
            </p>
          </div>
          {requests.length > 0 && (
            <span className="rounded-full bg-orange-400 px-2.5 py-1 text-xs font-bold text-[#1a1208]">
              {requests.length} pending
            </span>
          )}
        </div>
        {requestError && <p role="alert" className="mt-3 text-sm text-red-300">{requestError}</p>}
        {!requestError && requests.length === 0 ? (
          <p className="mt-4 rounded-lg border border-white/10 bg-black/10 px-4 py-5 text-center text-sm text-gray-400">
            No pending room access requests.
          </p>
        ) : (
          <div className="mt-4 space-y-3">
            {requests.map((request) => (
              <article key={request.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 bg-[#0d0f1a] p-4">
                <div className="min-w-0">
                  <p className="font-medium text-white">New room access request</p>
                  <p className="mt-1 truncate text-sm text-gray-200">
                    {request.name} <span className="text-gray-500">({request.email})</span>
                  </p>
                  <p className="mt-1 text-xs text-gray-400">
                    {request.room_name} · {request.requested_role === 'editor' ? 'Editor' : 'Viewer'} · {new Date(request.requested_at).toLocaleString()}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setDecision({ request, action: 'accept' })}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-400"
                  >
                    <Check size={14} /> Accept
                  </button>
                  <button
                    type="button"
                    onClick={() => setDecision({ request, action: 'reject' })}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/30 px-3 py-2 text-xs font-semibold text-red-300 hover:bg-red-500/10"
                  >
                    <X size={14} /> Reject
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {decision && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <section role="dialog" aria-modal="true" className="w-full max-w-md rounded-xl border border-white/10 bg-[#10121e] p-5 shadow-2xl">
            <h2 className="text-lg font-semibold">
              {decision.action === 'accept' ? 'Accept access request?' : 'Reject access request?'}
            </h2>
            <p className="mt-2 text-sm text-gray-300">
              {decision.action === 'accept'
                ? `${decision.request.name} (${decision.request.email}) will be added to "${decision.request.room_name}" as a ${decision.request.requested_role}.`
                : `${decision.request.name} (${decision.request.email}) will not be able to enter "${decision.request.room_name}" with this request.`}
            </p>
            <p className="mt-2 flex items-center gap-1.5 text-xs text-sky-300">
              <Mail size={12} /> {decision.request.email}
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" disabled={reviewing} onClick={() => setDecision(null)} className="rounded-lg border border-white/15 px-4 py-2 text-sm text-gray-300">
                Cancel
              </button>
              <button type="button" disabled={reviewing} onClick={confirmReview} className={`rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${decision.action === 'accept' ? 'bg-emerald-500' : 'bg-red-500'}`}>
                {reviewing ? 'Saving...' : decision.action === 'accept' ? 'Confirm accept' : 'Confirm reject'}
              </button>
            </div>
          </section>
        </div>
      )}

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
