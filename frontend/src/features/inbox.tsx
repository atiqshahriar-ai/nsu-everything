import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ArrowUpRight, CircleAlert, Mail, Search, Sparkles } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useWorkspace } from '../app/context'
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Heading,
  JobStatus,
  Loading,
  Pill,
  Source,
} from '../components/ui'
import { api, explain, take, type Schema } from '../lib/api'
import { useCourses, useSave } from '../lib/data'
import { clockLabel, dayLabel } from '../lib/display'
import { useJob } from '../lib/jobs'

type Suggestion = Schema['InboxSuggestion']
const categories = ['general', 'deadline', 'exam', 'schedule', 'material'] as const
const priority = ['low', 'normal', 'high'] as const

function Review({ candidate }: { candidate: Schema['Record_CandidateData_'] }) {
  const data = candidate.data,
    current = data.suggestion
  const [edit, setEdit] = useState(false)
  const [event, setEvent] = useState(false)
  const [duplicate, setDuplicate] = useState(false)
  const courses = useCourses()
  const save = useSave()
  function change(action: Schema['CandidateReview']['action'], suggestion?: Suggestion) {
    void save.run(
      () =>
        take(
          api.POST('/api/v1/inbox/candidates/{candidate_id}/review', {
            params: { path: { candidate_id: candidate.id } },
            body: {
              action,
              suggestion,
              create_event: action === 'confirm' && event,
              allow_distinct_duplicate: duplicate,
            },
          }),
        ),
      action === 'edit'
        ? 'Suggestion updated'
        : action === 'confirm'
          ? 'Suggestion confirmed'
          : 'Suggestion rejected',
      () => setEdit(false),
    )
  }
  function update(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const v = new FormData(e.currentTarget)
    const day = String(v.get('day') || '')
    const dateChanged = day !== current.event?.day
    const revised: Suggestion = {
      ...current,
      summary: String(v.get('summary')),
      category: v.get('category') as Suggestion['category'],
      priority: v.get('priority') as Suggestion['priority'],
      course_id: String(v.get('course')) || null,
      uncertainty: v.get('resolved') ? [] : current.uncertainty,
      event: day
        ? {
            title: String(v.get('title') || current.event?.title || current.summary),
            kind: v.get('kind') as Schema['Event']['kind'],
            day,
            starts_at: dateChanged ? null : current.event?.starts_at,
            ends_at: dateChanged ? null : current.event?.ends_at,
            classification: 'confirmed',
            timezone: 'Asia/Dhaka',
          }
        : null,
    }
    change('edit', revised)
  }
  return (
    <section className="analysis-box">
      <div className="section-heading">
        <h2>
          <Sparkles size={18} /> AI analysis
        </h2>
        <Pill tone={data.state === 'pending' ? 'warn' : data.state === 'confirmed' ? 'good' : ''}>
          {data.state}
        </Pill>
      </div>
      <p className="analysis-summary">{current.summary}</p>
      <div className="actions">
        <Pill>{current.category}</Pill>
        <Pill>{current.priority} priority</Pill>
        <Pill>{data.engine}</Pill>
      </div>
      {!!current.exam_topics?.length && (
        <p>
          <strong>Exam topics</strong> {current.exam_topics.join(', ')}
        </p>
      )}
      {current.schedule_change && (
        <p>
          <strong>Schedule change</strong> {current.schedule_change}
        </p>
      )}
      <div className="metadata">Source evidence</div>
      {current.evidence.map((e, i) => (
        <blockquote key={i}>{e.quote}</blockquote>
      ))}
      {current.uncertainty?.map((message) => (
        <p className="warn-text" key={message}>
          <CircleAlert size={15} /> {message}
        </p>
      ))}
      {current.event && (
        <div className="notice">
          <span>
            {current.event.title}
            <br />
            {dayLabel(current.event.day)} · {clockLabel(current.event.starts_at)}
          </span>
        </div>
      )}
      {[...new Set([...(data.conflicts || []), ...(data.potential_duplicates || [])])].map((id) => (
        <Link key={id} className="text-link" to={'/calendar?event=' + id}>
          Review related calendar event <ArrowUpRight size={14} />
        </Link>
      ))}
      <ErrorNote error={save.error} />
      {save.notice && (
        <p className="success" role="status">
          {save.notice}
        </p>
      )}
      {data.event_id && (
        <Link className="text-link" to={'/calendar?event=' + data.event_id}>
          Open confirmed calendar event <ArrowUpRight size={14} />
        </Link>
      )}
      {data.state === 'pending' &&
        (edit ? (
          <form className="stack" onSubmit={update}>
            <Field label="Summary">
              <textarea name="summary" defaultValue={current.summary} required maxLength={240} />
            </Field>
            <div className="form-grid">
              <Field label="Category">
                <select name="category" defaultValue={current.category}>
                  {categories.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </Field>
              <Field label="Priority">
                <select name="priority" defaultValue={current.priority}>
                  {priority.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </Field>
              <Field label="Associated course">
                <select name="course" defaultValue={current.course_id || ''}>
                  <option value="">Unassigned</option>
                  {courses.data?.items.map((course) => (
                    <option key={course.id} value={course.id}>
                      {course.code} · {course.title}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="form-grid">
              <Field label="Calendar title">
                <input name="title" defaultValue={current.event?.title} />
              </Field>
              <Field label="Calendar date">
                <input name="day" type="date" defaultValue={current.event?.day} />
              </Field>
              <Field label="Event kind">
                <select name="kind" defaultValue={current.event?.kind || 'deadline'}>
                  {['deadline', 'exam', 'class', 'university', 'personal'].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </Field>
            </div>
            <label className="check">
              <input type="checkbox" name="resolved" /> I resolved the uncertainty using the original
              source
            </label>
            <div className="actions">
              <Button type="submit" className="primary" disabled={save.busy}>
                Save correction
              </Button>
              <Button onClick={() => setEdit(false)}>Cancel</Button>
            </div>
          </form>
        ) : (
          <div className="stack">
            {current.event && (
              <label className="check">
                <input type="checkbox" checked={event} onChange={(e) => setEvent(e.target.checked)} />{' '}
                Add confirmed event to calendar
              </label>
            )}
            {!!data.potential_duplicates?.length && event && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={duplicate}
                  onChange={(e) => setDuplicate(e.target.checked)}
                />{' '}
                Keep matching events as distinct entries
              </label>
            )}
            <div className="actions">
              <Button className="primary" disabled={save.busy} onClick={() => change('confirm')}>
                Confirm suggestion
              </Button>
              <Button onClick={() => setEdit(true)}>Correct</Button>
              <Button className="danger" disabled={save.busy} onClick={() => change('reject')}>
                Reject
              </Button>
            </div>
          </div>
        ))}
    </section>
  )
}

function Details({ id }: { id: string }) {
  const { profile } = useWorkspace()
  const tracker = useJob()
  const detail = useQuery({
    queryKey: ['inbox-item', id],
    queryFn: () => take(api.GET('/api/v1/inbox/{message_id}', { params: { path: { message_id: id } } })),
  })
  if (detail.isPending) return <Loading />
  if (detail.error || !detail.data)
    return <ErrorNote error={detail.error} retry={() => void detail.refetch()} />
  const { message, current_candidate: candidate, analysis_error: warning } = detail.data
  return (
    <article className="inbox-detail">
      <Link className="text-link inbox-back" to="/inbox">
        <ArrowLeft size={16} /> Back to messages
      </Link>
      <div className="section-heading">
        <span className="eyebrow">{message.data.kind}</span>
        <Source value={message.provenance} />
      </div>
      <h2>{message.data.title}</h2>
      <div className="metadata">
        {dayLabel(message.date, 'long')}
        {message.data.received_at &&
          ' · ' + clockLabel(message.data.received_at, profile.settings.timezone)}
      </div>
      <div className="message-body">
        {message.data.body || 'No message body was supplied by this source.'}
      </div>
      {warning && <ErrorNote error={explain(warning)} />}
      <JobStatus tracker={tracker} />
      {candidate ? (
        <Review key={candidate.id + candidate.updated_at} candidate={candidate} />
      ) : (
        <Button
          className="primary"
          disabled={tracker.busy}
          onClick={() =>
            void tracker.run(
              () =>
                take(
                  api.POST('/api/v1/inbox/{message_id}/analysis', {
                    params: { path: { message_id: id } },
                  }),
                ),
              () => void detail.refetch(),
            )
          }
        >
          <Sparkles size={17} /> Analyze with AI
        </Button>
      )}
    </article>
  )
}

export function Inbox() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const courses = useCourses()
  const [filter, setFilter] = useState({
    q: '',
    provider: '',
    course_id: '',
    category: '',
    priority: '',
    start: '',
    end: '',
  })
  const [draft, setDraft] = useState(filter)
  const [offset, setOffset] = useState(0)
  const results = useQuery({
    queryKey: ['inbox', filter, offset],
    queryFn: () =>
      take(
        api.GET('/api/v1/inbox', {
          params: {
            query: {
              q: filter.q || undefined,
              course_id: filter.course_id || undefined,
              provider: (filter.provider || undefined) as 'gmail' | 'canvas' | 'classroom' | undefined,
              category: (filter.category || undefined) as (typeof categories)[number] | undefined,
              priority: (filter.priority || undefined) as (typeof priority)[number] | undefined,
              start: filter.start || undefined,
              end: filter.end || undefined,
              limit: 25,
              offset,
            },
          },
        }),
      ),
  })
  const selected = id || results.data?.items[0]?.id
  return (
    <div className={'page inbox-page ' + (id ? 'has-detail' : '')}>
      <Heading
        title="Smart Inbox"
        detail="Review source messages and turn confirmed dates into calendar events."
      />
      <div className="inbox-workspace">
        <aside className="inbox-list">
          <form
            className="inbox-search"
            onSubmit={(event) => {
              event.preventDefault()
              setFilter(draft)
              setOffset(0)
            }}
          >
            <label className="search-field">
              <Search size={17} />
              <input
                aria-label="Search messages"
                placeholder="Search messages"
                value={draft.q}
                autoFocus={params.has('search')}
                maxLength={150}
                onChange={(e) => setDraft({ ...draft, q: e.target.value })}
              />
            </label>
            <Button type="submit" aria-label="Apply inbox filters">
              Search
            </Button>
            <details className="inbox-filters">
              <summary>Filters</summary>
              <div className="stack">
                <Field label="Provider">
                  <select
                    value={draft.provider}
                    onChange={(e) => setDraft({ ...draft, provider: e.target.value })}
                  >
                    <option value="">All sources</option>
                    {['gmail', 'canvas', 'classroom'].map((value) => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Course">
                  <select
                    value={draft.course_id}
                    onChange={(e) => setDraft({ ...draft, course_id: e.target.value })}
                  >
                    <option value="">All courses</option>
                    {courses.data?.items.map((course) => (
                      <option key={course.id} value={course.id}>
                        {course.code} · {course.title}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Confirmed category">
                  <select
                    value={draft.category}
                    onChange={(e) => setDraft({ ...draft, category: e.target.value })}
                  >
                    <option value="">Any</option>
                    {categories.map((value) => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Confirmed priority">
                  <select
                    value={draft.priority}
                    onChange={(e) => setDraft({ ...draft, priority: e.target.value })}
                  >
                    <option value="">Any</option>
                    {priority.map((value) => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                </Field>
                <div className="form-grid">
                  <Field label="From">
                    <input
                      type="date"
                      value={draft.start}
                      onChange={(e) => setDraft({ ...draft, start: e.target.value })}
                    />
                  </Field>
                  <Field label="Through">
                    <input
                      type="date"
                      value={draft.end}
                      onChange={(e) => setDraft({ ...draft, end: e.target.value })}
                    />
                  </Field>
                </div>
                <Button type="submit">Apply filters</Button>
              </div>
            </details>
          </form>
          <ErrorNote error={results.error} retry={() => void results.refetch()} />
          {results.isPending ? (
            <Loading />
          ) : results.data?.items.length ? (
            <ul className="clean-list">
              {results.data.items.map((message) => (
                <li key={message.id}>
                  <Link
                    className={'inbox-message ' + (selected === message.id ? 'selected' : '')}
                    to={'/inbox/' + message.id}
                  >
                    <span className="list-icon">
                      <Mail size={16} />
                    </span>
                    <span>
                      <strong>{message.data.title}</strong>
                      <small>
                        {dayLabel(message.date)} · {message.provenance.provider || message.data.kind}
                      </small>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No messages match.</Empty>
          )}
          {(offset > 0 || results.data?.next_offset != null) && (
            <div className="actions">
              <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>
                Previous
              </Button>
              <Button
                disabled={results.data?.next_offset == null}
                onClick={() => setOffset(results.data?.next_offset ?? 0)}
              >
                Next
              </Button>
            </div>
          )}
        </aside>
        <div className="inbox-content">
          {selected ? (
            <Details key={selected} id={selected} />
          ) : (
            <Empty>Select a message to read it.</Empty>
          )}
        </div>
      </div>
    </div>
  )
}
