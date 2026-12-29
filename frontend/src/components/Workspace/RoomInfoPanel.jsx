import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Calendar, Code2, Copy, Crown, Edit3, FileText, KeyRound, Lock, LogOut, RotateCcw, UserMinus, Users, X } from 'lucide-react'
import { toast } from 'react-toastify'
import { copyText, inviteUrl } from '../services/roomService'
import { getRoomInfo, updateRoomDescription } from '../services/roomNotesService'
import { changeMemberRole, getRoomAccess, regenerateInvitation, setRoomPassword } from '../services/accessService'
import {
  allowMemberBack,
  getMembers,
  getRemovedMembers,
  leaveRoom,
  removeMember,
} from '../services/memberService'

const LANG_STYLE = {
  python: 'bg-sky-500/20 text-sky-300',
  javascript: 'bg-yellow-400/20 text-yellow-300',
  typescript: 'bg-blue-500/20 text-blue-300',
  java: 'bg-red-500/20 text-red-300',
}

const RoomInfoPanel = ({ slug, onClose, onDescriptionUpdated, onLeft, showOpenButton = true }) => {
  const navigate = useNavigate()
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')

  const [membersData, setMembersData] = useState(null)
  const [removedList, setRemovedList] = useState([])
  const [confirmRemoveId, setConfirmRemoveId] = useState(null)
  const [confirmLeave, setConfirmLeave] = useState(false)
  const [confirmAllowId, setConfirmAllowId] = useState(null)
  const [memberBusy, setMemberBusy] = useState(false)
  const [accessInfo, setAccessInfo] = useState(null)
  const [pwInput, setPwInput] = useState('')
  const [pwBusy, setPwBusy] = useState(false)
  const [copiedLink, setCopiedLink] = useState('')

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
        getMembers(slug)
          .then((m) => {
            if (cancelled) return
            setMembersData(m)
            if (m.is_owner) {
              getRemovedMembers(slug)
                .then((r) => !cancelled && setRemovedList(r))
                .catch(() => {})
              getRoomAccess(slug)
                .then((a) => !cancelled && setAccessInfo(a))
                .catch(() => {})
            }
          })
          .catch(() => {})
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

            {/* Invite link & Access (Owner gets edit + view-only links & password box) */}
            <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3.5 space-y-3">
              <p className="text-xs font-medium text-gray-400">Invite Links</p>
              {membersData?.is_owner && accessInfo ? (
                <>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        const url = `${inviteUrl(info.slug)}?invite=${accessInfo.edit_code}`
                        if (await copyText(url)) {
                          setCopiedLink('edit')
                          setTimeout(() => setCopiedLink(''), 2000)
                        }
                      }}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-orange-400/40 bg-orange-400/10 px-3 py-2 text-xs font-medium text-orange-200 hover:bg-orange-400/20"
                    >
                      <Copy size={13} />
                      {copiedLink === 'edit' ? 'Copied edit link!' : 'Copy edit link'}
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        const url = `${inviteUrl(info.slug)}?invite=${accessInfo.view_code}`
                        if (await copyText(url)) {
                          setCopiedLink('view')
                          setTimeout(() => setCopiedLink(''), 2000)
                        }
                      }}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-white/15 px-3 py-2 text-xs font-medium text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
                    >
                      <Copy size={13} />
                      {copiedLink === 'view' ? 'Copied view-only link!' : 'Copy view-only link'}
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {['edit', 'view'].map((inviteType) => (
                      <button
                        key={inviteType}
                        type="button"
                        onClick={async () => {
                          try {
                            const updated = await regenerateInvitation(info.slug, inviteType)
                            setAccessInfo(updated)
                            toast.success(`Regenerated ${inviteType} invitation link`)
                          } catch (err) {
                            toast.error(err.message || 'Could not regenerate invitation')
                          }
                        }}
                        className="rounded-lg border border-white/15 px-2.5 py-1 text-[11px] text-gray-300 hover:border-orange-400/50"
                      >
                        Regenerate {inviteType} link
                      </button>
                    ))}
                  </div>

                  <div className="border-t border-white/10 pt-3">
                    <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-gray-400">
                      <KeyRound size={13} className="text-orange-300" />
                      Room Password {accessInfo.has_password ? '(Enabled for new joiners)' : '(None)'}
                    </p>
                    <div className="flex items-center gap-2">
                      <input
                        type="password"
                        value={pwInput}
                        onChange={(e) => setPwInput(e.target.value)}
                        placeholder={accessInfo.has_password ? 'New password (4–64 chars)' : 'Set password (4–64 chars)'}
                        aria-label="Room password"
                        className="min-w-0 flex-1 rounded-lg border border-white/15 bg-black/30 px-3 py-1.5 text-xs text-white placeholder-gray-500 outline-none focus:border-orange-400"
                      />
                      <button
                        type="button"
                        disabled={pwBusy || pwInput.length < 4 || pwInput.length > 64}
                        onClick={async () => {
                          setPwBusy(true)
                          try {
                            const updated = await setRoomPassword(info.slug, pwInput)
                            setAccessInfo(updated)
                            setPwInput('')
                            toast.success('Room password updated')
                          } catch (err) {
                            toast.error(err.message || 'Could not update password')
                          } finally {
                            setPwBusy(false)
                          }
                        }}
                        className="rounded-lg bg-orange-400 px-3 py-1.5 text-xs font-semibold text-[#1a1208] hover:bg-orange-300 disabled:opacity-40"
                      >
                        {accessInfo.has_password ? 'Change' : 'Set'}
                      </button>
                      {accessInfo.has_password && (
                        <button
                          type="button"
                          disabled={pwBusy}
                          onClick={async () => {
                            setPwBusy(true)
                            try {
                              const updated = await setRoomPassword(info.slug, '')
                              setAccessInfo(updated)
                              setPwInput('')
                              toast.success('Room password removed')
                            } catch (err) {
                              toast.error(err.message || 'Could not remove password')
                            } finally {
                              setPwBusy(false)
                            }
                          }}
                          className="rounded-lg border border-red-400/30 px-2.5 py-1.5 text-xs text-red-300 hover:bg-red-500/15"
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-3 border-t border-white/10 pt-3">
                    <div>
                      <p className="text-xs font-medium text-gray-200">Require approval before anyone joins</p>
                      <p className="mt-0.5 text-[11px] text-gray-500">Existing members keep their access.</p>
                    </div>
                    <span className="shrink-0 rounded-full bg-orange-400/15 px-2.5 py-1 text-[11px] font-semibold text-orange-200">
                      Required
                    </span>
                  </div>
                </>
              ) : (
                <p className="rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-xs text-gray-400">
                  A secret invitation key is required. Ask the room owner to send you an invite link.
                </p>
              )}
            </div>

            {/* MembersList */}
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
                Members ({membersData ? membersData.members.length : info.members.length})
              </h3>
              <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                {(membersData?.members || info.members.map((name, idx) => ({ user_id: idx, name, is_owner: idx === 0 }))).map(
                  (m) => (
                    <li
                      key={m.user_id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2 text-xs"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="relative flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-orange-400/20 font-bold text-orange-300">
                          {m.name[0]?.toUpperCase() || '?'}
                          {typeof m.is_online === 'boolean' && (
                            <span
                              title={m.is_online ? 'Online' : 'Offline'}
                              className={`absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full border border-[#0d0f1a] ${
                                m.is_online ? 'bg-emerald-400' : 'bg-gray-500'
                              }`}
                            />
                          )}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-gray-200">{m.name}</span>
                          {m.email ? (
                            <span className="block truncate text-[10px] text-sky-300/90">{m.email}</span>
                          ) : !membersData?.is_owner && !m.is_owner ? (
                            <span className="block truncate text-[10px] text-gray-500">Email visible to owner</span>
                          ) : null}
                        </span>
                      </div>
                      {m.is_owner ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-orange-400/15 px-2 py-0.5 text-[11px] text-orange-300">
                          <Crown size={10} /> Owner
                        </span>
                      ) : membersData?.is_owner ? (
                        confirmRemoveId === m.user_id ? (
                          <div className="flex items-center gap-1.5">
                            <span className="text-[11px] text-red-200">
                              Are you sure you want to remove this member? They will immediately lose access to this room and cannot rejoin until you allow them back in.
                            </span>
                            <button
                              type="button"
                              disabled={memberBusy}
                              onClick={async () => {
                                setMemberBusy(true)
                                try {
                                  await removeMember(info.slug, m.user_id)
                                  setMembersData((prev) =>
                                    prev ? { ...prev, members: prev.members.filter((x) => x.user_id !== m.user_id) } : prev,
                                  )
                                  setRemovedList((prev) => [
                                    { user_id: m.user_id, name: m.name, removed_at: new Date().toISOString() },
                                    ...prev,
                                  ])
                                  setConfirmRemoveId(null)
                                  toast.success(`Removed ${m.name}`)
                                } catch (err) {
                                  toast.error(err.message || 'Could not remove member')
                                } finally {
                                  setMemberBusy(false)
                                }
                              }}
                              className="rounded bg-red-500 px-2 py-1 text-[11px] font-semibold text-white hover:bg-red-400"
                            >
                              Remove member
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmRemoveId(null)}
                              className="rounded border border-white/15 px-2 py-1 text-[11px] text-gray-300 hover:bg-white/10"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5">
                            <select
                              value={m.role || 'editor'}
                              disabled={memberBusy}
                              aria-label={`Role for ${m.name}`}
                              onChange={async (e) => {
                                const nextRole = e.target.value
                                setMemberBusy(true)
                                try {
                                  await changeMemberRole(info.slug, m.user_id, nextRole)
                                  setMembersData((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          members: prev.members.map((x) =>
                                            x.user_id === m.user_id ? { ...x, role: nextRole } : x,
                                          ),
                                        }
                                      : prev,
                                  )
                                  toast.success(`${m.name} is now ${nextRole}`)
                                } catch (err) {
                                  toast.error(err.message || 'Could not change role')
                                } finally {
                                  setMemberBusy(false)
                                }
                              }}
                              className="rounded-lg border border-white/15 bg-black/30 px-2 py-1 text-[11px] text-gray-200 outline-none focus:border-orange-400 [&>option]:bg-[#0d0f1a]"
                            >
                              <option value="editor">Editor</option>
                              <option value="viewer">Viewer</option>
                            </select>
                            <button
                              type="button"
                              onClick={() => setConfirmRemoveId(m.user_id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-red-400/30 px-2 py-1 text-[11px] text-red-300 hover:bg-red-500/15"
                            >
                              <UserMinus size={11} /> Remove
                            </button>
                          </div>
                        )
                      ) : null}
                    </li>
                  ),
                )}
              </ul>

              {/* Removed people list (Owner only) */}
              {membersData?.is_owner && removedList.length > 0 && (
                <div className="mt-4">
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
                    Removed people ({removedList.length})
                  </h4>
                  <ul className="max-h-32 space-y-1.5 overflow-y-auto pr-1">
                    {removedList.map((r) => (
                      <li
                        key={r.user_id}
                        className="flex items-center justify-between rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2 text-xs"
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-gray-300">{r.name}</span>
                          {r.email && <span className="block truncate text-[10px] text-gray-500">{r.email}</span>}
                          {r.removed_at && <span className="block text-[10px] text-gray-500">Removed {new Date(r.removed_at).toLocaleString()}</span>}
                        </span>
                        {confirmAllowId === r.user_id ? (
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={memberBusy}
                              onClick={async () => {
                                setMemberBusy(true)
                                try {
                                  await allowMemberBack(info.slug, r.user_id)
                                  setRemovedList((prev) => prev.filter((x) => x.user_id !== r.user_id))
                                  setConfirmAllowId(null)
                                  toast.success(`${r.name} can rejoin again`)
                                } catch (err) {
                                  toast.error(err.message || 'Could not allow member back')
                                } finally {
                                  setMemberBusy(false)
                                }
                              }}
                              className="rounded border border-emerald-400/30 px-2 py-1 text-[11px] text-emerald-300"
                            >
                              Allow back
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmAllowId(null)}
                              className="rounded border border-white/15 px-2 py-1 text-[11px] text-gray-300"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmAllowId(r.user_id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-emerald-400/30 px-2 py-1 text-[11px] text-emerald-300 hover:bg-emerald-500/15"
                          >
                            <RotateCcw size={11} /> Allow back
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Leave room (Members only) */}
              {membersData && !membersData.is_owner && (
                <div className="mt-4 border-t border-white/10 pt-3">
                  {confirmLeave ? (
                    <div className="flex items-center justify-between gap-2 rounded-lg border border-red-400/30 bg-red-500/10 p-3 text-xs">
                      <span className="text-red-200">
                        Are you sure you want to leave this room? You will lose access to it, but your previous messages, comments, and activity will remain.
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={memberBusy}
                          onClick={async () => {
                            setMemberBusy(true)
                            try {
                              await leaveRoom(info.slug)
                              onLeft?.(info.slug)
                              onClose()
                              navigate('/dashboard')
                            } catch (err) {
                              toast.error(err.message || 'Could not leave room')
                              setMemberBusy(false)
                            }
                          }}
                          className="rounded bg-red-500 px-3 py-1 font-semibold text-white hover:bg-red-400"
                        >
                          Leave room
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmLeave(false)}
                          className="rounded border border-white/15 px-3 py-1 text-gray-300 hover:bg-white/10"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmLeave(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/30 px-3 py-1.5 text-xs font-medium text-red-300 hover:bg-red-500/15"
                    >
                      <LogOut size={13} /> Leave room
                    </button>
                  )}
                </div>
              )}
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
