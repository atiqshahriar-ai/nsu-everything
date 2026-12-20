import { useState, type CSSProperties, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowDownRight,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  CalendarDays,
  Check,
  ClipboardList,
  Clock3,
  FileText,
  ListTodo,
  Mail,
  Plus,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { useWorkspace } from '../app/context'
import {
  ActionLink,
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
import { api, explain, take, type Schema } from '../lib/api'
import { useCourses, useSave, useTerms } from '../lib/data'
import { courseColor, dayKey, dayLabel, displayMark, nameKey } from '../lib/display'

export function TermPicker({
  terms,
  selected,
  onChange,
}: {
  terms: Schema['Term'][]
  selected: string
  onChange: (value: string) => void
}) {
  return (
    <label className="term-picker">
      <CalendarDays size={17} />
      <span className="sr-only">Academic term</span>
      <select value={selected} onChange={(e) => onChange(e.target.value)}>
        <option value="">Current term</option>
        {terms.map((term) => (
          <option key={term.id} value={term.id}>
            {term.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function CourseCard({
  course,
  summary,
}: {
  course: Schema['Course']
  summary?: Schema['DashboardCourse']
}) {
  return (
    <Link
      to={'/courses/' + course.id}
      className="course-card"
      style={{ '--course': courseColor(course.code) } as CSSProperties}
    >
      <div className="course-card-top">
        <span className="course-icon">
          <BookOpen size={19} />
        </span>
        <ArrowUpRight size={17} />
      </div>
      <span className="course-code">
        {course.code}
        {course.section ? ' · Section ' + course.section : ''}
      </span>
      <h3>{course.title}</h3>
      {summary ? (
        <dl className="course-stats">
          <div>
            <dt>Attendance</dt>
            <dd>
              {summary.attendance_percent == null ? '—' : displayMark(summary.attendance_percent) + '%'}
            </dd>
          </div>
          <div>
            <dt>Earned</dt>
            <dd>
              {displayMark(summary.grades.earned)}
              {summary.grades.earned != null ? ' / 100' : ''}
            </dd>
          </div>
        </dl>
      ) : (
        <div className="course-stats">
          <span>
            {course.topics?.length ? course.topics.slice(0, 2).join(' · ') : 'Course workspace'}
          </span>
        </div>
      )}
    </Link>
  )
}

export function Dashboard() {
  const { profile, termId, setTermId } = useWorkspace()
  const dashboard = useQuery({
    queryKey: ['dashboard', termId],
    queryFn: () =>
      take(
        api.GET('/api/v1/dashboard', {
          params: { query: { term_id: termId || undefined, item_limit: 20 } },
        }),
      ),
  })
  if (dashboard.isPending) return <Loading />
  if (dashboard.error || !dashboard.data)
    return <ErrorNote error={dashboard.error} retry={() => void dashboard.refetch()} />
  const data = dashboard.data
  const today = dayKey()
  const todayTasks = data.tasks.filter((task) => task.data.due_date === today)
  const stale = data.connections.filter((link) => link.stale)
  const first = profile.display_name.split(/[\s·]/)[0]
  return (
    <div className="page dashboard">
      <div className="dashboard-utility">
        <div className="eyebrow">
          <span className="dot" /> Academic overview
        </div>
        <TermPicker terms={data.available_terms} selected={termId} onChange={setTermId} />
      </div>
      <section className="hero">
        <div className="hero-grid" aria-hidden="true">
          <i />
          <i />
          <i />
          <i />
        </div>
        <div className="hero-content">
          <span className="hero-date">
            <CalendarDays size={15} />
            {dayLabel(today, 'long')}
          </span>
          <h1>
            Welcome back, <em>{first}.</em>
          </h1>
          <p>{data.term?.label || 'Choose an academic term to bring your courses into view.'}</p>
          <div className="actions">
            <ActionLink to="/calendar" primary>
              View calendar <ArrowRight size={16} />
            </ActionLink>
            <ActionLink to="/planner">
              Study planner <ArrowUpRight size={15} />
            </ActionLink>
          </div>
        </div>
      </section>
      {!!stale.length && (
        <div className="notice">
          <Clock3 size={17} />
          <span>{stale.map((c) => c.provider).join(', ')} data may be stale.</span>
          <Link to="/connections">View connections</Link>
        </div>
      )}
      <Section
        title="My courses"
        action={
          <Link className="text-link" to="/courses">
            View all <ArrowRight size={15} />
          </Link>
        }
      >
        {data.courses.length ? (
          <div className="course-grid">
            {data.courses.map((summary) => (
              <CourseCard key={summary.course.id} course={summary.course} summary={summary} />
            ))}
          </div>
        ) : (
          <Empty>
            {data.term ? 'No courses in this term.' : 'Select a term above or add one in Courses.'}{' '}
            <Link to="/courses">Manage courses</Link>
          </Empty>
        )}
      </Section>
      <div className="dashboard-grid">
        <Section
          title="Upcoming"
          className="panel"
          action={
            <Link className="quiet-link" to="/calendar">
              <ArrowUpRight size={17} />
              <span className="sr-only">View calendar</span>
            </Link>
          }
        >
          {data.deadlines.length ? (
            <ul className="clean-list">
              {data.deadlines.slice(0, 5).map((event) => (
                <li key={event.id}>
                  <Link className="list-row" to={'/calendar?event=' + event.id}>
                    <span className="list-icon">
                      <CalendarDays size={17} />
                    </span>
                    <span>
                      <strong>{event.data.title}</strong>
                      <small>{dayLabel(event.data.day)}</small>
                    </span>
                    <Pill tone={event.data.kind === 'exam' ? 'warn' : ''}>{event.data.kind}</Pill>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No upcoming deadlines or exams.</Empty>
          )}
        </Section>
        <Section
          title="Recent notices"
          className="panel"
          action={
            <Link className="quiet-link" to="/inbox">
              <ArrowUpRight size={17} />
              <span className="sr-only">View inbox</span>
            </Link>
          }
        >
          {data.recent_notices.length ? (
            <ul className="clean-list">
              {data.recent_notices.slice(0, 5).map((message) => (
                <li key={message.id}>
                  <Link className="list-row" to={'/inbox/' + message.id}>
                    <span className="list-icon sage">
                      <Mail size={17} />
                    </span>
                    <span>
                      <strong>{message.data.title}</strong>
                      <small>{dayLabel(message.date)}</small>
                    </span>
                    <ArrowDownRight size={14} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No notices for this term.</Empty>
          )}
        </Section>
        <Section
          title="Today’s tasks"
          className="panel"
          action={
            <Link className="quiet-link" to="/planner">
              <ArrowUpRight size={17} />
              <span className="sr-only">View tasks</span>
            </Link>
          }
        >
          {todayTasks.length ? (
            <ul className="clean-list">
              {todayTasks.slice(0, 4).map((task) => (
                <li key={task.id}>
                  <Link className="list-row" to={'/planner?task=' + task.id}>
                    <span className="list-icon gold">
                      <ListTodo size={17} />
                    </span>
                    <span>
                      <strong>{task.data.title}</strong>
                      <small>{task.data.duration_minutes} min</small>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No tasks scheduled for today.</Empty>
          )}
        </Section>
      </div>
    </div>
  )
}

function TermForm({ term }: { term?: Schema['Term'] }) {
  const save = useSave()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const form = event.currentTarget
    const body = {
      label: String(values.get('label')),
      starts_on: String(values.get('start')) || null,
      ends_on: String(values.get('end')) || null,
    }
    void save.run(
      () =>
        term
          ? take(api.PUT('/api/v1/terms/{term_id}', { params: { path: { term_id: term.id } }, body }))
          : take(api.POST('/api/v1/terms', { body })),
      term ? 'Term updated' : 'Term added',
      () => {
        if (!term) form.reset()
      },
    )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <Field label="Term name">
          <input name="label" defaultValue={term?.label} maxLength={240} required />
        </Field>
        <Field label="Starts">
          <input name="start" type="date" defaultValue={term?.starts_on || ''} />
        </Field>
        <Field label="Ends">
          <input name="end" type="date" defaultValue={term?.ends_on || ''} />
        </Field>
      </div>
      <ErrorNote error={save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      <Button className="primary" type="submit" disabled={save.busy}>
        {term ? 'Update term' : 'Add term'}
      </Button>
    </form>
  )
}

function CourseForm({
  terms,
  course,
  selected,
}: {
  terms: Schema['Term'][]
  course?: Schema['Course']
  selected?: string
}) {
  const save = useSave()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const form = event.currentTarget
    const body = {
      title: String(values.get('title')),
      code: String(values.get('code')),
      section: String(values.get('section')) || null,
      term_id: String(values.get('term')),
      topics: String(values.get('topics'))
        .split('\n')
        .map((x) => x.trim())
        .filter(Boolean),
    }
    void save.run(
      () =>
        course
          ? take(
              api.PUT('/api/v1/courses/{course_id}', {
                params: { path: { course_id: course.id } },
                body,
              }),
            )
          : take(api.POST('/api/v1/courses', { body })),
      course ? 'Course updated' : 'Course added',
      () => {
        if (!course) form.reset()
      },
    )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <Field label="Course title">
          <input name="title" defaultValue={course?.title} required maxLength={240} />
        </Field>
        <Field label="Course code">
          <input name="code" defaultValue={course?.code} required maxLength={240} />
        </Field>
        <Field label="Section">
          <input name="section" defaultValue={course?.section || ''} />
        </Field>
        <Field label="Semester">
          <select name="term" required defaultValue={course?.term_id || selected || ''}>
            <option value="">Select a term</option>
            {terms.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label="Verified topics (one per line)">
        <textarea name="topics" defaultValue={course?.topics?.join('\n')} rows={3} />
      </Field>
      <ErrorNote error={save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      <Button type="submit" className="primary" disabled={save.busy}>
        {course ? 'Save course' : 'Add course'}
      </Button>
    </form>
  )
}

export function Courses() {
  const { termId, setTermId } = useWorkspace()
  const courses = useCourses(termId)
  const terms = useTerms()
  const [add, setAdd] = useState<'term' | 'course' | null>(null)
  return (
    <div className="page">
      <Heading
        title="Courses"
        detail="Your term-by-term academic workspace."
        actions={
          <>
            <Button onClick={() => setAdd(add === 'term' ? null : 'term')}>
              <Plus size={16} /> New term
            </Button>
            <Button className="primary" onClick={() => setAdd(add === 'course' ? null : 'course')}>
              <Plus size={16} /> New course
            </Button>
          </>
        }
      />
      {add && (
        <div className="panel">
          {add === 'term' ? (
            <>
              <h2>New academic term</h2>
              <TermForm />
            </>
          ) : (
            <>
              <h2>New course</h2>
              <CourseForm terms={terms.data?.items || []} selected={termId} />
            </>
          )}
        </div>
      )}
      <ErrorNote
        error={terms.error || courses.error}
        retry={() => {
          void courses.refetch()
          void terms.refetch()
        }}
      />
      <div className="section-heading">
        <h2>Academic workspace</h2>
        <TermPicker terms={terms.data?.items || []} selected={termId} onChange={setTermId} />
      </div>
      {courses.isPending ? (
        <Loading />
      ) : courses.data?.items.length ? (
        <div className="course-grid">
          {courses.data.items.map((course) => (
            <CourseCard key={course.id} course={course} />
          ))}
        </div>
      ) : (
        <Empty>No courses here yet. Add a term and course to get started.</Empty>
      )}
      {!!terms.data?.items.length && (
        <details className="panel">
          <summary>Manage academic terms</summary>
          <div className="stack">
            {terms.data.items.map((term) => (
              <details key={term.id} className="fold">
                <summary>{term.label}</summary>
                <TermForm term={term} />
              </details>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

const tabs = ['Overview', 'Materials', 'Assessments', 'Notices', 'Sources'] as const
export function CourseWorkspace() {
  const { id = '' } = useParams()
  const [tab, setTab] = useState<(typeof tabs)[number]>('Overview')
  const [offset, setOffset] = useState(0)
  const workspace = useQuery({
    queryKey: ['course', id, offset],
    queryFn: () =>
      take(
        api.GET('/api/v1/courses/{course_id}/workspace', {
          params: { path: { course_id: id }, query: { limit: 20, offset } },
        }),
      ),
  })
  const otherCourses = useCourses()
  const terms = useTerms()
  const save = useSave()
  if (workspace.isPending) return <Loading />
  if (workspace.error || !workspace.data)
    return <ErrorNote error={workspace.error} retry={() => void workspace.refetch()} />
  const data = workspace.data
  const next =
    tab === 'Materials'
      ? data.materials.next_offset
      : tab === 'Assessments'
        ? data.assessments.next_offset
        : tab === 'Notices'
          ? data.notices.next_offset
          : null
  return (
    <div className="page">
      <Link className="text-link" to="/courses">
        <ArrowLeft size={16} /> Courses
      </Link>
      <header
        className="course-banner"
        style={{ '--course': courseColor(data.course.code) } as CSSProperties}
      >
        <span className="course-icon">
          <BookOpen size={24} />
        </span>
        <div>
          <span className="eyebrow">
            {data.course.code}
            {data.course.section && ' · Section ' + data.course.section}
          </span>
          <h1>{data.course.title}</h1>
        </div>
      </header>
      <div className="tabs" aria-label="Course sections">
        {tabs.map((value) => (
          <Button
            key={value}
            className={tab === value ? 'selected' : ''}
            aria-pressed={tab === value}
            onClick={() => {
              setTab(value)
              setOffset(0)
            }}
          >
            {value}
          </Button>
        ))}
      </div>
      {tab === 'Overview' && (
        <>
          <div className="two-col">
            <Section title="Academic progress" className="panel">
              <p className="muted">Review attendance, recorded scores and policy-based estimates.</p>
              <ActionLink to={'/progress?course=' + id}>
                Open grades & attendance <ArrowRight size={15} />
              </ActionLink>
            </Section>
            <Section title="Course policy" className="panel">
              <p className="muted">Analyze an outline or confirm assessment weights.</p>
              <ActionLink to={'/courses/' + id + '/policy'}>
                Open policy analyzer <ArrowRight size={15} />
              </ActionLink>
            </Section>
          </div>
          <Section title="Verified topics" className="panel">
            {data.course.topics?.length ? (
              <div className="actions">
                {data.course.topics?.map((topic) => (
                  <Pill key={topic}>{topic}</Pill>
                ))}
              </div>
            ) : (
              <Empty>No verified topics recorded.</Empty>
            )}
            <details className="fold">
              <summary>Edit course details</summary>
              <CourseForm course={data.course} terms={terms.data?.items || []} />
            </details>
          </Section>
        </>
      )}
      {tab === 'Materials' && (
        <Section title="Materials and modules" className="panel">
          {data.materials.items.length ? (
            <ul className="clean-list">
              {data.materials.items.map((item) => (
                <li key={item.id} className="list-row">
                  <span className="list-icon">
                    <FileText size={17} />
                  </span>
                  <span>
                    <strong>{item.data.title}</strong>
                    <small>
                      {item.data.kind} · {item.data.access}
                    </small>
                  </span>
                  <Source
                    value={
                      item.data.access === 'restricted'
                        ? { ...item.provenance, source_url: null }
                        : item.provenance
                    }
                  />
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No materials are available from the connected sources.</Empty>
          )}
        </Section>
      )}
      {tab === 'Assessments' && (
        <Section title="Assignments and recorded scores" className="panel">
          {data.assessments.items.length ? (
            <div className="responsive-table">
              <table>
                <thead>
                  <tr>
                    <th>Assessment</th>
                    <th>Due</th>
                    <th>Submission</th>
                    <th>Recorded score</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {data.assessments.items.map((item) => {
                    const result = data.results.items.find((result) => result.assessment_id === item.id)
                    return (
                      <tr key={item.id}>
                        <td data-label="Assessment">{item.data.title}</td>
                        <td data-label="Due">{dayLabel(item.data.due_date)}</td>
                        <td data-label="Submission">{nameKey(item.data.submission)}</td>
                        <td data-label="Recorded">
                          {result
                            ? displayMark(result.data.score) +
                              ' / ' +
                              displayMark(item.data.maximum) +
                              ' · ' +
                              nameKey(result.data.classification)
                            : 'Unknown'}
                        </td>
                        <td data-label="Source">
                          <Source value={item.provenance} />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>No assessments in this course.</Empty>
          )}
        </Section>
      )}
      {tab === 'Notices' && (
        <Section title="Course notices" className="panel">
          {data.notices.items.length ? (
            <ul className="clean-list">
              {data.notices.items.map((item) => (
                <li key={item.id}>
                  <Link className="list-row" to={'/inbox/' + item.id}>
                    <span className="list-icon">
                      <Mail size={17} />
                    </span>
                    <span>
                      <strong>{item.data.title}</strong>
                      <small>{dayLabel(item.date)}</small>
                    </span>
                    <ArrowUpRight size={17} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No course notices yet.</Empty>
          )}
        </Section>
      )}
      {tab === 'Sources' && (
        <Section title="Course identity and mappings" className="panel">
          <ErrorNote error={save.error} />
          {save.notice && (
            <span className="success" role="status">
              <Check size={15} /> {save.notice}
            </span>
          )}
          {!data.mappings.length && <Empty>This course has no external mappings.</Empty>}
          {data.mappings.map((mapping) => (
            <form
              key={mapping.id}
              className="fold stack"
              onSubmit={(event) => {
                event.preventDefault()
                const choice = String(new FormData(event.currentTarget).get('course'))
                void save.run(
                  () =>
                    take(
                      api.PUT('/api/v1/courses/mappings/{mapping_id}/confirm', {
                        params: { path: { mapping_id: mapping.id } },
                        body: { course_id: choice, confirmed: true },
                      }),
                    ),
                  'Mapping confirmed',
                )
              }}
            >
              <div className="list-row">
                <ClipboardList size={18} />
                <span>
                  <strong>{mapping.source_id}</strong>
                  <small>
                    {mapping.source_term || 'Term unavailable'} ·{' '}
                    {mapping.source_section || 'Section unavailable'}
                  </small>
                </span>
                <Pill tone={mapping.mapping_confirmed ? 'good' : 'warn'}>
                  {mapping.mapping_confirmed ? 'Confirmed' : 'Review required'}
                </Pill>
              </div>
              <Field label="Canonical course">
                <select name="course" defaultValue={id} required>
                  {otherCourses.data?.items.map((course) => (
                    <option key={course.id} value={course.id}>
                      {course.code} · {course.title} ·{' '}
                      {terms.data?.items.find((term) => term.id === course.term_id)?.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Button type="submit" disabled={save.busy}>
                Confirm mapping
              </Button>
            </form>
          ))}
        </Section>
      )}
      {(offset > 0 || next != null) && (
        <div className="actions">
          <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 20))}>
            Previous
          </Button>
          <Button
            disabled={next == null}
            onClick={() => {
              if (next != null) setOffset(next)
            }}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  )
}

export function gradeNotice(grades: Schema['GradeMetrics']) {
  return grades.reason
    ? explain(grades.reason)
    : grades.status === 'incomplete'
      ? 'Some assessment or attendance data is unknown.'
      : ''
}
