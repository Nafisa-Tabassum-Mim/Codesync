import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'react-toastify'
import { ArrowRight, Link2 } from 'lucide-react'
import {
  extractInviteSlug,
  INVALID_INVITE_ERROR,
  joinRoomWithInviteLink,
} from '../services/inviteLinkService'

const JoinRoomBox = ({ onJoined, autoOpen = true }) => {
  const navigate = useNavigate()
  const [inviteLink, setInviteLink] = useState('')
  const [password, setPassword] = useState('')
  const [needsPassword, setNeedsPassword] = useState(false)
  const [joining, setJoining] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    const raw = inviteLink.trim()
    if (!raw) {
      setError('Please paste an invite link')
      return
    }

    setError('')
    setJoining(true)
    try {
      const room = await joinRoomWithInviteLink(raw, { password: needsPassword ? password : '' })
      const roomPassword = needsPassword ? password : ''
      setInviteLink('')
      setPassword('')
      setNeedsPassword(false)
      if (room?.status === 'pending') {
        const parsed = new URL(raw, window.location.origin)
        const invite = parsed.searchParams.get('invite')
        toast.info('Request sent. Wait for the room owner to approve your access.')
        navigate(
          `/room/${extractInviteSlug(raw)}${invite ? `?invite=${encodeURIComponent(invite)}` : ''}`,
          { state: { roomPassword } },
        )
        return
      }
      if (onJoined) onJoined(room)
      toast.success(`Joined "${room.name}"`)
      if (autoOpen) {
        navigate(`/room/${room.slug}`)
      }
    } catch (err) {
      const message = err.message || INVALID_INVITE_ERROR
      if (err.status === 403 && (message === 'Password required' || message === 'Wrong password')) {
        setNeedsPassword(true)
      }
      setError(message)
    } finally {
      setJoining(false)
    }
  }

  return (
    <section className="rounded-xl border border-white/10 bg-gradient-to-br from-blue-600/20 via-white/[0.03] to-transparent p-5">
      <div className="mb-4 flex items-center gap-3">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-orange-400/15 text-orange-300">
          <Link2 size={20} />
        </span>
        <div>
          <h2 className="font-semibold text-white">Join a Room</h2>
          <p className="text-xs text-gray-400">
            Paste someone&apos;s invite link to join and open their room.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="flex flex-col gap-2.5 sm:flex-row">
          <input
            type="text"
            value={inviteLink}
            onChange={(e) => {
              setInviteLink(e.target.value)
              setNeedsPassword(false)
              setPassword('')
              if (error) setError('')
            }}
            placeholder="Paste the secret room invite link"
            aria-label="Invite link"
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3.5 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
          />
          {needsPassword && (
            <input
              type="password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value)
                if (error) setError('')
              }}
              placeholder="Room password"
              aria-label="Room password"
              autoFocus
              className="w-full rounded-lg border border-orange-400/40 bg-white/5 px-3.5 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400 sm:w-44"
            />
          )}
          <button
            type="submit"
            disabled={joining}
            className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg bg-orange-400 px-5 py-2.5 text-sm font-semibold text-[#1a1208] shadow-lg shadow-orange-500/20 hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {joining ? 'Joining...' : 'Join'}
            <ArrowRight size={15} />
          </button>
        </div>

        {error && (
          <p
            role="alert"
            className="rounded-lg border border-red-400/40 bg-red-500/10 px-3 py-2 text-xs text-red-300"
          >
            {error}
          </p>
        )}
      </form>
    </section>
  )
}

export default JoinRoomBox
