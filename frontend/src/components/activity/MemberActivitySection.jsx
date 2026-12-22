import { useMemo, useState } from 'react'
import {
  Check,
  Crown,
  Mail,
  MessageSquare,
  Pencil,
  RotateCcw,
  Search,
  UserMinus,
  Users,
  X,
} from 'lucide-react'
import { toast } from 'react-toastify'
import { allowMemberBack, removeMember } from '../services/memberService'
import { acceptJoinRequest, rejectJoinRequest } from '../services/joinRequestService'
import ActivityList from './ActivityList.jsx'
import { timeAgo } from './activityText.js'

const STATUS_META = {
  online: {
    label: 'Online',
    dot: 'bg-emerald-400 animate-pulse',
    badge: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300',
  },
  offline: {
    label: 'Offline',
    dot: 'bg-gray-500',
    badge: 'border-white/15 bg-white/5 text-gray-300',
  },
  pending: {
    label: 'Pending approval',
    dot: 'bg-amber-400 animate-pulse',
    badge: 'border-amber-400/35 bg-amber-400/10 text-amber-200',
  },
  removed: {
    label: 'Removed',
    dot: 'bg-red-400',
    badge: 'border-red-400/30 bg-red-500/10 text-red-300',
  },
}

const ROLE_BADGE = {
  owner: 'bg-orange-400/15 text-orange-300 border-orange-400/30',
  editor: 'bg-sky-400/15 text-sky-300 border-sky-400/30',
  viewer: 'bg-white/10 text-gray-300 border-white/15',
  removed: 'bg-red-500/10 text-red-300 border-red-400/30',
}

const FILTER_TABS = [
  { id: 'all', label: 'All' },
  { id: 'online', label: 'Online' },
  { id: 'offline', label: 'Offline' },
  { id: 'pending', label: 'Pending' },
  { id: 'removed', label: 'Removed' },
]

