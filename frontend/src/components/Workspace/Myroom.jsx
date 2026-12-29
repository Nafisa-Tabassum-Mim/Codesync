import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { toast, ToastContainer } from 'react-toastify'
import { Activity, Bookmark, Code2, Crown, Eye, History, Info, KeyRound, Lock, Mail, MessageSquare, RefreshCw, Settings, Share2, ShieldCheck, Users } from 'lucide-react'
import CodeEditor from '../editor/CodeEditor'
import VoiceChat from '../editor/VoiceChat.jsx'
import VersionHistory from '../editor/VersionHistory'
import RoomActivityPanel from '../activity/RoomActivityPanel'
import SnippetsPanel from '../snippets/SnippetsPanel'
import ChatPanel from '../chat/ChatPanel'
import { useAuth } from '../context/AuthContext'
import { THEMES } from '../editor/constants.js'
import { copyText, inviteUrl, joinRoom } from '../services/roomService'
import { getRoomAccess } from '../services/accessService'
import RoomInfoPanel from './RoomInfoPanel'
import JoinRequestToast from './JoinRequestToast'
import {
  acceptJoinRequest,
  getCurrentJoinRequest,
  getJoinRequests,
  rejectJoinRequest,
} from '../services/joinRequestService'

const AVATAR_COLORS = ['bg-orange-400', 'bg-sky-400', 'bg-amber-300', 'bg-blue-400']
const DEFAULT_SETTINGS = { theme: 'codesync-dark', fontSize: 14 }

// connection status from useRoomSocket (Feature 9 adds online, reconnecting, offline)
const DOT = {
  live: 'bg-emerald-400',
  online: 'bg-sky-400',
  connecting: 'bg-yellow-400 animate-pulse',
  reconnecting: 'bg-yellow-400 animate-pulse',
  error: 'bg-red-400',
  denied: 'bg-red-500',
  offline: 'bg-gray-500',
}
const STATUS_TEXT = {
  online: 'Online, syncing...',
  connecting: 'Connecting...',
  reconnecting: 'Reconnecting...',
  error: 'Connection error',
  denied: 'No access',
  offline: 'Offline · edits saved on this device',
}

function loadSettings() {
  try {
    return { ...DEFAULT_SETTINGS, ...JSON.parse(localStorage.getItem('codesync-settings')) }
  } catch {
    return DEFAULT_SETTINGS
  }
}

