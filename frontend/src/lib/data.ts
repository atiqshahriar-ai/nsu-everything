import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, take } from './api'

export const useCourses = (termId?: string) =>
  useQuery({
    queryKey: ['courses', termId],
    queryFn: () =>
      take(
        api.GET('/api/v1/courses', { params: { query: { limit: 100, term_id: termId || undefined } } }),
      ),
  })
export const useTerms = () =>
  useQuery({
    queryKey: ['terms'],
    queryFn: () => take(api.GET('/api/v1/terms', { params: { query: { limit: 100 } } })),
  })

export function useSave() {
  const cache = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [notice, setNotice] = useState('')
  async function run<T>(operation: () => Promise<T>, message = 'Saved', after?: (data: T) => void) {
    setBusy(true)
    setError(null)
    setNotice('')
    try {
      const value = await operation()
      setNotice(message)
      after?.(value)
      await cache.invalidateQueries()
      return value
    } catch (failure) {
      setError(failure)
      return undefined
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, notice, run }
}
