export function dayKey(value = new Date(), timeZone = 'Asia/Dhaka') {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(value)
  return ['year', 'month', 'day'].map((part) => parts.find((p) => p.type === part)?.value).join('-')
}

export function dayDate(value: string) {
  return new Date(value + 'T12:00:00Z')
}

export function dayLabel(day: string | null | undefined, style: 'short' | 'long' = 'short') {
  if (!day) return 'Date unavailable'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    day: 'numeric',
    month: style,
    ...(style === 'long' ? { year: 'numeric', weekday: 'long' } : {}),
  }).format(dayDate(day))
}

export function clockLabel(timestamp?: string | null, timeZone = 'Asia/Dhaka') {
  return timestamp
    ? new Intl.DateTimeFormat('en-GB', {
        timeZone,
        hour: 'numeric',
        minute: '2-digit',
      }).format(new Date(timestamp))
    : 'All day'
}

export function stampLabel(timestamp?: string | null, timeZone = 'Asia/Dhaka') {
  return timestamp
    ? dayLabel(dayKey(new Date(timestamp), timeZone)) + ' · ' + clockLabel(timestamp, timeZone)
    : '—'
}

export function displayMark(value: string | number | null | undefined, digits = 2) {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat('en', { maximumFractionDigits: digits }).format(Number(value))
}

const colors = ['#e07a5f', '#aabf9e', '#b5a7dc', '#e0b375', '#91b7be']
export function courseColor(value: string) {
  let index = 0
  for (const char of value) index = (index + char.charCodeAt(0)) % colors.length
  return colors[index]
}

export const nameKey = (value: string) => value.replaceAll('_', ' ')
