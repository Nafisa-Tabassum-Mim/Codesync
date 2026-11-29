import { useCallback, useEffect, useState } from 'react'
import {
  executeProtectedCode,
  getRateLimitStatus,
  sanitizeOutputText,
  validateCodeClientSide,
} from '../services/securityService'

export function useProtectedExecution() {
  const [isRunning, setIsRunning] = useState(false)
  const [result, setResult] = useState(null)
  const [securityAlert, setSecurityAlert] = useState(null)
  const [rateLimit, setRateLimit] = useState(null)
  const [cooldownSeconds, setCooldownSeconds] = useState(0)

  useEffect(() => {
    let cancelled = false
    getRateLimitStatus()
      .then((status) => {
        if (!cancelled) setRateLimit(status)
      })
      .catch(() => {
        // user may not be logged in yet; ignore quietly
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (cooldownSeconds <= 0) return undefined
    const timer = setInterval(() => {
      setCooldownSeconds((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => clearInterval(timer)
  }, [cooldownSeconds])

  const runProtected = useCallback(async ({ language, sourceCode, filename = null, stdin = '' }) => {
    const check = validateCodeClientSide(sourceCode, language, filename)
    if (!check.valid) {
      const first = check.issues[0]
      setSecurityAlert({
        type: check.chars > 50_000 || check.bytes > 50_000 ? 'oversized' : 'blocked',
        code: first.code,
        message: first.message,
      })
      return null
    }

    setSecurityAlert(null)
    setIsRunning(true)
    try {
      const response = await executeProtectedCode({ language, sourceCode, filename, stdin })
      const cleanOutput = sanitizeOutputText(response.run.output)
      const normalized = {
        text: cleanOutput,
        isError: Boolean(response.run.stderr),
        truncated: response.run.truncated,
        terminatedReason: response.run.terminated_reason,
        outputBytes: response.run.output_bytes,
        code: response.run.code,
      }
      setResult(normalized)
      if (response.rate_limit) setRateLimit(response.rate_limit)
      return normalized
    } catch (err) {
      if (err.status === 429) {
        const retry = err.rateHeaders?.retryAfter || 2
        setCooldownSeconds(retry)
        setSecurityAlert({
          type: 'rate_limit',
          code: 'RATE_LIMIT_EXCEEDED',
          message: err.message || `Rate limit reached. Try again in ${retry}s.`,
        })
      } else if (err.status === 413) {
        setSecurityAlert({
          type: 'oversized',
          code: 'CODE_TOO_LARGE',
          message: err.message || 'Submitted code exceeds the allowed size limit.',
        })
      } else if (err.status === 401) {
        setSecurityAlert({
          type: 'auth',
          code: 'UNAUTHENTICATED',
          message: 'Please log in to execute code.',
        })
      } else {
        setSecurityAlert({
          type: 'blocked',
          code: 'SECURITY_REJECTED',
          message: err.message || 'Execution blocked by security policy.',
        })
      }
      return null
    } finally {
      setIsRunning(false)
    }
  }, [])

  const clearAlert = useCallback(() => setSecurityAlert(null), [])

  return {
    isRunning,
    result,
    securityAlert,
    rateLimit,
    cooldownSeconds,
    runProtected,
    clearAlert,
  }
}
