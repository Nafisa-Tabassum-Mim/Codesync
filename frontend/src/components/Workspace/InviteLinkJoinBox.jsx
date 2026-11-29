import { useState } from 'react'
import { ArrowRight, Link2, Sparkles } from 'lucide-react'
import {
  extractSlugFromInviteInput,
  joinRoomByInviteLink,
} from '../services/sharedRoomsService'

const InviteLinkJoinBox = ({ onJoined, onOpenRoom }) => {
  const [inviteInput, setInviteInput] = useState('')
  const [joining, setJoining] = useState(false)
  const [error, setError] = useState('')

  const detectedSlug = inviteInput.trim() ? extractSlugFromInviteInput(inviteInput) : null

  const handleJoin = async (e) => {
    e.preventDefault()
    const raw = inviteInput.trim()
    if (!raw) {
      setError('Paste an invite link or room code first.')
      return
    }
    if (!extractSlugFromInviteInput(raw)) {
      setError('Invalid invite link. Expected a CodeSync /room/<code> link or room slug.')
      return
    }

    setError('')
    setJoining(true)
    try {
      const room = await joinRoomByInviteLink(raw)
      setInviteInput('')
      if (onJoined) onJoined(room)
      if (onOpenRoom) onOpenRoom(room)
    } catch (err) {
      setError(err.message || 'Could not join room with that invite link.')
    } finally {
      setJoining(false)
    }
  }

  return (
    <section className="rounded-xl border border-white/10 bg-gradient-to-br from-blue-600/15 via-white/[0.03] to-transparent p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-orange-400/15 text-orange-300">
            <Link2 size={18} />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-white">Join via Invite Link</h2>
            <p className="text-xs text-gray-400">
              Paste a shared room URL or room code to join immediately.
            </p>
          </div>
        </div>
        {detectedSlug && (
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2.5 py-0.5 text-xs text-emerald-300">
            <Sparkles size={12} /> Code: {detectedSlug}
          </span>
        )}
      </div>

      <form onSubmit={handleJoin} className="mt-3.5 flex flex-col gap-2.5 sm:flex-row">
        <input
          type="text"
          value={inviteInput}
          onChange={(e) => {
            setInviteInput(e.target.value)
            if (error) setError('')
          }}
          placeholder="e.g. http://localhost:5173/room/abc123... or room slug"
          aria-label="Paste room invite link"
          className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3.5 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
        />
        <button
          type="submit"
          disabled={joining || !inviteInput.trim()}
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-orange-400 px-5 py-2.5 text-sm font-semibold text-[#1a1208] hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {joining ? 'Joining...' : 'Join Room'}
          <ArrowRight size={15} />
        </button>
      </form>

      {error && (
        <p role="alert" className="mt-2 text-xs text-red-400">
          {error}
        </p>
      )}
    </section>
  )
}

export default InviteLinkJoinBox
