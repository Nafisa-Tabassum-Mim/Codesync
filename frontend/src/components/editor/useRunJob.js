import { useCallback, useEffect, useRef, useState } from 'react'
import { cancelRun, getRun, submitRun } from '../services/api.js'

const POLL_MS = 500
const GIVE_UP_MS = 2 * 60 * 1000 // stop asking if the worker never answers
export const FINISHED = ['completed', 'failed', 'cancelled']

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// Feature 12: runs code as a queued job. Submit it, then ask the server for
// its status every half second until it is completed, failed or cancelled.
export function useRunJob({ onFinished } = {}) {
  const [job, setJob] = useState(null) // the latest status from the server
  const activeIdRef = useRef(null) // the job we are still waiting for
  const onFinishedRef = useRef(onFinished)

  useEffect(() => {
    onFinishedRef.current = onFinished
  })

  // leaving the room stops the polling loop
  useEffect(() => () => {
    activeIdRef.current = null
  }, [])

  const finish = useCallback((finished) => {
    activeIdRef.current = null
    setJob(finished)
    onFinishedRef.current?.(finished)
  }, [])

  const waitUntilDone = useCallback(
    async (jobId) => {
      const startedAt = Date.now()
      while (activeIdRef.current === jobId) {
        await sleep(POLL_MS)
        if (activeIdRef.current !== jobId) return
        if (Date.now() - startedAt > GIVE_UP_MS) {
          finish({ jobId, status: 'failed', error: 'The code runner did not answer. Please try again.' })
          return
        }
        let latest
        try {
          latest = await getRun(jobId)
        } catch (error) {
          if (error.response?.status === 404) {
            finish({ jobId, status: 'failed', error: 'This run no longer exists.' })
            return
          }
          continue // a network hiccup: just ask again
        }
        if (activeIdRef.current !== jobId) return
        if (FINISHED.includes(latest.status)) {
          finish(latest)
          return
        }
        setJob(latest)
      }
    },
    [finish],
  )

  // errors from submitting (429 quota, 400 bad input...) are thrown to the caller
  const run = useCallback(
    async (language, sourceCode, stdin, where) => {
      activeIdRef.current = null // forget any older job
      const created = await submitRun(language, sourceCode, stdin, where)
      activeIdRef.current = created.jobId
      setJob(created)
      waitUntilDone(created.jobId)
    },
    [waitUntilDone],
  )

  // the polling loop picks up the final "cancelled" status
  const cancel = useCallback(async () => {
    const jobId = activeIdRef.current
    if (!jobId) return
    const latest = await cancelRun(jobId)
    if (activeIdRef.current === jobId && !FINISHED.includes(latest.status)) setJob(latest)
  }, [])

  const isActive = Boolean(job) && !FINISHED.includes(job.status)
  return { job, isActive, run, cancel }
}
