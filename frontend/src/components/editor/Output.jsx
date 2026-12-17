import { useEffect, useState } from 'react'
import { toast } from 'react-toastify'
import { Hourglass, LoaderCircle, Play, Square, TriangleAlert } from 'lucide-react'
import { LANGUAGE_LABELS } from './constants.js'
import {
  MAX_CODE_CHARS,
  codeTooLargeMessage,
  countChars,
  errorText,
  formatWait,
  readRunLimit,
  secondsLeft,
} from './runLimits.js'
import { useRunJob } from './useRunJob.js'
import AiExplain from './AiExplain.jsx'
import { isRunShortcut } from './editorShortcuts.js'

const MAX_STDIN_CHARS = 64 * 1024

// Feature 12: the job's status, shown as a badge
const STATUS = {
  queued: { label: 'Queued', className: 'bg-yellow-400/15 text-yellow-200' },
  running: { label: 'Running', className: 'bg-sky-400/15 text-sky-200' },
  completed: { label: 'Completed', className: 'bg-emerald-400/15 text-emerald-200' },
  failed: { label: 'Failed', className: 'bg-red-400/15 text-red-200' },
  cancelled: { label: 'Cancelled', className: 'bg-white/10 text-gray-300' },
}

// what the output panel shows for a finished job (it is also sent to the room)
function toResult(job) {
  if (job.status === 'failed') {
    return { text: '', isError: true, message: job.error || 'The run failed.' }
  }
  if (!job.result) {
    return { text: '', isError: false, message: 'The run was cancelled.' } // cancelled while queued
  }
  const { run, limits } = job.result
  return {
    text: run.output,
    isError: Boolean(run.stderr) || run.verdict !== 'ok',
    message: run.message, // Feature 11: which limit stopped the program
    limits: limits?.summary,
  }
}

