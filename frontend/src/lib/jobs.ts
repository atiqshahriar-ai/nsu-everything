import { useRef, useState, useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, ApiError, explain, take, type Schema } from './api'

function pause(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const cancel = () => {
      clearTimeout(timer)
      reject(new DOMException('Cancelled', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel)
      resolve()
    }, ms)
    if (signal.aborted) cancel()
    else signal.addEventListener('abort', cancel, { once: true })
  })
}

export function useJob() {
  const controller = useRef<AbortController | null>(null)
  const query = useQueryClient()
  const [job, setJob] = useState<Schema['JobView'] | null>(null)
  const [busy, setBusy] = useState(false)
  const [fault, setFault] = useState('')
  useEffect(() => () => controller.current?.abort(), [])

  async function run(start: () => Promise<Schema['Accepted']>, done?: (job: Schema['JobView']) => void) {
    controller.current?.abort()
    const active = new AbortController()
    controller.current = active
    const signal = active.signal
    setFault('')
    setJob(null)
    setBusy(true)
    try {
      const accepted = await start()
      const limit = Date.now() + 180_000
      let failures = 0
      while (Date.now() < limit && !signal.aborted) {
        try {
          const state = await take(
            api.GET('/api/v1/sync/jobs/{job_id}', {
              params: { path: { job_id: accepted.job_id } },
              signal,
            }),
          )
          if (signal.aborted) return
          setJob(state)
          failures = 0
          if (['succeeded', 'failed', 'cancelled'].includes(state.state)) {
            void query.invalidateQueries()
            if (state.state !== 'succeeded') {
              throw new ApiError(
                state.error_code || state.state,
                422,
                explain(state.error_code || state.state),
              )
            }
            done?.(state)
            return
          }
          const waiting = Date.parse(state.available_at) - Date.now()
          await pause(Math.max(850, Math.min(waiting, 5000)), signal)
        } catch (error) {
          if (signal.aborted) return
          if ((error instanceof ApiError && error.status < 500) || ++failures > 3) throw error
          await pause(failures * 1000, signal)
        }
      }
      if (!signal.aborted) setFault('This job is still running. Follow it in Connected Accounts.')
    } catch (error) {
      if (!signal.aborted)
        setFault(error instanceof Error ? error.message : 'The job could not be followed.')
    } finally {
      if (controller.current === active) setBusy(false)
    }
  }
  return { job, busy, fault, run, stop: () => controller.current?.abort() }
}
