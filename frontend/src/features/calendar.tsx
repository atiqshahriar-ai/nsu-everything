import { useState, type CSSProperties, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronLeft, ChevronRight, Clock3, Plus } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useWorkspace } from '../app/context'
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Heading,
  Loading,
  Pill,
  Section,
  Source,
} from '../components/ui'
import { api, take, type Schema } from '../lib/api'
import { useCourses, useSave } from '../lib/data'
import { clockLabel, courseColor, dayDate, dayKey, dayLabel } from '../lib/display'

export function shiftDay(key: string, change: number) {
  const date = dayDate(key)
  date.setUTCDate(date.getUTCDate() + change)
  return date.toISOString().slice(0, 10)
}
const monthStart = (key: string) => key.slice(0, 7) + '-01'
export function weekStart(key: string) {
  return shiftDay(key, -((dayDate(key).getUTCDay() + 6) % 7))
}
export function shiftMonth(key: string, change: number) {
  const date = dayDate(monthStart(key))
  date.setUTCMonth(date.getUTCMonth() + change)
  return date.toISOString().slice(0, 10)
}
const kinds = ['deadline', 'exam', 'class', 'university', 'personal'] as const

function EventForm({
  selected,
  initial,
  onDone,
}: {
  selected?: Schema['CalendarItem']
  initial: string
  onDone: (id: string) => void
}) {
  const course = useCourses()
  const save = useSave()
  const event = selected?.data
  const time = (stamp?: string | null) => (stamp ? clockLabel(stamp) : '')
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const values = new FormData(e.currentTarget)
    const field = (key: string) => String(values.get(key) || '')
    const day = field('day'),
      start = field('start'),
      end = field('end')
    const body: Schema['EventInput'] = {
      course_id: field('course') || null,
      event: {
        title: field('title'),
        kind: field('kind') as Schema['Event']['kind'],
        day,
        starts_at: start ? day + 'T' + start + ':00+06:00' : null,
        ends_at: end ? (field('end_day') || day) + 'T' + end + ':00+06:00' : null,
        classification: 'confirmed',
        timezone: 'Asia/Dhaka',
      },
    }
    if (selected)
      void save.run(
        () =>
          take(
            api.PUT('/api/v1/calendar/{event_id}', {
              params: { path: { event_id: selected.id } },
              body,
            }),
          ),
        'Event saved',
        (value) => onDone(value.id),
      )
    else
      void save.run(
        () => take(api.POST('/api/v1/calendar', { body })),
        'Event created',
        (value) => onDone(value.id),
      )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <Field label="Event title">
        <input name="title" defaultValue={event?.title || ''} required maxLength={240} />
      </Field>
      <div className="form-grid">
        <Field label="Event date">
          <input type="date" name="day" required defaultValue={event?.day || initial} />
        </Field>
        <Field label="Kind">
          <select name="kind" defaultValue={event?.kind || 'personal'}>
            {kinds.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </Field>
        <Field label="Course">
          <select name="course" defaultValue={selected?.course_id || ''}>
            <option value="">No course</option>
            {course.data?.items.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} · {c.title}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div className="form-grid">
        <Field label="Start time (Dhaka, optional)">
          <input type="time" name="start" defaultValue={time(event?.starts_at)} />
        </Field>
        <Field label="End time (Dhaka, optional)">
          <input type="time" name="end" defaultValue={time(event?.ends_at)} />
        </Field>
        <Field label="End date (for multi-day events)">
          <input
            type="date"
            name="end_day"
            defaultValue={event?.ends_at ? dayKey(new Date(event.ends_at)) : ''}
          />
        </Field>
      </div>
      <ErrorNote error={save.error} />
      <Button type="submit" className="primary" disabled={save.busy}>
        Save event
      </Button>
    </form>
  )
}

