import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Calendar, Code2, Copy, Crown, Edit3, FileText, Lock, Users, X } from 'lucide-react'
import { copyText, inviteUrl } from '../services/roomService'
import { getRoomInfo, updateRoomDescription } from '../services/roomNotesService'

const LANG_STYLE = {
  python: 'bg-sky-500/20 text-sky-300',
  javascript: 'bg-yellow-400/20 text-yellow-300',
  typescript: 'bg-blue-500/20 text-blue-300',
  java: 'bg-red-500/20 text-red-300',
}

const RoomInfoPanel = ({ slug, onClose, onDescriptionUpdated, showOpenButton = true }) => {
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    if (!slug) return undefined
    let cancelled = false
    getRoomInfo(slug)
      .then((data) => {
        if (cancelled) return
        setInfo(data)
        setDraft(data.description || '')
        setError('')
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not load room info')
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
    if (await copyText(inviteUrl(info.slug))) {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const handleSaveDescription = async (e) => {
    e.preventDefault()
    if (!info?.can_edit) return
    setSaving(true)
    setSaveError('')
    try {
      const updated = await updateRoomDescription(info.slug, draft)
      setInfo(updated)
      setDraft(updated.description || '')
      setEditing(false)
      if (onDescriptionUpdated) onDescriptionUpdated(updated)
    } catch (err) {
      setSaveError(err.message || 'Could not save description')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onMouseDown={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-white/10 bg-[#0d0f1a] p-6 text-white shadow-2xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <span
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${
                LANG_STYLE[info?.language] || 'bg-orange-400/15 text-orange-300'
              }`}
            >
              <Code2 size={20} />
            </span>
            <div>
              <h2 className="text-lg font-semibold">
                {loading ? 'Loading Room Info...' : info?.name || 'Room Info'}
              </h2>
              {info && (
                <p className="text-xs text-gray-400">
                  <span className="capitalize">{info.language}</span> · Owner: {info.owner_name}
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
            {/* Description / Notes section */}
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-gray-300">
                  <FileText size={14} className="text-orange-300" />
                  Description / Notes
                </h3>

                {info.can_edit ? (
                  !editing && (
                    <button
                      type="button"
                      onClick={() => {
                        setDraft(info.description || '')
                        setSaveError('')
                        setEditing(true)
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-orange-400/40 px-2.5 py-1 text-xs font-medium text-orange-200 hover:bg-orange-400/10"
                    >
                      <Edit3 size={12} /> Edit
                    </button>
                  )
                ) : (
                  <span className="inline-flex items-center gap-1 text-[11px] text-gray-400">
                    <Lock size={11} /> Read-only
                  </span>
                )}
              </div>

              {editing ? (
                <form onSubmit={handleSaveDescription} className="space-y-2.5">
                  <textarea
                    rows={4}
                    maxLength={1000}
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    placeholder="Write room purpose, setup notes, or guidelines..."
                    className="w-full rounded-lg border border-white/15 bg-black/30 px-3 py-2 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
                  />
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-gray-500">{draft.length}/1000</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setEditing(false)
                          setSaveError('')
                        }}
                        className="rounded-lg border border-white/15 px-3 py-1.5 text-gray-300 hover:bg-white/5"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={saving}
                        className="rounded-lg bg-orange-400 px-4 py-1.5 font-semibold text-[#1a1208] hover:bg-orange-300 disabled:opacity-60"
                      >
                        {saving ? 'Saving...' : 'Save'}
                      </button>
                    </div>
                  </div>
                  {saveError && <p className="text-xs text-red-400">{saveError}</p>}
                </form>
              ) : info.description ? (
                <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-gray-200">
                  {info.description}
                </p>
              ) : (
                <p className="text-sm italic text-gray-500">
                  No description or notes added for this room yet.
                </p>
              )}
            </div>

            {/* Metadata */}
            <div className="grid grid-cols-2 gap-3 text-xs">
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
                  <Users size={13} /> Members
                </p>
                <p className="mt-1 font-medium text-sky-300">
                  {info.member_count} {info.member_count === 1 ? 'member' : 'members'}
                </p>
              </div>
            </div>

            {/* Invite link */}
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

            {/* Members */}
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
                Members ({info.members.length})
              </h3>
              <ul className="max-h-36 space-y-1.5 overflow-y-auto pr-1">
                {info.members.map((name, idx) => (
                  <li
                    key={`${name}-${idx}`}
                    className="flex items-center justify-between rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <span className="flex h-6 w-6 items-center justify-center rounded-full bg-orange-400/20 font-bold text-orange-300">
                        {name[0]?.toUpperCase() || '?'}
                      </span>
                      <span className="text-gray-200">{name}</span>
                    </div>
                    {idx === 0 && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-orange-400/15 px-2 py-0.5 text-[11px] text-orange-300">
                        <Crown size={10} /> Owner
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </div>

            {showOpenButton && (
              <div className="flex justify-end border-t border-white/10 pt-4">
                <Link
                  to={`/room/${info.slug}`}
                  className="rounded-lg bg-orange-400 px-5 py-2 text-sm font-semibold text-[#1a1208] hover:bg-orange-300"
                >
                  Open Room
                </Link>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default RoomInfoPanel
