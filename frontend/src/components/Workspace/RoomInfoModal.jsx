import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Calendar, Clock, Code2, Copy, Crown, LogOut, Users, X } from 'lucide-react'
import { copyText, inviteUrl } from '../services/roomService'
import {
  formatRelativeTime,
  getRoomInformation,
  LANG_BADGE_STYLES,
  leaveSharedRoom,
} from '../services/sharedRoomsService'

const RoomInfoModal = ({ slug, onClose, onLeftRoom }) => {
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [leaving, setLeaving] = useState(false)

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    if (!slug) return undefined
    let cancelled = false
    getRoomInformation(slug)
      .then((data) => {
        if (!cancelled) {
          setInfo(data)
          setError('')
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not load room details.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [slug])

  const handleCopy = async () => {
    if (!info) return
    const ok = await copyText(inviteUrl(info.slug))
    if (ok) {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const handleLeave = async () => {
    if (!info || info.is_owner) return
    setLeaving(true)
    try {
      await leaveSharedRoom(info.slug)
      if (onLeftRoom) onLeftRoom(info.slug)
      onClose()
    } catch (err) {
      setError(err.message || 'Could not leave this room.')
    } finally {
      setLeaving(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onMouseDown={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-white/10 bg-[#0d0f1a] p-6 text-white shadow-2xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <span
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${
                LANG_BADGE_STYLES[info?.language] || 'bg-orange-400/15 text-orange-300'
              }`}
            >
              <Code2 size={20} />
            </span>
            <div>
              <h2 className="text-lg font-semibold">
                {loading ? 'Loading Room Information...' : info?.name || 'Room Information'}
              </h2>
              {info && (
                <p className="text-xs text-gray-400">
                  <span className="capitalize">{info.language}</span> · Owned by {info.owner_name}
                </p>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1 text-gray-400 hover:bg-white/5 hover:text-white"
          >
            <X size={18} />
          </button>
        </div>

        {error && (
          <p className="mt-4 rounded-lg border border-red-400/40 bg-red-500/10 p-3 text-sm text-red-300">
            {error}
          </p>
        )}

        {!loading && info && (
          <div className="mt-5 space-y-5">
            {/* Metadata grid */}
            <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
              <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <p className="flex items-center gap-1.5 text-gray-400">
                  <Calendar size={13} /> Created
                </p>
                <p className="mt-1 font-medium text-gray-100">
                  {new Date(info.created_at).toLocaleDateString()}
                </p>
              </div>
              <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <p className="flex items-center gap-1.5 text-gray-400">
                  <Clock size={13} /> Joined
                </p>
                <p className="mt-1 font-medium text-gray-100">
                  {formatRelativeTime(info.joined_at)}
                </p>
              </div>
              <div className="col-span-2 rounded-xl border border-white/10 bg-white/[0.03] p-3 sm:col-span-1">
                <p className="flex items-center gap-1.5 text-gray-400">
                  <Users size={13} /> Members
                </p>
                <p className="mt-1 font-medium text-sky-300">
                  {info.member_count} {info.member_count === 1 ? 'member' : 'members'}
                </p>
              </div>
            </div>

            {/* Invite Link */}
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3.5">
              <p className="mb-2 text-xs font-medium text-gray-400">Invite Link</p>
              <div className="flex items-center gap-2">
                <code className="min-w-0 flex-1 truncate rounded-lg bg-black/40 px-3 py-2 text-xs text-gray-200">
                  {inviteUrl(info.slug)}
                </code>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-white/15 px-3 py-2 text-xs font-medium text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
                >
                  <Copy size={13} />
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>

            {/* Members List */}
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
                Room Members ({info.members.length})
              </h3>
              <ul className="max-h-40 space-y-2 overflow-y-auto pr-1">
                {info.members.map((m, idx) => (
                  <li
                    key={`${m.name}-${idx}`}
                    className="flex items-center justify-between rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2 text-sm"
                  >
                    <div className="flex items-center gap-2.5">
                      <span className="flex h-7 w-7 items-center justify-center rounded-full bg-orange-400/20 text-xs font-bold text-orange-300">
                        {m.name[0]?.toUpperCase() || '?'}
                      </span>
                      <span>{m.name}</span>
                      {m.role === 'owner' && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-orange-400/15 px-2 py-0.5 text-[11px] text-orange-300">
                          <Crown size={11} /> Owner
                        </span>
                      )}
                    </div>
                    <span className="text-xs text-gray-400">
                      {m.joined_at ? formatRelativeTime(m.joined_at) : ''}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* Room Recent Activity */}
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
                Room Recent Activity
              </h3>
              {info.recent_activity.length === 0 ? (
                <p className="text-xs text-gray-500">No recorded activity yet.</p>
              ) : (
                <ul className="max-h-40 space-y-2 overflow-y-auto pr-1">
                  {info.recent_activity.map((act) => (
                    <li
                      key={act.id}
                      className="flex items-center justify-between rounded-lg bg-white/[0.03] px-3 py-2 text-xs"
                    >
                      <span className="text-gray-200">
                        <span className="font-medium text-orange-300">{act.actor_name}</span>{' '}
                        {act.action}
                        {act.detail ? ` — ${act.detail}` : ''}
                      </span>
                      <span className="shrink-0 text-gray-400">
                        {formatRelativeTime(act.timestamp)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Footer actions */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-4">
              {!info.is_owner ? (
                <button
                  type="button"
                  onClick={handleLeave}
                  disabled={leaving}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/40 px-4 py-2 text-xs font-medium text-red-300 hover:bg-red-500/10 disabled:opacity-60"
                >
                  <LogOut size={14} />
                  {leaving ? 'Leaving...' : 'Leave Room'}
                </button>
              ) : (
                <span />
              )}

              <Link
                to={`/room/${info.slug}`}
                className="rounded-lg bg-orange-400 px-5 py-2 text-sm font-semibold text-[#1a1208] hover:bg-orange-300"
              >
                Open Room
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default RoomInfoModal