const Logo = () => (
  <Link
    to="/dashboard"
    title="Back to dashboard"
    className="flex items-center gap-2 text-lg font-bold"
  >
    <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-orange-400 text-[#1a1208]">
      <Code2 size={20} />
    </span>
    CodeSync
  </Link>
)

const Avatars = ({ users }) => {
  const shown = users.slice(0, 4)
  const extra = users.length - shown.length
  return (
    <div className="flex -space-x-2">
      {shown.map((name, i) => (
        <span
          key={i}
          title={name}
          className={`flex h-8 w-8 items-center justify-center rounded-full border-2 border-[#07080f] text-xs font-bold text-[#1a1208] ${
            AVATAR_COLORS[i % AVATAR_COLORS.length]
          }`}
        >
          {name[0].toUpperCase()}
        </span>
      ))}
      {extra > 0 && (
        <span className="flex h-8 w-8 items-center justify-center rounded-full border-2 border-[#07080f] bg-white/15 text-xs text-gray-200">
          +{extra}
        </span>
      )}
    </div>
  )
}

const SettingsMenu = ({ settings, onChange }) => {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    const onDown = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        aria-label="Editor settings"
        onClick={() => setOpen((o) => !o)}
        className="rounded-lg border border-white/10 p-2 text-gray-300 hover:border-orange-400/50 hover:text-orange-200"
      >
        <Settings size={18} />
      </button>

      {open && (
        <div className="absolute right-0 top-full z-30 mt-2 w-64 rounded-xl border border-white/10 bg-[#0d0f1a] p-4 shadow-2xl">
          <label htmlFor="theme" className="mb-1.5 block text-sm text-gray-300">
            Theme
          </label>
          <select
            id="theme"
            value={settings.theme}
            onChange={(e) => onChange({ ...settings, theme: e.target.value })}
            className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white outline-none focus:border-orange-400 [&>option]:bg-[#0d0f1a]"
          >
            {THEMES.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>

          <label htmlFor="font-size" className="mb-1.5 mt-4 block text-sm text-gray-300">
            Font size: {settings.fontSize}px
          </label>
          <input
            id="font-size"
            type="range"
            min={12}
            max={24}
            value={settings.fontSize}
            onChange={(e) => onChange({ ...settings, fontSize: Number(e.target.value) })}
            className="w-full accent-orange-400"
          />
        </div>
      )}
    </div>
  )
}

const Screen = ({ children }) => (
  <div className="min-h-screen bg-[#07080f] px-6 py-6 text-white">{children}</div>
)

const Myroom = () => {
  const { user } = useAuth()
  const { slug } = useParams()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const inviteCode = searchParams.get('invite') || undefined
  const [room, setRoom] = useState(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [activityOpen, setActivityOpen] = useState(false) // Feature 13f
  const [snippetsOpen, setSnippetsOpen] = useState(false) // Feature 25
  const [chatOpen, setChatOpen] = useState(false) // Feature 13e
  const [chatUnread, setChatUnread] = useState(0)
  const [editor, setEditor] = useState(null)
  const [status, setStatus] = useState('loading') // loading | ready | password | pending | missing | forbidden | error
  const [errorMessage, setErrorMessage] = useState('')
  const [rejectedByOwner, setRejectedByOwner] = useState(false)
  const [pendingRequest, setPendingRequest] = useState(null)
  const [lastCheckedAt, setLastCheckedAt] = useState(null)
  const [checkingStatus, setCheckingStatus] = useState(false)
  const [pendingCount, setPendingCount] = useState(0)
  const [passwordInput, setPasswordInput] = useState('')
  const [inviteInput, setInviteInput] = useState('')
  const [passwordBusy, setPasswordBusy] = useState(false)
  const [settings, setSettings] = useState(loadSettings)
  const [showInfo, setShowInfo] = useState(false)
  const [voiceSocket, setVoiceSocket] = useState(null)
  // connection state and shared socket, reported by the editor
  const [live, setLive] = useState({
    status: 'connecting',
    error: null,
    presence: { count: 0, users: [] },
    role: null,
    reconnect: null,
    sendJson: null,
    subscribe: null,
  })

  const attemptJoin = useCallback(
    (password) => {
      return joinRoom(slug, { invite: inviteCode, password })
    },
    [slug, inviteCode],
  )

  useEffect(() => {
    let cancelled = false
    // joining adds this user as a member (the owner already is one)
    Promise.resolve()
      .then(() => {
        if (!cancelled) setStatus('loading')
        return attemptJoin(location.state?.roomPassword)
      })
      .then((data) => {
        if (cancelled) return
        if (data?.status === 'pending') {
          setPendingRequest(data.request || null)
          setRejectedByOwner(false)
          setLastCheckedAt(new Date())
          setStatus('pending')
          return
        }
        setRejectedByOwner(false)
        setPendingRequest(null)
        setRoom(data)
        setStatus('ready')
      })
      .catch((err) => {
        if (cancelled) return
        if (err.status === 404) {
          setErrorMessage(err.message || 'This room invitation is invalid or missing its secret key.')
          setStatus('missing')
        } else if (
          err.status === 403 &&
          (err.message === 'Password required' || err.message === 'Wrong password')
        ) {
          setErrorMessage(err.message === 'Wrong password' ? 'Wrong password' : '')
          setStatus('password')
        } else if (err.status === 403) {
          setErrorMessage(err.message || 'You do not have access to this room.')
          setStatus('forbidden')
        } else if (err.status === 429) {
          setErrorMessage(err.message || 'Too many password attempts')
          setStatus('error')
        } else {
          setErrorMessage(err.message || 'Something went wrong. Please try again.')
          setStatus('error')
        }
      })
    return () => {
      cancelled = true
    }
  }, [attemptJoin, location.state])

  useEffect(() => {
    try {
      localStorage.setItem('codesync-settings', JSON.stringify(settings))
    } catch {
      // storage can be blocked; settings just won't persist
    }
  }, [settings])

  const checkPendingStatus = useCallback(async () => {
    setCheckingStatus(true)
    try {
      const req = await getCurrentJoinRequest(slug)
      setLastCheckedAt(new Date())
      if (req?.status === 'pending') {
        setPendingRequest(req)
        return
      }
      if (req?.status === 'approved') {
        try {
          const data = await attemptJoin()
          if (data?.status === 'pending') {
            setPendingRequest(data.request || null)
            return
          }
          setRejectedByOwner(false)
          setPendingRequest(null)
          setRoom(data)
          setStatus('ready')
        } catch (err) {
          if (err.status === 403 || err.status === 404) {
            setErrorMessage(err.message || 'You do not have access to this room.')
            setStatus(err.status === 404 ? 'missing' : 'forbidden')
          }
        }
        return
      }
      if (req?.status === 'rejected') {
        setPendingRequest(req)
        setRejectedByOwner(true)
        setErrorMessage(
          req.rejection_reason || 'The room owner rejected your invitation request.',
        )
        setStatus('forbidden')
      }
    } catch {
      // Keep waiting; the next poll can recover from temporary network failures.
    } finally {
      setCheckingStatus(false)
    }
  }, [slug, attemptJoin])

  useEffect(() => {
    if (status !== 'pending') return undefined
    const initial = window.setTimeout(checkPendingStatus, 0)
    const timer = window.setInterval(checkPendingStatus, 2500)
    return () => {
      window.clearTimeout(initial)
      window.clearInterval(timer)
    }
  }, [status, checkPendingStatus])

  // Owner: an Admit / Deny popup for each waiting join request
  const closedJoinPopups = useRef(new Set())
  const showJoinRequest = useCallback(
    (req) => {
      if (!req?.id || req.status && req.status !== 'pending') return
      const toastId = `join-req-${req.id}`
      const asked = `${req.id} ${req.requested_at}` // asking again keeps the id but has a new time
      if (closedJoinPopups.current.has(asked) || toast.isActive(toastId)) return
      toast(
        ({ closeToast }) => (
          <JoinRequestToast
            request={req}
            onAdmit={() =>
              acceptJoinRequest(slug, req.id).then(() => toast.success(`${req.name} was admitted`))
            }
            onDeny={() => rejectJoinRequest(slug, req.id).then(() => toast.info(`${req.name} was denied`))}
            onDone={closeToast}
          />
        ),
        {
          toastId,
          autoClose: false,
          closeOnClick: false,
          draggable: false,
          onClose: () => closedJoinPopups.current.add(asked),
        },
      )
    },
    [slug],
  )

  // Track pending join requests live for the room owner
  useEffect(() => {
    if (status !== 'ready' || !room?.is_owner) return undefined
    let cancelled = false
    const refreshPending = () => {
      getJoinRequests(slug)
        .then((items) => {
          if (cancelled) return
          const list = Array.isArray(items) ? items : []
          setPendingCount(list.length)
          list.forEach(showJoinRequest)
        })
        .catch(() => {})
    }
    refreshPending()
    const timer = window.setInterval(refreshPending, 5000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [status, room?.is_owner, slug, showJoinRequest])

  useEffect(() => {
    if (status !== 'ready' || !room?.is_owner || !live?.subscribe) return undefined
    const recount = () =>
      getJoinRequests(slug)
        .then((items) => setPendingCount(Array.isArray(items) ? items.length : 0))
        .catch(() => {})
    return live.subscribe((msg) => {
      if (msg.type === 'join_request' && msg.request) {
        showJoinRequest(msg.request)
        recount()
      } else if (msg.type === 'join_request_resolved') {
        // admitted or denied here, in the Activity panel or in another tab
        if (msg.request?.id) toast.dismiss(`join-req-${msg.request.id}`)
        recount()
      }
    })
  }, [status, room?.is_owner, live, slug, showJoinRequest])

  useEffect(() => {
    if (!room) return
    const previous = document.title
    document.title = `${room.name} · CodeSync`
    return () => {
      document.title = previous
    }
  }, [room])

  const handleShare = async () => {
    if (!room?.is_owner) {
      toast.info('Ask the room owner for a secret invitation link')
      return
    }
    try {
      const access = await getRoomAccess(slug)
      const link = `${inviteUrl(slug)}?invite=${encodeURIComponent(access.edit_code)}`
      if (await copyText(link)) toast.success('Secret editor invite link copied')
      else toast.error('Could not copy the link')
    } catch (err) {
      toast.error(err.message || 'Could not load the room invitation')
    }
  }

  if (status === 'loading') {
    return (
      <Screen>
        <p className="py-20 text-center text-gray-400">Joining room...</p>
      </Screen>
    )
  }

  if (status === 'password') {
    const submitPassword = async (e) => {
      e.preventDefault()
      if (!passwordInput) return
      setPasswordBusy(true)
      setErrorMessage('')
      try {
        const data = await attemptJoin(passwordInput)
        if (data?.status === 'pending') {
          setPendingRequest(data.request || null)
          setRejectedByOwner(false)
          setLastCheckedAt(new Date())
          setStatus('pending')
          return
        }
        setRejectedByOwner(false)
        setPendingRequest(null)
        setRoom(data)
        setPasswordInput('')
        setStatus('ready')
      } catch (err) {
        if (err.status === 403 && err.message === 'Wrong password') {
          setErrorMessage('Wrong password')
        } else if (err.status === 429) {
          setErrorMessage(err.message || 'Too many password attempts')
        } else if (err.status === 202) {
          setStatus('pending')
        } else {
          setErrorMessage(err.message || 'Could not join room')
          if (err.status !== 403) setStatus('forbidden')
        }
      } finally {
        setPasswordBusy(false)
      }
    }

    return (
      <Screen>
        <div className="mx-auto max-w-sm py-20">
          <div className="rounded-2xl border border-white/10 bg-[#0d0f1a] p-6 text-center shadow-2xl">
            <span className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-orange-400/15 text-orange-300">
              <KeyRound size={22} />
            </span>
            <h1 className="text-xl font-bold">Password required</h1>
            <p className="mt-1 text-sm text-gray-400">
              Enter the room password to join.
            </p>
            <form onSubmit={submitPassword} className="mt-5 space-y-3 text-left">
              <input
                type="password"
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                placeholder="Room password"
                aria-label="Room password"
                autoFocus
                className="w-full rounded-lg border border-white/15 bg-black/30 px-3.5 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
              />
              {errorMessage && (
                <p role="alert" className="text-xs text-red-300">
                  {errorMessage}
                </p>
              )}
              <button
                type="submit"
                disabled={passwordBusy || !passwordInput}
                className="w-full rounded-lg bg-orange-400 px-4 py-2.5 text-sm font-semibold text-[#1a1208] hover:bg-orange-300 disabled:opacity-50"
              >
                {passwordBusy ? 'Joining...' : 'Join Room'}
              </button>
            </form>
            <Link
              to="/dashboard"
              className="mt-4 inline-block text-xs text-gray-400 hover:text-white"
            >
              Back to dashboard
            </Link>
          </div>
        </div>
      </Screen>
    )
  }

  if (status === 'pending') {
    const requestedRole =
      pendingRequest?.requested_role === 'editor'
        ? 'Editor (can edit code)'
        : pendingRequest?.requested_role === 'viewer'
          ? 'Viewer (read-only)'
          : 'Pending assignment'
    return (
      <Screen>
        <div className="mx-auto flex min-h-[80vh] max-w-lg items-center justify-center">
          <div className="w-full rounded-2xl border border-amber-400/30 bg-[#0d0f1a] p-7 shadow-2xl">
            <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-amber-400/30 bg-amber-400/10 text-amber-300">
              <Lock size={26} />
            </div>
            <div className="text-center">
              <span className="inline-flex items-center gap-2 rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs font-semibold text-amber-200">
                <span className="h-2 w-2 animate-pulse rounded-full bg-amber-400" />
                Waiting for owner approval
              </span>
              <h1 className="mt-3 text-2xl font-bold text-white">
                Request sent — room access is on hold
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-gray-300">
                This window is held until the room owner accepts or rejects your
                invitation request. You will enter the room automatically as soon
                as it is accepted.
              </p>
            </div>

            <dl className="mt-6 space-y-2.5 rounded-xl border border-white/10 bg-black/25 p-4 text-sm">
              {pendingRequest?.room_name && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-gray-400">Room</dt>
                  <dd className="truncate font-semibold text-white">
                    {pendingRequest.room_name}
                  </dd>
                </div>
              )}
              {pendingRequest?.owner_name && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-gray-400">Room owner</dt>
                  <dd className="truncate text-gray-200">{pendingRequest.owner_name}</dd>
                </div>
              )}
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-1.5 text-gray-400">
                  <ShieldCheck size={14} className="text-orange-300" /> Requesting as
                </dt>
                <dd className="truncate font-medium text-orange-200">
                  {pendingRequest?.name || user?.name || 'You'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="flex items-center gap-1.5 text-gray-400">
                  <Mail size={14} className="text-sky-300" /> Email shared with owner
                </dt>
                <dd className="truncate text-sky-200">
                  {pendingRequest?.email || user?.email || '—'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-gray-400">Requested access</dt>
                <dd className="rounded bg-white/10 px-2 py-0.5 text-xs font-medium text-gray-100">
                  {requestedRole}
                </dd>
              </div>
              {pendingRequest?.requested_at && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-gray-400">Sent at</dt>
                  <dd className="text-xs text-gray-300">
                    {new Date(pendingRequest.requested_at).toLocaleString()}
                  </dd>
                </div>
              )}
            </dl>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-gray-500">
                {lastCheckedAt
                  ? `Last checked at ${lastCheckedAt.toLocaleTimeString()} · checking automatically`
                  : 'Checking automatically every few seconds…'}
              </span>
              <button
                type="button"
                disabled={checkingStatus}
                onClick={checkPendingStatus}
                className="inline-flex items-center gap-1.5 rounded-lg border border-orange-400/40 bg-orange-400/10 px-3 py-1.5 text-xs font-medium text-orange-200 hover:bg-orange-400/20 disabled:opacity-50"
              >
                <RefreshCw size={12} className={checkingStatus ? 'animate-spin' : ''} />
                {checkingStatus ? 'Checking…' : 'Check status'}
              </button>
            </div>

            <div className="mt-6 border-t border-white/10 pt-4 text-center">
              <Link
                to="/dashboard"
                className="inline-block rounded-lg border border-white/15 px-4 py-2 text-sm text-gray-300 hover:bg-white/5"
              >
                Return to dashboard
              </Link>
              <p className="mt-2 text-[11px] text-gray-500">
                Leaving this page does not cancel your request.
              </p>
            </div>
          </div>
        </div>
      </Screen>
    )
  }

  if (status !== 'ready') {
    const needsInviteKey =
      status === 'missing' && errorMessage.toLowerCase().includes('invitation key')
    return (
      <Screen>
        <div className="py-20 text-center">
          <h1 className="text-2xl font-bold">
            {status === 'missing'
              ? errorMessage?.toLowerCase().includes('invitation key')
                ? 'Secret invitation key required'
                : 'Room not found'
              : status === 'forbidden'
                ? rejectedByOwner
                  ? 'Invitation request rejected'
                  : 'Access denied'
                : 'Could not open this room'}
          </h1>
          <p className="mt-2 text-gray-400">
            {status === 'missing'
              ? errorMessage || 'This room does not exist or was deleted.'
              : errorMessage || 'Something went wrong. Please try again.'}
          </p>
          {needsInviteKey && (
            <form
              className="mx-auto mt-6 flex max-w-md flex-col gap-3 sm:flex-row"
              onSubmit={(event) => {
                event.preventDefault()
                const key = inviteInput.trim()
                if (!key) return
                setErrorMessage('')
                setStatus('loading')
                setSearchParams({ invite: key })
              }}
            >
              <input
                type="password"
                value={inviteInput}
                onChange={(event) => setInviteInput(event.target.value)}
                placeholder="Enter secret room key"
                aria-label="Secret room key"
                autoComplete="off"
                className="min-w-0 flex-1 rounded-lg border border-white/15 bg-white/5 px-3 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
              />
              <button
                type="submit"
                disabled={!inviteInput.trim()}
                className="rounded-lg bg-orange-400 px-5 py-2.5 text-sm font-semibold text-[#1a1208] hover:bg-orange-300 disabled:opacity-50"
              >
                Continue
              </button>
            </form>
          )}
          <Link
            to="/dashboard"
            className="mt-6 inline-block rounded-lg bg-orange-400 px-5 py-2.5 text-sm font-semibold text-[#1a1208] hover:bg-orange-300"
          >
            Back to dashboard
          </Link>
        </div>
      </Screen>
    )
  }

  if (live.status === 'denied') {
    return (
      <Screen>
        <div className="py-20 text-center">
          <h1 className="text-2xl font-bold">You no longer have access to this room</h1>
          <p className="mt-2 text-gray-400">
            Your access was revoked or the room is no longer available.
          </p>
          <Link
            to="/dashboard"
            className="mt-6 inline-block rounded-lg bg-orange-400 px-5 py-2.5 text-sm font-semibold text-[#1a1208] hover:bg-orange-300"
          >
            Back to dashboard
          </Link>
        </div>
      </Screen>
    )
  }

  const isLive = live.status === 'live'
  const effectiveRole = live.role ?? room.role ?? 'editor'
  const isViewer = effectiveRole === 'viewer'
  // who is connected right now; before that, the room's members
  const avatarNames = isLive ? live.presence.users : (room.members ?? [])

  return (
    <div className="relative flex min-h-screen flex-col overflow-hidden bg-[#07080f] text-white lg:h-screen">
      {/* blue background shading */}
      <div className="pointer-events-none absolute -left-40 top-24 h-96 w-96 rounded-full bg-blue-600/20 blur-3xl" />
      <div className="pointer-events-none absolute -right-40 bottom-0 h-96 w-96 rounded-full bg-blue-500/15 blur-3xl" />

      {/* when the window is narrow, the buttons move to a second row, so the room name keeps its space */}
      <header className="relative z-20 flex flex-wrap items-center justify-between gap-x-4 gap-y-3 px-4 py-3 sm:px-6">
        <div className="flex min-w-0 max-w-full shrink-0 items-center gap-4">
          <Logo />
          <span className="h-9 w-px shrink-0 bg-white/10" aria-hidden="true" />
          {/* which room this is, and whether it is yours or shared with you */}
          <div className="flex min-w-0 flex-col gap-0.5">
            <div className="flex min-w-0 items-center gap-2">
              <h1 title={room.name} className="max-w-[45vw] truncate text-[15px] font-semibold text-white sm:max-w-[260px]">
                {room.name}
              </h1>
              {room.is_owner ? (
                <span
                  title="You own this room"
                  className="inline-flex shrink-0 items-center gap-1 rounded-full border border-orange-400/35 bg-orange-400/15 px-2 py-px text-[11px] font-semibold text-orange-300"
                >
                  <Crown size={11} /> Owner
                </span>
              ) : (
                <span
                  title={room.owner_name ? `Shared by ${room.owner_name}` : 'Shared with you'}
                  className="inline-flex shrink-0 items-center gap-1 rounded-full border border-sky-400/35 bg-sky-400/10 px-2 py-px text-[11px] font-semibold text-sky-300"
                >
                  <Users size={11} /> Shared room
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <span className="flex items-center gap-2 whitespace-nowrap text-xs" title={live.error || undefined}>
                <span className={`h-2 w-2 shrink-0 rounded-full ${DOT[live.status] ?? DOT.connecting}`} />
                {isLive ? (
                  <span className="text-emerald-300">Synced · {live.presence.count} online</span>
                ) : (
                  <span className={live.status === 'error' ? 'text-red-300' : 'text-gray-400'}>
                    {STATUS_TEXT[live.status] ?? 'Connecting...'}
                  </span>
                )}
                {!isLive && (live.status === 'error' || live.status === 'reconnecting' || live.error) && live.reconnect && (
                  <button
                    type="button"
                    onClick={live.reconnect}
                    className="inline-flex items-center gap-1 rounded-md border border-white/15 px-2 py-0.5 text-xs text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
                  >
                    <RefreshCw size={11} /> Retry
                  </button>
                )}
              </span>
              {isViewer && (
                <span className="inline-flex items-center gap-1 rounded-full border border-sky-400/30 bg-sky-400/10 px-2.5 py-0.5 text-xs font-medium text-sky-300">
                  <Eye size={12} /> View only
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3">
          <Avatars users={avatarNames} />
          <VoiceChat status={live.status} socket={voiceSocket} />
          <button
            type="button"
            onClick={() => setChatOpen(true)}
            title="Room chat"
            className="relative flex items-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
          >
            <MessageSquare size={16} /> Chat
            {chatUnread > 0 && (
              <span className="rounded-full bg-orange-400 px-1.5 py-0.5 text-[10px] font-bold leading-none text-[#1a1208]">
                {chatUnread > 99 ? '99+' : chatUnread}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setSnippetsOpen(true)}
            title="Saved code snippets"
            className="flex items-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
          >
            <Bookmark size={16} /> Snippets
          </button>
          <button
            type="button"
            onClick={() => setActivityOpen(true)}
            title="Member status, requests & activity"
            className="relative flex items-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
          >
            <Activity size={16} /> Activity
            {room.is_owner && pendingCount > 0 && (
              <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[10px] font-bold leading-none text-[#1a1208]">
                {pendingCount}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setHistoryOpen(true)}
            className="flex items-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm text-gray-200 hover:border-orange-400/50 hover:text-orange-200"
          >
            <History size={16} /> History
          </button>
          <button
            type="button"
            onClick={() => setShowInfo(true)}
            title="Room info"
            className="flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-2 text-sm text-gray-300 hover:border-orange-400/50 hover:text-orange-200"
          >
            <Info size={15} /> Info
          </button>
          {room.is_owner && (
            <button
              type="button"
              onClick={handleShare}
              className="flex items-center gap-2 rounded-lg bg-orange-400 px-5 py-2 text-sm font-semibold text-[#1a1208] shadow-lg shadow-orange-500/20 hover:bg-orange-300"
            >
              <Share2 size={15} /> Share
            </button>
          )}
          <SettingsMenu settings={settings} onChange={setSettings} />
        </div>
      </header>

      <CodeEditor
        key={slug}
        initialLanguage={room.language}
        roomSlug={slug}
        theme={settings.theme}
        fontSize={settings.fontSize}
        role={room.role ?? 'editor'}
        onLive={setLive}
        onEditorReady={setEditor}
        onVoiceSocket={setVoiceSocket}
        isOwner={room.is_owner}
      />

      <ChatPanel
        slug={slug}
        open={chatOpen}
        onClose={() => setChatOpen(false)}
        live={live}
        currentUser={user}
        onUnreadChange={setChatUnread}
      />
      {snippetsOpen && (
        <SnippetsPanel
          editor={editor}
          fallbackLanguage={room.language}
          isViewer={isViewer}
          onClose={() => setSnippetsOpen(false)}
        />
      )}
      {activityOpen && (
        <RoomActivityPanel
          slug={slug}
          isOwner={room.is_owner}
          onPendingCountChange={setPendingCount}
          onClose={() => setActivityOpen(false)}
        />
      )}
      {historyOpen && (
        <VersionHistory
          roomId={room.id}
          isOwner={room.is_owner}
          onClose={() => setHistoryOpen(false)}
        />
      )}
      {showInfo && (
        <RoomInfoPanel
          slug={slug}
          showOpenButton={false}
          onClose={() => setShowInfo(false)}
          onDescriptionUpdated={(updated) => {
            setRoom((prev) => (prev ? { ...prev, description: updated.description } : prev))
            toast.success('Room description updated')
          }}
        />
      )}

      <ToastContainer position="top-right" autoClose={4000} theme="dark" />
    </div>
  )
}

export default Myroom