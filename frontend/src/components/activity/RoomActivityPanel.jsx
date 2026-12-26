import { useCallback, useEffect, useState } from 'react'
import { Activity, Clock, RefreshCw, Table2, Users, X } from 'lucide-react'
import { getActivity, getMemberActivity } from '../services/activityService'
import ActivityList from './ActivityList.jsx'
import MemberActivitySection from './MemberActivitySection.jsx'

const REFRESH_MS = 5000 // new changes and online statuses show up while the panel is open

// Feature 13f: this room's activity, live member status table, per-member panels, and owner controls
const RoomActivityPanel = ({ slug, isOwner = false, onPendingCountChange, onClose }) => {
  const [view, setView] = useState('status') // 'status' | 'panels' | 'timeline'
  const [feed, setFeed] = useState({ items: null, error: null })
  const [memberData, setMemberData] = useState({ members: [], summary: null, error: '', loading: true })
  const [refreshing, setRefreshing] = useState(false)

  const loadAll = useCallback(async ({ manual = false } = {}) => {
    if (manual) setRefreshing(true)
    try {
      const [activityRes, memberRes] = await Promise.allSettled([
        getActivity({ room: slug }),
        getMemberActivity({ room: slug }),
      ])

      if (activityRes.status === 'fulfilled') {
        setFeed({ items: activityRes.value.items, error: null })
      } else {
        setFeed((old) => ({
          ...old,
          error: activityRes.reason?.message || 'Could not load the activity',
        }))
      }

      if (memberRes.status === 'fulfilled') {
        const data = memberRes.value
        setMemberData({
          members: data.members || [],
          summary: data.summary || null,
          error: '',
          loading: false,
        })
        if (isOwner && onPendingCountChange) {
          onPendingCountChange(data.summary?.pending_count ?? 0)
        }
      } else {
        setMemberData((old) => ({
          ...old,
          error: memberRes.reason?.message || 'Could not load member status',
          loading: false,
        }))
      }
    } finally {
      if (manual) setRefreshing(false)
    }
  }, [slug, isOwner, onPendingCountChange])

  useEffect(() => {
    const initial = setTimeout(() => loadAll(), 0)
    const timer = setInterval(() => loadAll(), REFRESH_MS)
    return () => {
      clearTimeout(initial)
      clearInterval(timer)
    }
  }, [loadAll])

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const pendingCount = memberData.summary?.pending_count ?? 0
  const onlineCount = memberData.summary?.online_count ?? 0

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-[2px]"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label="Room activity and members"
        className="flex h-full w-full max-w-3xl flex-col border-l border-white/15 bg-[#10121e] shadow-2xl"
      >
        <div className="border-b border-white/10 p-5 pb-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
                <Activity size={18} className="text-orange-300" /> Activity & Members
              </h2>
              <p className="mt-1 text-sm text-gray-400">
                Live member status, per-member activity panels, emails{isOwner ? ', join approvals, and removal controls' : ''}.
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => loadAll({ manual: true })}
                title="Refresh"
                aria-label="Refresh room activity"
                className="rounded-lg border border-white/10 p-2 text-gray-300 hover:bg-white/10 hover:text-white"
              >
                <RefreshCw size={15} className={refreshing ? 'animate-spin' : ''} />
              </button>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close activity"
                className="rounded-lg p-2 text-gray-400 hover:bg-white/10 hover:text-white"
              >
                <X size={18} />
              </button>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setView('status')}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                view === 'status'
                  ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                  : 'border-white/10 bg-white/[0.03] text-gray-300 hover:bg-white/[0.07]'
              }`}
            >
              <Table2 size={14} /> Status Table
              {onlineCount > 0 && (
                <span className="rounded-full bg-emerald-400/20 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                  {onlineCount} live
                </span>
              )}
              {isOwner && pendingCount > 0 && (
                <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[10px] font-bold text-[#1a1208]">
                  {pendingCount} pending
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => setView('panels')}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                view === 'panels'
                  ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                  : 'border-white/10 bg-white/[0.03] text-gray-300 hover:bg-white/[0.07]'
              }`}
            >
              <Users size={14} /> Member Panels
            </button>
            <button
              type="button"
              onClick={() => setView('timeline')}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                view === 'timeline'
                  ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                  : 'border-white/10 bg-white/[0.03] text-gray-300 hover:bg-white/[0.07]'
              }`}
            >
              <Clock size={14} /> Full Timeline
            </button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {view === 'status' && (
            <MemberActivitySection
              members={memberData.members}
              summary={memberData.summary}
              loading={memberData.loading}
              error={memberData.error}
              showRoom={false}
              compact
              defaultView="table"
              onChanged={() => loadAll({ manual: true })}
            />
          )}

          {view === 'panels' && (
            <MemberActivitySection
              members={memberData.members}
              summary={memberData.summary}
              loading={memberData.loading}
              error={memberData.error}
              showRoom={false}
              defaultView="both"
              onChanged={() => loadAll({ manual: true })}
            />
          )}

          {view === 'timeline' && (
            <>
              {feed.error && !feed.items ? (
                <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
                  {feed.error}
                </p>
              ) : feed.items === null ? (
                <p className="py-10 text-center text-sm text-gray-400">Loading activity…</p>
              ) : (
                <ActivityList
                  items={feed.items}
                  showRoom={false}
                  emptyText="Nothing has happened here yet."
                />
              )}
            </>
          )}
        </div>
      </section>
    </div>
  )
}

export default RoomActivityPanel