function initials(name = '?') {
  const parts = String(name).trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

function fileOpsCount(stats) {
  if (!stats) return 0
  return (stats.file_created || 0) + (stats.file_renamed || 0) + (stats.file_deleted || 0)
}

function versionOpsCount(stats) {
  if (!stats) return 0
  return (stats.version_saved || 0) + (stats.version_restored || 0)
}

const MemberActivitySection = ({
  members = [],
  summary,
  loading = false,
  error = '',
  showRoom = false,
  compact = false,
  onChanged,
  onOpenRoom,
  defaultView = 'both', // 'table' | 'panels' | 'both'
}) => {
  const [statusFilter, setStatusFilter] = useState('all')
  const [query, setQuery] = useState('')
  const [selectedKey, setSelectedKey] = useState(null)
  const [confirmAction, setConfirmAction] = useState(null) // { type: 'remove'|'allow'|'accept'|'reject', member }
  const [busy, setBusy] = useState(false)

  const counts = summary || {
    total_members: members.filter((m) => m.status === 'online' || m.status === 'offline').length,
    online_count: members.filter((m) => m.status === 'online').length,
    offline_count: members.filter((m) => m.status === 'offline').length,
    pending_count: members.filter((m) => m.status === 'pending').length,
    removed_count: members.filter((m) => m.status === 'removed').length,
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return members.filter((m) => {
      if (statusFilter !== 'all' && m.status !== statusFilter) return false
      if (!q) return true
      return (
        String(m.name || '').toLowerCase().includes(q) ||
        String(m.email || '').toLowerCase().includes(q) ||
        String(m.room?.name || '').toLowerCase().includes(q) ||
        String(m.role || '').toLowerCase().includes(q)
      )
    })
  }, [members, statusFilter, query])

  const panelsToShow = useMemo(() => {
    if (defaultView === 'table') {
      return selectedKey ? filtered.filter((m) => m.key === selectedKey) : []
    }
    if (selectedKey) {
      const hit = filtered.find((m) => m.key === selectedKey)
      if (hit) return [hit]
    }
    return filtered
  }, [filtered, selectedKey, defaultView])

  const runConfirmedAction = async () => {
    if (!confirmAction || busy) return
    const { type, member } = confirmAction
    const slug = member.room?.slug
    if (!slug) return
    setBusy(true)
    try {
      if (type === 'remove') {
        await removeMember(slug, member.user_id)
        toast.success(`Removed ${member.name} from "${member.room.name}"`)
      } else if (type === 'allow') {
        await allowMemberBack(slug, member.user_id)
        toast.success(`${member.name} can request to rejoin "${member.room.name}"`)
      } else if (type === 'accept') {
        await acceptJoinRequest(slug, member.request_id)
        toast.success(`Accepted ${member.name} (${member.email}) into "${member.room.name}"`)
      } else if (type === 'reject') {
        await rejectJoinRequest(slug, member.request_id)
        toast.success(`Rejected ${member.name}'s request`)
      }
      setConfirmAction(null)
      onChanged?.()
    } catch (err) {
      toast.error(err.message || 'Action failed')
    } finally {
      setBusy(false)
    }
  }

  const renderActions = (member) => {
    if (!member.can_manage || member.is_owner) return null
    if (member.status === 'pending') {
      return (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setConfirmAction({ type: 'accept', member })}
            className="inline-flex items-center gap-1 rounded-md bg-emerald-500 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-400"
          >
            <Check size={12} /> Accept
          </button>
          <button
            type="button"
            onClick={() => setConfirmAction({ type: 'reject', member })}
            className="inline-flex items-center gap-1 rounded-md border border-red-400/35 px-2.5 py-1 text-[11px] font-semibold text-red-300 hover:bg-red-500/15"
          >
            <X size={12} /> Reject
          </button>
        </div>
      )
    }
    if (member.status === 'removed') {
      return (
        <button
          type="button"
          onClick={() => setConfirmAction({ type: 'allow', member })}
          className="inline-flex items-center gap-1 rounded-md border border-emerald-400/35 px-2.5 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/15"
        >
          <RotateCcw size={11} /> Allow back
        </button>
      )
    }
    return (
      <button
        type="button"
        onClick={() => setConfirmAction({ type: 'remove', member })}
        className="inline-flex items-center gap-1 rounded-md border border-red-400/35 px-2.5 py-1 text-[11px] font-medium text-red-300 hover:bg-red-500/15"
      >
        <UserMinus size={11} /> Remove
      </button>
    )
  }

  const filterCount = (id) => {
    if (id === 'all') return members.length
    if (id === 'online') return counts.online_count
    if (id === 'offline') return counts.offline_count
    if (id === 'pending') return counts.pending_count
    if (id === 'removed') return counts.removed_count
    return 0
  }

  return (
    <div className="space-y-5">
      {/* Status summary + filter controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {FILTER_TABS.map((tab) => {
            const count = filterCount(tab.id)
            if (tab.id === 'removed' && count === 0 && statusFilter !== 'removed') return null
            const active = statusFilter === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                  active
                    ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                    : 'border-white/10 bg-white/[0.03] text-gray-300 hover:bg-white/[0.07]'
                }`}
              >
                {tab.label}
                <span className={`rounded-full px-1.5 py-0.2 text-[10px] ${active ? 'bg-orange-400/25 text-orange-100' : 'bg-white/10 text-gray-400'}`}>
                  {count}
                </span>
              </button>
            )
          })}
        </div>

        <div className="relative w-full sm:w-56">
          <Search
            size={14}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gray-500"
          />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by name or email…"
            aria-label="Filter members"
            className="w-full rounded-lg border border-white/10 bg-black/30 py-1.5 pl-8 pr-3 text-xs text-white placeholder-gray-500 outline-none focus:border-orange-400"
          />
        </div>
      </div>

      {error && (
        <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          {error}
        </p>
      )}

      {loading && members.length === 0 ? (
        <p className="py-10 text-center text-sm text-gray-400">Loading member status…</p>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-dashed border-white/15 py-10 text-center">
          <Users size={22} className="mx-auto text-gray-500" />
          <p className="mt-2 text-sm text-gray-400">No people match this filter.</p>
        </div>
      ) : (
        <>
          {/* Member status table */}
          {(defaultView === 'table' || defaultView === 'both') && (
            <div className="overflow-x-auto rounded-xl border border-white/10 bg-[#0c0e19]">
              <table className="w-full min-w-[540px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-white/10 bg-white/[0.03] text-[11px] uppercase tracking-wider text-gray-400">
                    <th className="px-3.5 py-2.5 font-semibold">Member & Email</th>
                    {showRoom && <th className="px-3 py-2.5 font-semibold">Room</th>}
                    <th className="px-3 py-2.5 font-semibold">Role</th>
                    <th className="px-3 py-2.5 font-semibold">Status</th>
                    <th className="px-3 py-2.5 font-semibold">Activity</th>
                    <th className="px-3 py-2.5 font-semibold">Last Active</th>
                    <th className="px-3.5 py-2.5 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {filtered.map((m) => {
                    const meta = STATUS_META[m.status] ?? STATUS_META.offline
                    const isSelected = selectedKey === m.key
                    return (
                      <tr
                        key={m.key}
                        className={`transition ${
                          isSelected ? 'bg-orange-400/[0.07]' : 'hover:bg-white/[0.025]'
                        }`}
                      >
                        <td className="px-3.5 py-2.5">
                          <button
                            type="button"
                            onClick={() => setSelectedKey(isSelected ? null : m.key)}
                            className="flex items-center gap-2.5 text-left"
                          >
                            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-orange-400/15 text-[11px] font-bold text-orange-200 ring-1 ring-orange-400/25">
                              {initials(m.name)}
                            </span>
                            <span className="min-w-0">
                              <span className="flex items-center gap-1.5 font-semibold text-white">
                                <span className="truncate">{m.name}</span>
                                {m.is_owner && <Crown size={11} className="shrink-0 text-orange-300" />}
                              </span>
                              {m.email ? (
                                <span className="flex items-center gap-1 truncate text-[11px] text-sky-300/90">
                                  <Mail size={10} className="shrink-0" />
                                  {m.email}
                                </span>
                              ) : (
                                <span className="text-[10px] text-gray-500">Email visible to owner</span>
                              )}
                            </span>
                          </button>
                        </td>

                        {showRoom && (
                          <td className="px-3 py-2.5">
                            <button
                              type="button"
                              onClick={() => onOpenRoom?.(m.room.slug)}
                              className="max-w-[9rem] truncate rounded-full bg-white/10 px-2 py-0.5 text-[11px] text-gray-200 hover:bg-orange-400/20 hover:text-orange-200"
                            >
                              {m.room.name}
                            </button>
                          </td>
                        )}

                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
                              ROLE_BADGE[m.role] ?? ROLE_BADGE.viewer
                            }`}
                          >
                            {m.status === 'pending' ? `Req: ${m.role}` : m.role}
                          </span>
                        </td>

                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.badge}`}
                          >
                            <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
                            {meta.label}
                          </span>
                        </td>

                        <td className="px-3 py-2.5 text-gray-300">
                          <span className="inline-flex items-center gap-2 whitespace-nowrap">
                            <span title="Edits" className="inline-flex items-center gap-0.5">
                              <Pencil size={10} className="text-orange-300" />
                              {m.stats?.edited ?? 0}
                            </span>
                            <span title="Chat messages" className="inline-flex items-center gap-0.5">
                              <MessageSquare size={10} className="text-sky-300" />
                              {m.stats?.messages ?? 0}
                            </span>
                          </span>
                        </td>

                        <td
                          className="whitespace-nowrap px-3 py-2.5 text-gray-400"
                          title={m.last_active_at ? new Date(m.last_active_at).toLocaleString() : undefined}
                        >
                          {m.last_active_at ? timeAgo(m.last_active_at) : '—'}
                        </td>

                        <td className="px-3.5 py-2.5">
                          <div className="flex items-center justify-end gap-1.5">
                            {renderActions(m)}
                            <button
                              type="button"
                              onClick={() => setSelectedKey(isSelected ? null : m.key)}
                              className={`rounded-md border px-2 py-1 text-[11px] transition ${
                                isSelected
                                  ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                                  : 'border-white/10 text-gray-300 hover:bg-white/10'
                              }`}
                            >
                              {isSelected ? 'Hide panel' : 'Activity'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Individual per-member activity panels */}
          {panelsToShow.length > 0 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">
                  {selectedKey ? 'Selected member activity panel' : `Member activity panels (${panelsToShow.length})`}
                </h3>
                {selectedKey && (
                  <button
                    type="button"
                    onClick={() => setSelectedKey(null)}
                    className="text-xs text-orange-300 hover:underline"
                  >
                    {defaultView === 'table' ? 'Close panel' : 'Show all panels'}
                  </button>
                )}
              </div>

              <div className={`grid gap-3 ${compact ? 'grid-cols-1' : 'grid-cols-1 xl:grid-cols-2'}`}>
                {panelsToShow.map((m) => {
                  const meta = STATUS_META[m.status] ?? STATUS_META.offline
                  const files = fileOpsCount(m.stats)
                  const versions = versionOpsCount(m.stats)
                  return (
                    <article
                      key={`panel-${m.key}`}
                      className="flex flex-col rounded-xl border border-white/10 bg-[#0d101d] p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="flex min-w-0 items-center gap-3">
                          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-orange-400/15 text-xs font-bold text-orange-200 ring-1 ring-orange-400/30">
                            {initials(m.name)}
                          </span>
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <h4 className="truncate text-sm font-semibold text-white">{m.name}</h4>
                              {m.is_owner && (
                                <span className="inline-flex items-center gap-1 rounded-full bg-orange-400/15 px-2 py-0.5 text-[10px] font-medium text-orange-300">
                                  <Crown size={10} /> Owner
                                </span>
                              )}
                              <span
                                className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium ${meta.badge}`}
                              >
                                <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
                                {meta.label}
                              </span>
                            </div>
                            <p className="mt-0.5 truncate text-xs text-sky-300/90">
                              {m.email || 'Email hidden (owner only)'}
                              {showRoom && m.room?.name ? (
                                <span className="text-gray-500"> · {m.room.name}</span>
                              ) : null}
                            </p>
                          </div>
                        </div>

                        {renderActions(m)}
                      </div>

                      {/* Stat chips */}
                      <div className="mt-3 grid grid-cols-4 gap-2 text-center text-[11px]">
                        <div className="rounded-lg border border-white/[0.07] bg-white/[0.025] py-1.5">
                          <p className="font-bold text-white">{m.stats?.edited ?? 0}</p>
                          <p className="text-[10px] text-gray-400">Edits</p>
                        </div>
                        <div className="rounded-lg border border-white/[0.07] bg-white/[0.025] py-1.5">
                          <p className="font-bold text-white">{files}</p>
                          <p className="text-[10px] text-gray-400">Files</p>
                        </div>
                        <div className="rounded-lg border border-white/[0.07] bg-white/[0.025] py-1.5">
                          <p className="font-bold text-white">{versions}</p>
                          <p className="text-[10px] text-gray-400">Versions</p>
                        </div>
                        <div className="rounded-lg border border-white/[0.07] bg-white/[0.025] py-1.5">
                          <p className="font-bold text-white">{m.stats?.messages ?? 0}</p>
                          <p className="text-[10px] text-gray-400">Messages</p>
                        </div>
                      </div>

                      {/* Member's personal activity stream */}
                      <div className="mt-3 max-h-56 overflow-y-auto pr-1">
                        {m.status === 'pending' ? (
                          <p className="rounded-lg border border-amber-400/20 bg-amber-400/[0.05] px-3 py-3 text-xs text-amber-200">
                            Waiting for owner approval since{' '}
                            {m.requested_at ? new Date(m.requested_at).toLocaleString() : 'recently'}.
                            Requested role: <span className="font-semibold capitalize">{m.role}</span>.
                          </p>
                        ) : (
                          <ActivityList
                            items={m.recent_activity || []}
                            showRoom={false}
                            emptyText="No recorded activity for this member yet."
                          />
                        )}
                      </div>
                    </article>
                  )
                })}
              </div>
            </div>
          )}
        </>
      )}

      {/* Confirmation dialog for owner actions */}
      {confirmAction && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/75 p-4"
          role="presentation"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) setConfirmAction(null)
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            className="w-full max-w-md rounded-xl border border-white/15 bg-[#10121e] p-5 shadow-2xl"
          >
            <h3 className="text-lg font-semibold text-white">
              {confirmAction.type === 'remove'
                ? `Remove ${confirmAction.member.name}?`
                : confirmAction.type === 'allow'
                  ? `Allow ${confirmAction.member.name} back?`
                  : confirmAction.type === 'accept'
                    ? `Accept ${confirmAction.member.name}?`
                    : `Reject ${confirmAction.member.name}?`}
            </h3>
            {confirmAction.member.email && (
              <p className="mt-1 flex items-center gap-1.5 text-xs text-sky-300">
                <Mail size={12} /> {confirmAction.member.email}
              </p>
            )}
            <p className="mt-3 text-sm text-gray-300">
              {confirmAction.type === 'remove'
                ? `They will immediately lose access to "${confirmAction.member.room.name}" and cannot rejoin until you allow them back.`
                : confirmAction.type === 'allow'
                  ? `They will be able to submit a new invitation request for "${confirmAction.member.room.name}".`
                  : confirmAction.type === 'accept'
                    ? `They will be added to "${confirmAction.member.room.name}" as a ${confirmAction.member.role} and enter immediately.`
                    : `They will not be allowed into "${confirmAction.member.room.name}" with this request.`}
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmAction(null)}
                className="rounded-lg border border-white/15 px-4 py-2 text-sm text-gray-300 hover:bg-white/5"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={runConfirmedAction}
                className={`rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${
                  confirmAction.type === 'accept' || confirmAction.type === 'allow'
                    ? 'bg-emerald-500 hover:bg-emerald-400'
                    : 'bg-red-500 hover:bg-red-400'
                }`}
              >
                {busy
                  ? 'Saving…'
                  : confirmAction.type === 'remove'
                    ? 'Confirm remove'
                    : confirmAction.type === 'allow'
                      ? 'Confirm allow back'
                      : confirmAction.type === 'accept'
                        ? 'Confirm accept'
                        : 'Confirm reject'}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

export default MemberActivitySection
