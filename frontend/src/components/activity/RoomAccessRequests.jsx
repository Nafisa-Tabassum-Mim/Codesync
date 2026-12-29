import { useEffect, useState } from 'react'
import { Check, Mail, X } from 'lucide-react'
import { toast } from 'react-toastify'
import { acceptJoinRequest, getPendingJoinRequests, rejectJoinRequest } from '../services/joinRequestService'

// the owner's accept/reject box, shown in My Rooms and Recent Activity
const RoomAccessRequests = ({ onReviewed }) => {
  const [requests, setRequests] = useState([])
  const [requestError, setRequestError] = useState('')
  const [decision, setDecision] = useState(null)
  const [reviewing, setReviewing] = useState(false)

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
      onReviewed?.()
    } catch (err) {
      toast.error(err.message || 'Could not review the join request')
    } finally {
      setReviewing(false)
    }
  }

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
    </>
  )
}

export default RoomAccessRequests
