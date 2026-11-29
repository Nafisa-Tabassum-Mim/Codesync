import { AlertTriangle, Clock, ShieldAlert, ShieldCheck, Terminal } from 'lucide-react'
import {
  formatByteSize,
  getUtf8ByteLength,
  MAX_CODE_BYTES,
  MAX_OUTPUT_BYTES,
} from '../services/securityService'

const TERMINATION_LABELS = {
  output_limit_exceeded: 'Process terminated: output limit exceeded',
  timeout: 'Process terminated: execution time limit exceeded',
  docker_unavailable: 'Sandbox runner unavailable',
}

const ExecutionSecurityBanner = ({
  sourceCode = '',
  rateLimit = null,
  cooldownSeconds = 0,
  securityAlert = null,
  result = null,
  onDismissAlert,
}) => {
  const codeBytes = getUtf8ByteLength(sourceCode)
  const sizeRatio = Math.min(100, Math.round((codeBytes / MAX_CODE_BYTES) * 100))
  const isOversized = codeBytes > MAX_CODE_BYTES

  return (
    <div className="space-y-2.5">
      {/* Compact security & quota status strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 bg-[#0a0c16] px-3.5 py-2 text-xs">
        <div className="flex items-center gap-2">
          <ShieldCheck
            size={15}
            className={isOversized ? 'text-red-400' : 'text-emerald-400'}
          />
          <span className="text-gray-300">
            Payload:{' '}
            <span className={isOversized ? 'font-semibold text-red-400' : 'text-gray-200'}>
              {formatByteSize(codeBytes)} / {formatByteSize(MAX_CODE_BYTES)}
            </span>
            <span className="ml-1.5 text-gray-500">({sizeRatio}%)</span>
          </span>
        </div>

        <div className="flex items-center gap-3 text-gray-400">
          {rateLimit && (
            <span>
              Quota:{' '}
              <span className="font-medium text-orange-300">
                {rateLimit.remaining_minute}/{rateLimit.limit_per_minute}
              </span>{' '}
              per min
            </span>
          )}
          {cooldownSeconds > 0 && (
            <span className="flex items-center gap-1 text-amber-300">
              <Clock size={13} /> Retry in {cooldownSeconds}s
            </span>
          )}
        </div>
      </div>

      {/* Security rejection alert */}
      {securityAlert && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 rounded-xl border border-red-400/50 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200"
        >
          <div className="flex items-start gap-2">
            <ShieldAlert size={16} className="mt-0.5 shrink-0 text-red-400" />
            <div>
              <p className="font-semibold text-red-300">{securityAlert.code}</p>
              <p className="mt-0.5 text-red-100/90">{securityAlert.message}</p>
            </div>
          </div>
          {onDismissAlert && (
            <button
              type="button"
              onClick={onDismissAlert}
              className="shrink-0 text-red-300 hover:text-white"
            >
              Dismiss
            </button>
          )}
        </div>
      )}

      {/* Protected execution output card */}
      {result && (
        <section
          className={`overflow-hidden rounded-xl border bg-[#0a0c16] ${
            result.isError || result.terminatedReason !== 'completed'
              ? 'border-red-400/60'
              : 'border-white/10'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-3.5 py-2 text-xs">
            <span className="flex items-center gap-1.5 font-medium text-gray-200">
              <Terminal size={14} className="text-orange-300" />
              Protected Output
            </span>
            <div className="flex items-center gap-2">
              {result.truncated && (
                <span className="inline-flex items-center gap-1 rounded bg-amber-400/15 px-2 py-0.5 text-amber-300">
                  <AlertTriangle size={12} />
                  Truncated at {formatByteSize(MAX_OUTPUT_BYTES)}
                </span>
              )}
              {result.terminatedReason && result.terminatedReason !== 'completed' && (
                <span className="rounded bg-red-500/20 px-2 py-0.5 text-red-300">
                  {TERMINATION_LABELS[result.terminatedReason] || result.terminatedReason}
                </span>
              )}
            </div>
          </div>

          <pre
            className={`max-h-64 overflow-auto p-3.5 font-mono text-xs whitespace-pre-wrap ${
              result.isError ? 'text-[#f48771]' : 'text-slate-200'
            }`}
          >
            {result.text || '(No output)'}
          </pre>
        </section>
      )}
    </div>
  )
}

export default ExecutionSecurityBanner
