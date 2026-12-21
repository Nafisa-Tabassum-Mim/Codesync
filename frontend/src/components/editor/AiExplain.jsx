import { useEffect, useState } from 'react'
import { Hourglass, LoaderCircle, Sparkles, X } from 'lucide-react'
import { explainError } from '../services/api.js'
import { countChars, formatWait, secondsLeft } from './runLimits.js'
import {
  AI_MAX_CODE_CHARS,
  aiErrorText,
  canExplain,
  inlinePieces,
  outputForAi,
  readAiLimit,
  splitAnswer,
} from './aiExplain.js'

// Feature 26: "Explain this error" under a failed run. Only the person who
// asks sees the answer; nothing is sent to the rest of the room.
const AiExplain = ({ roomSlug, language, editorRef, result, isActive, isOffline }) => {
  // the answer belongs to one result: a new run hides it (no effect needed)
  const [state, setState] = useState({ forResult: null, answer: null, error: null, remaining: null })
  const [loading, setLoading] = useState(false)
  const [limit, setLimit] = useState(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!limit) return
    const timer = setInterval(() => {
      const time = Date.now()
      setNow(time)
      if (time >= limit.until) setLimit(null)
    }, 1000)
    return () => clearInterval(timer)
  }, [limit])

  if (!canExplain(result, isActive)) return null

  const mine = state.forResult === result
  const wait = secondsLeft(limit, now)

  const ask = async () => {
    const code = editorRef.current?.getValue() ?? ''
    if (!code.trim() || loading || wait > 0 || isOffline) return
    if (countChars(code) > AI_MAX_CODE_CHARS) {
      setState({
        forResult: result,
        answer: null,
        error: `AI help works on code up to ${AI_MAX_CODE_CHARS.toLocaleString('en-US')} characters. Copy the part with the error into a new file and try again.`,
        remaining: null,
      })
      return
    }
    setLoading(true)
    try {
      const data = await explainError(roomSlug, { language, code, output: outputForAi(result) })
      setState({ forResult: result, answer: data.explanation, error: null, remaining: data.remaining })
    } catch (error) {
      const refused = readAiLimit(error)
      if (refused) {
        setNow(Date.now())
        setLimit(refused)
      }
      setState({ forResult: result, answer: null, error: refused?.message ?? aiErrorText(error), remaining: null })
    } finally {
      setLoading(false)
    }
  }

  const close = () => setState({ forResult: null, answer: null, error: null, remaining: null })

  return (
    <div className="flex max-h-[45%] min-h-0 flex-col gap-2">
      {!(mine && state.answer) && (
        <button
          type="button"
          onClick={ask}
          disabled={loading || wait > 0 || isOffline}
          title={isOffline ? 'AI help needs a connection' : 'Ask AI why this run failed'}
          className="flex items-center justify-center gap-2 rounded-xl border border-violet-400/40 bg-violet-500/10 py-2 text-sm font-semibold text-violet-100 hover:bg-violet-500/20 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <LoaderCircle size={15} className="animate-spin" />
          ) : wait > 0 ? (
            <Hourglass size={15} />
          ) : (
            <Sparkles size={15} />
          )}
          {loading ? 'Asking AI...' : wait > 0 ? `Ask AI again in ${formatWait(wait)}` : 'Explain this error'}
        </button>
      )}

      {mine && state.error && (
        <p role="alert" className="rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-100">
          {state.error}
        </p>
      )}

      {mine && state.answer && (
        <section
          aria-label="AI explanation"
          className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-violet-400/40 bg-[#0f0d1f]"
        >
          <div className="flex items-center justify-between gap-2 border-b border-violet-400/20 px-4 py-2">
            <h3 className="flex items-center gap-2 text-sm font-medium text-violet-100">
              <Sparkles size={14} className="text-violet-300" /> AI explanation
            </h3>
            <button
              type="button"
              onClick={close}
              aria-label="Close AI explanation"
              className="rounded p-1 text-gray-400 hover:bg-white/10 hover:text-gray-200"
            >
              <X size={14} />
            </button>
          </div>
          <div className="min-h-0 flex-1 space-y-2 overflow-auto px-4 py-3 text-sm text-slate-200">
            {splitAnswer(state.answer).map((piece, i) =>
              piece.type === 'code' ? (
                <pre key={i} className="overflow-x-auto rounded-lg bg-black/40 px-3 py-2 font-mono text-xs text-emerald-200">
                  {piece.value}
                </pre>
              ) : (
                <p key={i} className="whitespace-pre-wrap leading-relaxed">
                  {inlinePieces(piece.value).map((part, j) =>
                    part.type === 'bold' ? (
                      <strong key={j} className="font-semibold text-white">
                        {part.value}
                      </strong>
                    ) : part.type === 'code' ? (
                      <code key={j} className="rounded bg-black/40 px-1 font-mono text-xs text-emerald-200">
                        {part.value}
                      </code>
                    ) : (
                      part.value
                    ),
                  )}
                </p>
              ),
            )}
          </div>
          <p className="border-t border-violet-400/20 px-4 py-1.5 text-[11px] text-gray-500">
            AI can be wrong: check before you change your code. Only you see this.
            {state.remaining != null && ` ${state.remaining} left in the next 10 minutes.`}
          </p>
        </section>
      )}
    </div>
  )
}

export default AiExplain
