import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { ErrorNote, Source } from './ui'
import { dayKey, dayLabel, displayMark } from '../lib/display'

afterEach(cleanup)

test('shows stale fictional provenance and rejects non-HTTPS source links', () => {
  render(<Source value={{ source: 'mock', source_url: 'javascript:disabled', stale: true }} />)
  expect(screen.getByText('Fictional · stale')).toBeTruthy()
  expect(screen.queryByRole('link')).toBeNull()
})

test('provides a recovery action for errors', () => {
  let retried = false
  render(
    <ErrorNote
      error={new Error('Service unavailable')}
      retry={() => {
        retried = true
      }}
    />,
  )
  screen.getByRole('button', { name: 'Retry' }).click()
  expect(screen.getByRole('alert').textContent).toContain('Service unavailable')
  expect(retried).toBe(true)
})

test('preserves a Dhaka date and keeps actual zero distinct from unknown', () => {
  expect(dayKey(new Date('2027-01-01T20:00:00Z'))).toBe('2027-01-02')
  expect(dayLabel('2027-01-01')).toBe('1 Jan')
  expect(displayMark('0')).toBe('0')
  expect(displayMark(null)).toBe('—')
})