function EventDetails({ id, close }: { id: string; close: () => void }) {
  const { profile } = useWorkspace()
  const [edit, setEdit] = useState(false)
  const [remove, setRemove] = useState(false)
  const entry = useQuery({
    queryKey: ['event', id],
    queryFn: () => take(api.GET('/api/v1/calendar/{event_id}', { params: { path: { event_id: id } } })),
  })
  const save = useSave()
  if (entry.isPending) return <Loading />
  if (entry.error || !entry.data)
    return <ErrorNote error={entry.error} retry={() => void entry.refetch()} />
  const event = entry.data
  const writable = ['manual', 'ai'].includes(event.provenance.source)
  return (
    <Section title={event.data.title} className="panel" action={<Button onClick={close}>Close</Button>}>
      <div className="actions">
        <Pill>{event.data.kind}</Pill>
        <Pill>{event.data.classification}</Pill>
        <Source value={event.provenance} />
      </div>
      <p>
        {dayLabel(event.data.day, 'long')} ·{' '}
        {clockLabel(event.data.starts_at, profile.settings.timezone)}
        {event.data.ends_at && ' – ' + clockLabel(event.data.ends_at, profile.settings.timezone)}
      </p>
      {event.conflict_ids.map((conflict) => (
        <p key={conflict} className="warn-text">
          Time overlaps <Link to={'?event=' + conflict}>another event</Link>.
        </p>
      ))}
      {event.possible_duplicate_ids.map((duplicate) => (
        <p key={duplicate} className="warn-text">
          Review a <Link to={'?event=' + duplicate}>possible duplicate</Link>.
        </p>
      ))}
      {writable && (
        <div className="actions">
          <Button onClick={() => setEdit(!edit)}>{edit ? 'Cancel editing' : 'Edit event'}</Button>
          <Button className="danger" onClick={() => setRemove(!remove)}>
            Delete event
          </Button>
        </div>
      )}
      {edit && (
        <EventForm
          selected={event}
          initial={event.data.day}
          onDone={() => {
            setEdit(false)
            void entry.refetch()
          }}
        />
      )}
      {remove && (
        <div className="notice">
          <span>Delete this event and its reminder?</span>
          <Button
            className="danger"
            disabled={save.busy}
            onClick={() =>
              void save.run(
                () =>
                  take(
                    api.DELETE('/api/v1/calendar/{event_id}', { params: { path: { event_id: id } } }),
                  ),
                'Event deleted',
                close,
              )
            }
          >
            Confirm deletion
          </Button>
        </div>
      )}
      <ErrorNote error={save.error} />
    </Section>
  )
}

