import { useState } from 'react'

// Popup the room owner sees when someone asks to join, like "Admit" in a
// video call. Stays until the owner admits, denies or closes it; closed
// requests are still in the Activity panel.
export default function JoinRequestToast({ request, onAdmit, onDeny, onDone }) {
  const [busy, setBusy] = useState(null) // 'admit' | 'deny' | null
  const [error, setError] = useState('')
  const asEditor = request.requested_role === 'editor'

  const act = async (kind) => {
    setBusy(kind)
    setError('')
    try {
      await (kind === 'admit' ? onAdmit() : onDeny())
      onDone?.()
    } catch (err) {
      setError(err.message || 'Something went wrong')
      setBusy(null)
    }
  }

  return (
    <div className="text-sm" aria-label={`Join request from ${request.name}`}>
      <p>
        <strong>{request.name}</strong> wants to join as {asEditor ? 'an editor' : 'a viewer'}
      </p>
      {request.email && <p className="mt-0.5 text-xs text-gray-400">{request.email}</p>}
      <div className="mt-2 flex gap-2">
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => act('admit')}
          className="rounded bg-orange-400 px-3 py-1 text-xs font-semibold text-black hover:bg-orange-300 disabled:opacity-50"
        >
          {busy === 'admit' ? 'Admitting...' : 'Admit'}
        </button>
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => act('deny')}
          className="rounded border border-white/20 px-3 py-1 text-xs text-gray-200 hover:border-red-400/60 hover:text-red-300 disabled:opacity-50"
        >
          {busy === 'deny' ? 'Denying...' : 'Deny'}
        </button>
      </div>
      {error && <p role="alert" className="mt-1.5 text-xs text-red-300">{error}</p>}
    </div>
  )
}