const Output = ({
  editorRef,
  language,
  result,
  onResult,
  isOffline = false,
  codeChars = 0,
  runRef,
  roomSlug,
}) => {
  const [stdin, setStdin] = useState('')
  const [submitting, setSubmitting] = useState(false)
  // Feature 13a: set when the server refused a run for being too frequent
  const [runLimit, setRunLimit] = useState(null)
  const [now, setNow] = useState(() => Date.now())
  const { job, isActive, run, cancel } = useRunJob({
    onFinished: (finished) => onResult(toResult(finished)),
  })

  // tick once a second while Run is paused, so the button counts down
  useEffect(() => {
    if (!runLimit) return
    const timer = setInterval(() => {
      const time = Date.now()
      setNow(time)
      if (time >= runLimit.until) setRunLimit(null)
    }, 1000)
    return () => clearInterval(timer)
  }, [runLimit])

  const runnable = Boolean(LANGUAGE_LABELS[language])
  const busy = submitting || isActive
  const queued = isActive && job.status === 'queued'
  const wait = secondsLeft(runLimit, now)
  const tooLarge = codeChars > MAX_CODE_CHARS // Feature 13a

  const canRun = !busy && runnable && !isOffline && wait === 0 && !tooLarge

  const runCode = async () => {
    const sourceCode = editorRef.current?.getValue()
    if (!sourceCode || !canRun) return // Ctrl+Enter follows the same rules as the button
    // Feature 13a: the server would refuse it anyway, so say so straight away
    const chars = countChars(sourceCode)
    if (chars > MAX_CODE_CHARS) {
      toast.error(codeTooLargeMessage(chars), { toastId: 'run-error' })
      return
    }
    try {
      setSubmitting(true)
      await run(language, sourceCode, stdin)
    } catch (error) {
      console.log(error)
      const limit = readRunLimit(error)
      if (limit) {
        setNow(Date.now())
        setRunLimit(limit)
      } else {
        toast.error(errorText(error), { toastId: 'run-error' })
      }
    } finally {
      setSubmitting(false)
    }
  }

  // Feature 13d: the editor's Ctrl+Enter calls this
  useEffect(() => {
    if (runRef) runRef.current = runCode
  })

  const cancelCode = async () => {
    try {
      await cancel()
    } catch (error) {
      toast.error(errorText(error), { toastId: 'cancel-error' })
    }
  }

  const status = job ? STATUS[job.status] : null
  // our status badge belongs to our own run, not to output someone else shared
  const showStatus = status && (isActive || !result?.by)

  return (
    <aside className="flex h-[55vh] min-h-0 flex-col gap-3 lg:h-auto">
      <div className="flex gap-2">
        <button
          type="button"
          onClick={runCode}
          disabled={!canRun}
          title={
            isOffline
              ? 'Running code needs a connection'
              : tooLarge
                ? codeTooLargeMessage(codeChars)
                : wait > 0
                  ? runLimit.message
                  : runnable
                    ? 'Run Code (Ctrl+Enter)'
                    : 'Only Python, JavaScript, TypeScript and Java files can be run'
          }
          className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-orange-400 py-3 text-sm font-semibold text-[#1a1208] shadow-lg shadow-orange-500/20 hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {busy ? (
            <LoaderCircle size={16} className="animate-spin" />
          ) : wait > 0 ? (
            <Hourglass size={16} />
          ) : (
            <Play size={16} fill="currentColor" />
          )}
          {queued
            ? 'Waiting in queue...'
            : busy
              ? 'Running...'
              : wait > 0
                ? runLimit.cooldown
                  ? `Run paused · ${formatWait(wait)}`
                  : `Try again in ${formatWait(wait)}`
                : 'Run Code'}
        </button>
        {isActive && (
          <button
            type="button"
            onClick={cancelCode}
            disabled={job.cancelRequested}
            className="flex items-center gap-2 rounded-xl border border-red-400/50 px-4 text-sm font-semibold text-red-200 hover:bg-red-500/15 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Square size={13} fill="currentColor" />
            {job.cancelRequested ? 'Stopping...' : 'Cancel'}
          </button>
        )}
      </div>
      {tooLarge && !isOffline && (
        // Feature 13a: the server would refuse it, so Run is off until the code is smaller
        <p className="flex items-start gap-2 rounded-lg border border-red-400/30 bg-red-500/10 px-3 py-2 text-xs text-red-200">
          <TriangleAlert size={14} className="mt-0.5 shrink-0 text-red-300" />
          <span>{codeTooLargeMessage(codeChars)}. Make it smaller to run it.</span>
        </p>
      )}
      {wait > 0 && !isOffline && !tooLarge && (
        // Feature 13a: why Run is not available right now
        <p className="flex items-start gap-2 rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-100">
          <Hourglass size={14} className="mt-0.5 shrink-0 text-amber-300" />
          <span>
            {runLimit.cooldown
              ? 'Run is paused for 2 minutes because the run limit was reached 3 times in 5 minutes.'
              : 'Too many runs. You can run code 10 times a minute.'}
          </span>
        </p>
      )}
      {isOffline ? (
        // Feature 9: editing works offline, running code does not
        <p className="text-xs text-gray-400">
          You are offline. Your edits are saved on this device and will sync when you are
          back online. Running code needs a connection.
        </p>
      ) : (
        !runnable && (
          <p className="text-xs text-gray-400">
            Run is available for Python, JavaScript, TypeScript and Java files.
          </p>
        )
      )}

      {/* Feature 12: input for the program */}
      <div className="flex flex-col gap-1.5">
        <label htmlFor="stdin" className="text-xs font-medium text-gray-300">
          Input (stdin)
        </label>
        <textarea
          id="stdin"
          value={stdin}
          onChange={(e) => setStdin(e.target.value)}
          onKeyDown={(e) => {
            if (!isRunShortcut(e)) return
            e.preventDefault()
            runCode()
          }}
          maxLength={MAX_STDIN_CHARS}
          rows={3}
          disabled={busy}
          spellCheck={false}
          placeholder="Text your program reads with input(), Scanner or readline. One value per line."
          className="resize-y rounded-xl border border-white/10 bg-[#0a0c16] px-3 py-2 font-mono text-sm text-slate-200 outline-none placeholder:text-gray-500 focus:border-orange-400/60 disabled:opacity-60"
        />
      </div>

      <section
        className={`flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border bg-[#0a0c16] ${
          result?.isError && !isActive ? 'border-red-400/60' : 'border-white/10'
        }`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-white/10 px-4 py-2.5">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-medium text-gray-200">Output</h2>
            {showStatus && (
              <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${status.className}`}>
                {status.label}
              </span>
            )}
          </div>
          {result?.by && !isActive && <span className="text-xs text-gray-400">Run by {result.by}</span>}
        </div>

        {/* Feature 11: which limit stopped the program, e.g. "Memory limit exceeded: more than 128 MB." */}
        {result?.message && !isActive && (
          <div className="flex items-start gap-2 border-b border-amber-400/20 bg-amber-400/10 px-4 py-2.5 text-sm text-amber-100">
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-amber-300" />
            <span>{result.message}</span>
          </div>
        )}

        <div
          className={`min-h-0 flex-1 overflow-auto p-4 font-mono text-sm ${
            result?.isError && !isActive ? 'text-[#f48771]' : 'text-slate-200'
          }`}
        >
          {isActive ? (
            <p className="text-gray-400">
              {queued ? 'Waiting for a free runner...' : 'Running your program...'}
            </p>
          ) : result ? (
            result.text.split('\n').map((line, i) => (
              <p key={i} className="whitespace-pre-wrap">
                {line}
              </p>
            ))
          ) : (
            <p className="text-gray-500">Click "Run Code" to see the output here</p>
          )}
        </div>

        {/* Feature 11: the limits that applied to this run */}
        {result?.limits && !isActive && (
          <p className="border-t border-white/10 px-4 py-1.5 text-[11px] text-gray-500">
            Limits: {result.limits}
          </p>
        )}
      </section>

      {/* Feature 26: ask AI why the run failed */}
      <AiExplain
        roomSlug={roomSlug}
        language={language}
        editorRef={editorRef}
        result={result}
        isActive={isActive}
        isOffline={isOffline}
      />
    </aside>
  )
}

export default Output