export function Calendar() {
  const [query, setQuery] = useSearchParams()
  const { profile } = useWorkspace()
  const [anchor, setAnchor] = useState(dayKey)
  const [view, setView] = useState<'Month' | 'Week' | 'Agenda'>('Month')
  const [create, setCreate] = useState(false)
  const [selected, setSelected] = useState('')
  const start =
    view === 'Month' ? weekStart(monthStart(anchor)) : view === 'Week' ? weekStart(anchor) : anchor
  const count = view === 'Month' ? 42 : view === 'Week' ? 7 : 30
  const end = shiftDay(start, count - 1)
  const courses = useCourses()
  const events = useQuery({
    queryKey: ['calendar', start, end],
    queryFn: async () => {
      const all: Schema['CalendarItem'][] = []
      for (let offset: number | null = 0; offset != null;) {
        const page: Schema['Page_CalendarItem_'] = await take(
          api.GET('/api/v1/calendar', { params: { query: { start, end, limit: 100, offset } } }),
        )
        all.push(...page.items)
        offset = page.next_offset
      }
      return all
    },
  })
  const eventId = query.get('event')
  const title = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC',
    month: 'long',
    year: 'numeric',
  }).format(dayDate(anchor))
  const color = (event: Schema['CalendarItem']) =>
    courseColor(courses.data?.items.find((c) => c.id === event.course_id)?.code || event.data.kind)
  const visible = selected
    ? events.data?.filter(
        (e) =>
          e.data.day === selected ||
          (e.data.day < selected && e.data.ends_at && dayKey(new Date(e.data.ends_at)) >= selected),
      )
    : events.data
  function move(change: number) {
    setSelected('')
    setAnchor(view === 'Month' ? shiftMonth(anchor, change) : shiftDay(anchor, count * change))
  }
  return (
    <div className="page calendar-page">
      <Heading
        title="Calendar"
        detail="Classes, deadlines and personal events in one schedule."
        actions={
          <Button className="primary" onClick={() => setCreate(!create)}>
            <Plus size={17} /> New event
          </Button>
        }
      />
      {create && (
        <Section
          title="New calendar event"
          className="panel"
          action={<Button onClick={() => setCreate(false)}>Cancel</Button>}
        >
          <EventForm
            initial={selected || dayKey()}
            onDone={(id) => {
              setCreate(false)
              setQuery({ event: id })
            }}
          />
        </Section>
      )}
      {eventId && <EventDetails key={eventId} id={eventId} close={() => setQuery({})} />}
      <div className="calendar-toolbar">
        <div className="actions">
          <Button className="icon-button" aria-label="Previous period" onClick={() => move(-1)}>
            <ChevronLeft size={19} />
          </Button>
          <h2>{title}</h2>
          <Button className="icon-button" aria-label="Next period" onClick={() => move(1)}>
            <ChevronRight size={19} />
          </Button>
          <Button
            onClick={() => {
              setAnchor(dayKey())
              setSelected('')
            }}
          >
            Today
          </Button>
        </div>
        <div className="tabs compact">
          {(['Month', 'Week', 'Agenda'] as const).map((mode) => (
            <Button
              key={mode}
              className={view === mode ? 'selected' : ''}
              aria-pressed={view === mode}
              onClick={() => {
                setSelected('')
                setView(mode)
              }}
            >
              {mode}
            </Button>
          ))}
        </div>
      </div>
      <ErrorNote error={events.error} retry={() => void events.refetch()} />
      {view !== 'Agenda' && (
        <div className={'calendar-grid ' + (view === 'Week' ? 'calendar-week' : '')}>
          <div className="weekday-row">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((day) => (
              <span key={day}>{day}</span>
            ))}
          </div>
          <div className="calendar-days">
            {Array.from({ length: count }, (_, index) => {
              const day = shiftDay(start, index),
                dayEvents =
                  events.data?.filter(
                    (event) =>
                      event.data.day === day ||
                      (event.data.day < day &&
                        event.data.ends_at &&
                        dayKey(new Date(event.data.ends_at)) >= day),
                  ) || []
              return (
                <div
                  key={day}
                  className={
                    'calendar-day ' +
                    (day.slice(0, 7) !== anchor.slice(0, 7) ? 'outside' : '') +
                    (selected === day ? ' day-selected' : '')
                  }
                >
                  <button
                    className={'day-trigger ' + (day === dayKey() ? 'today' : '')}
                    aria-label={dayLabel(day, 'long')}
                    aria-pressed={selected === day}
                    onClick={() => setSelected(selected === day ? '' : day)}
                  >
                    {Number(day.slice(8))}
                    {!!dayEvents.length && <i style={{ background: color(dayEvents[0]) }} />}
                  </button>
                  <div className="day-events">
                    {dayEvents.slice(0, 3).map((event) => (
                      <button
                        type="button"
                        className="calendar-event"
                        style={{ '--course': color(event) } as CSSProperties}
                        key={event.id}
                        onClick={() => setQuery({ event: event.id })}
                      >
                        {event.data.title}
                      </button>
                    ))}
                    {dayEvents.length > 3 && (
                      <button className="extra-events" onClick={() => setSelected(day)}>
                        +{dayEvents.length - 3} more
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
      <Section
        title={selected ? dayLabel(selected, 'long') : 'Agenda'}
        className="panel"
        action={<CalendarDays size={18} />}
      >
        {events.isPending ? (
          <Loading />
        ) : visible?.length ? (
          <ul className="clean-list">
            {visible.map((event) => (
              <li key={event.id}>
                <button className="list-row row-button" onClick={() => setQuery({ event: event.id })}>
                  <span className="list-icon" style={{ color: color(event) }}>
                    <Clock3 size={17} />
                  </span>
                  <span>
                    <strong>{event.data.title}</strong>
                    <small>
                      {dayLabel(event.data.day)} ·{' '}
                      {clockLabel(event.data.starts_at, profile.settings.timezone)}
                    </small>
                  </span>
                  <Pill>{event.data.kind}</Pill>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No events in this period.</Empty>
        )}
      </Section>
    </div>
  )
}
