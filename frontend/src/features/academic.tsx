import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  Calculator,
  ClipboardCheck,
  FileUp,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  ActionLink,
  Button,
  Empty,
  ErrorNote,
  Field,
  Heading,
  JobStatus,
  Loading,
  Pill,
  Section,
  Source,
} from '../components/ui'
import { api, explain, take, type Schema } from '../lib/api'
import { useCourses, useSave } from '../lib/data'
import { dayKey, dayLabel, displayMark, nameKey } from '../lib/display'
import { useJob } from '../lib/jobs'
import { gradeNotice } from './courses'
import { AssistedImport } from './imports'

function CourseSelect({ value, change }: { value: string; change: (id: string) => void }) {
  const courses = useCourses()
  return (
    <Field label="Course">
      <select value={value} onChange={(e) => change(e.target.value)}>
        <option value="">Select a course</option>
        {courses.data?.items.map((course) => (
          <option value={course.id} key={course.id}>
            {course.code} · {course.title}
          </option>
        ))}
      </select>
    </Field>
  )
}
type Policy = NonNullable<Schema['PolicyDraft']['policy']>
type Rule = NonNullable<Policy['categories']>[number]
type PolicyState = Schema['PolicyView']

function PolicyEditor({
  id,
  selection,
  done,
}: {
  id: string
  selection?: PolicyState
  done: () => void
}) {
  const save = useSave()
  const existing = selection?.policy
  const [rules, setRules] = useState<Rule[]>(existing?.categories || [])
  const [thresholds, setThresholds] = useState(
    Object.entries(existing?.thresholds || {})
      .map(([grade, points]) => grade + '=' + points)
      .join('\n'),
  )
  const [attendance, setAttendance] = useState(!!existing?.attendance)
  const [local, setLocal] = useState('')
  const [savedState, setSavedState] = useState<PolicyState>()
  const [issuesResolved, setIssuesResolved] = useState(false)
  const active = selection || savedState
  function updateRule(index: number, patch: Partial<Rule>) {
    setRules(rules.map((rule, i) => (i === index ? { ...rule, ...patch } : rule)))
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setLocal('')
    const action =
      (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'confirm'
        ? 'confirm'
        : 'edit'
    const fields = new FormData(event.currentTarget)
    const newThresholds: Record<string, string> = {}
    for (const line of thresholds
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean)) {
      const [grade, value, ...rest] = line.split('=').map((s) => s.trim())
      if (!grade || !value || rest.length || grade in newThresholds) {
        setLocal('Enter unique grade thresholds as Grade=percentage.')
        return
      }
      newThresholds[grade] = value
    }
    const policy: Policy = {
      categories: rules,
      thresholds: newThresholds,
      attendance: attendance
        ? {
            method: fields.get('method') as 'equal_weight' | 'unsupported',
            marks: String(fields.get('marks')),
            planned_sessions: Number(fields.get('sessions')) || null,
          }
        : null,
      uncertainty: issuesResolved ? [] : existing?.uncertainty,
      unsupported_rules: issuesResolved ? [] : existing?.unsupported_rules,
      evidence: existing?.evidence,
    }
    if (active)
      void save.run(
        () =>
          take(
            api.POST('/api/v1/policies/{policy_id}/review', {
              params: { path: { policy_id: active.id } },
              body: { action, policy },
            }),
          ),
        action === 'confirm' ? 'Policy confirmed' : 'Draft saved',
        done,
      )
    else
      void save.run(
        () => take(api.POST('/api/v1/policies', { body: { course_id: id, policy } })),
        'Draft saved',
        (value) => {
          setSavedState(value)
          done()
        },
      )
  }
  return (
    <form className="stack policy-editor" onSubmit={submit}>
      <div className="section-heading">
        <h3>Assessment weights</h3>
        <Button onClick={() => setRules([...rules, { name: '', weight: '0', slots: 1 }])}>
          <Plus size={15} /> Add category
        </Button>
      </div>
      {!rules.length && <Empty>Add the assessment categories stated in the verified policy.</Empty>}
      {rules.map((rule, index) => (
        <div className="form-grid rule-row" key={index}>
          <Field label="Category">
            <input
              required
              value={rule.name}
              onChange={(e) => updateRule(index, { name: e.target.value })}
            />
          </Field>
          <Field label="Weight (%)">
            <input
              type="number"
              min="0"
              max="100"
              step="any"
              required
              value={rule.weight}
              onChange={(e) => updateRule(index, { weight: e.target.value })}
            />
          </Field>
          <Field label="Scheduled components">
            <input
              type="number"
              min="1"
              max="100"
              required
              value={rule.slots}
              onChange={(e) => updateRule(index, { slots: Number(e.target.value) })}
            />
          </Field>
          <Field label="Best N (optional)">
            <input
              type="number"
              min="1"
              max="100"
              value={rule.best_n ?? ''}
              onChange={(e) =>
                updateRule(index, { best_n: e.target.value ? Number(e.target.value) : null })
              }
            />
          </Field>
          <Button
            aria-label={'Remove category ' + (index + 1)}
            onClick={() => setRules(rules.filter((_, i) => index !== i))}
          >
            <Trash2 size={16} />
          </Button>
        </div>
      ))}
      <Field label="Grading thresholds (Grade=percentage, one per line)">
        <textarea
          value={thresholds}
          rows={4}
          placeholder={'A=90\nF=0'}
          onChange={(e) => setThresholds(e.target.value)}
        />
      </Field>
      <label className="check">
        <input type="checkbox" checked={attendance} onChange={(e) => setAttendance(e.target.checked)} />{' '}
        Attendance contributes to the grade
      </label>
      {attendance && (
        <div className="form-grid">
          <Field label="Attendance rule">
            <select name="method" defaultValue={existing?.attendance?.method || 'equal_weight'}>
              <option value="equal_weight">Equal weight</option>
              <option value="unsupported">Unsupported</option>
            </select>
          </Field>
          <Field label="Attendance marks">
            <input
              type="number"
              name="marks"
              required
              min="0"
              max="100"
              step="any"
              defaultValue={existing?.attendance?.marks}
            />
          </Field>
          <Field label="Planned sessions">
            <input
              type="number"
              name="sessions"
              required
              min="1"
              max="500"
              defaultValue={existing?.attendance?.planned_sessions ?? ''}
            />
          </Field>
        </div>
      )}
      {((existing?.uncertainty?.length || 0) > 0 || (existing?.unsupported_rules?.length || 0) > 0) && (
        <label className="check">
          <input
            type="checkbox"
            checked={issuesResolved}
            onChange={(e) => setIssuesResolved(e.target.checked)}
          />{' '}
          I verified and corrected the unresolved or unsupported rules against the outline
        </label>
      )}
      <ErrorNote error={local || save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      <div className="actions">
        <Button type="submit" value="edit" disabled={save.busy}>
          {active ? 'Save draft changes' : 'Create policy draft'}
        </Button>
        {active && (
          <Button type="submit" value="confirm" className="primary" disabled={save.busy}>
            <ClipboardCheck size={17} /> Confirm verified policy
          </Button>
        )}
        {active && (
          <Button
            className="danger"
            disabled={save.busy}
            onClick={() =>
              void save.run(
                () =>
                  take(
                    api.POST('/api/v1/policies/{policy_id}/review', {
                      params: { path: { policy_id: active.id } },
                      body: { action: 'reject' },
                    }),
                  ),
                'Draft rejected',
                done,
              )
            }
          >
            Reject draft
          </Button>
        )}
      </div>
    </form>
  )
}

export function Policies() {
  const { id = '' } = useParams()
  const [choice, setChoice] = useState('')
  const [text, setText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [manual, setManual] = useState(false)
  const tracker = useJob()
  const course = useQuery({
    queryKey: ['course-identity', id],
    queryFn: () => take(api.GET('/api/v1/courses/{course_id}', { params: { path: { course_id: id } } })),
  })
  const list = useQuery({
    queryKey: ['policies', id],
    queryFn: () =>
      take(api.GET('/api/v1/policies', { params: { query: { course_id: id, limit: 100 } } })),
  })
  const selected = list.data?.items.find((policy) => policy.id === choice) || list.data?.items[0]
  function analyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (file) {
      void tracker.run(
        () =>
          take(
            api.POST('/api/v1/policies/outline/upload', {
              body: { course_id: id, file: file as unknown as string },
              bodySerializer: () => {
                const form = new FormData()
                form.set('course_id', id)
                form.set('file', file)
                return form
              },
            }),
          ),
        (job) => {
          setManual(false)
          setChoice(String(job.result?.policy_id || ''))
          void list.refetch()
        },
      )
    } else
      void tracker.run(
        () => take(api.POST('/api/v1/policies/outline/text', { body: { course_id: id, text } })),
        (job) => {
          setManual(false)
          setChoice(String(job.result?.policy_id || ''))
          void list.refetch()
        },
      )
  }
  return (
    <div className="page">
      <Link to={'/courses/' + id} className="text-link">
        <ArrowLeft size={17} /> {course.data?.code || 'Course'}
      </Link>
      <Heading
        title="Course outline analyzer"
        detail={course.data?.title}
        actions={
          <Button onClick={() => setManual(!manual)}>
            {manual ? 'Show versions' : 'New manual policy'}
          </Button>
        }
      />
      <ErrorNote error={course.error || list.error} />
      <Section title="Analyze an authorized outline" className="panel" action={<FileUp size={20} />}>
        <form className="stack" onSubmit={analyze}>
          <Field label="PDF or UTF-8 text file">
            <input
              type="file"
              accept=".pdf,.txt,application/pdf,text/plain"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
          </Field>
          {!file && (
            <Field label="Or paste the outline">
              <textarea
                required
                value={text}
                rows={5}
                maxLength={12000}
                onChange={(e) => setText(e.target.value)}
                placeholder="Paste verified assessment weights and grading thresholds."
              />
            </Field>
          )}
          <Button type="submit" className="primary" disabled={tracker.busy || (!file && !text.trim())}>
            <Sparkles size={17} /> Analyze outline
          </Button>
        </form>
        <JobStatus tracker={tracker} />
      </Section>
      {manual ? (
        <Section title="Manual draft" className="panel">
          <PolicyEditor id={id} done={() => void list.refetch()} />
        </Section>
      ) : (
        <Section title="Policy versions" className="panel">
          {list.isPending ? (
            <Loading />
          ) : selected ? (
            <div className="stack">
              <Field label="Review version">
                <select value={selected.id} onChange={(e) => setChoice(e.target.value)}>
                  {list.data?.items.map((policy) => (
                    <option value={policy.id} key={policy.id}>
                      v{policy.version} · {policy.state}
                      {policy.current ? ' · active' : ''}
                    </option>
                  ))}
                </select>
              </Field>
              <div className="actions">
                <Pill tone={selected.current ? 'good' : 'warn'}>
                  {selected.state}
                  {selected.current ? ' · active' : ''}
                </Pill>
              </div>
              {!!selected.issues.length && (
                <ul className="issues">
                  {selected.issues.map((issue) => (
                    <li key={issue}>{explain(issue)}</li>
                  ))}
                </ul>
              )}
              {selected.policy.unsupported_rules?.map((rule) => (
                <p className="warn-text" key={rule}>
                  Unsupported: {rule}
                </p>
              ))}
              {selected.policy.uncertainty?.map((rule) => (
                <p className="warn-text" key={rule}>
                  {rule}
                </p>
              ))}
              {selected.policy.evidence?.map((entry, i) => (
                <blockquote key={i}>
                  {entry.quote}
                  {entry.page && <small>Page {entry.page}</small>}
                </blockquote>
              ))}
              {selected.state === 'draft' ? (
                <PolicyEditor
                  key={selected.id}
                  id={id}
                  selection={selected}
                  done={() => void list.refetch()}
                />
              ) : (
                <div className="stack">
                  {selected.policy.categories?.map((rule) => (
                    <div className="list-row" key={rule.name}>
                      <strong>{rule.name}</strong>
                      <span>
                        {rule.weight}% · {rule.slots} scheduled
                        {rule.best_n ? ' · best ' + rule.best_n : ''}
                      </span>
                    </div>
                  ))}
                  {!!selected.policy.attendance && (
                    <p>
                      Attendance: {selected.policy.attendance.marks} marks across{' '}
                      {selected.policy.attendance.planned_sessions} planned sessions.
                    </p>
                  )}
                  {Object.entries(selected.policy.thresholds || {}).map(([grade, mark]) => (
                    <Pill key={grade}>
                      {grade} ≥ {mark}%
                    </Pill>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <Empty>No course policy recorded.</Empty>
          )}
        </Section>
      )}
    </div>
  )
}

function AttendanceEditor({
  id,
  entry,
  after,
}: {
  id: string
  entry?: Schema['Record_Attendance_']
  after?: () => void
}) {
  const saved = useSave()
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const v = new FormData(e.currentTarget)
    const form = e.currentTarget
    const body: Schema['Attendance'] = {
      day: String(v.get('date')),
      status: v.get('status') as Schema['Attendance']['status'],
      eligible: v.get('eligible') === 'on',
      classification: 'student_reported',
    }
    if (entry)
      void saved.run(
        () =>
          take(
            api.PUT('/api/v1/attendance/sessions/{session_id}', {
              params: { path: { session_id: entry.id } },
              body,
            }),
          ),
        'Correction saved',
        after,
      )
    else
      void saved.run(
        () =>
          take(
            api.POST('/api/v1/attendance/{course_id}/sessions', {
              params: { path: { course_id: id } },
              body,
            }),
          ),
        'Session added',
        () => {
          form.reset()
          after?.()
        },
      )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <Field label="Session date">
          <input
            type="date"
            name="date"
            required
            readOnly={entry?.provenance.source === 'import'}
            defaultValue={entry?.data.day || dayKey()}
          />
        </Field>
        <Field label="Attendance status">
          <select name="status" defaultValue={entry?.data.status || 'unknown'}>
            {['attended', 'missed', 'unknown', 'upcoming'].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </Field>
        <label className="check">
          <input type="checkbox" name="eligible" defaultChecked={entry?.data.eligible ?? true} />{' '}
          Eligible
        </label>
      </div>
      <ErrorNote error={saved.error} />
      {saved.notice && (
        <span role="status" className="success">
          {saved.notice}
        </span>
      )}
      <Button type="submit" className="primary" disabled={saved.busy}>
        {entry ? 'Save correction' : 'Add session'}
      </Button>
    </form>
  )
}

function GradesAndAttendance({ id }: { id: string }) {
  const grade = useQuery({
    queryKey: ['grades', id],
    queryFn: () => take(api.GET('/api/v1/grades/{course_id}', { params: { path: { course_id: id } } })),
  })
  const [attendanceOffset, setAttendanceOffset] = useState(0)
  const attendance = useQuery({
    queryKey: ['attendance', id, attendanceOffset],
    queryFn: () =>
      take(
        api.GET('/api/v1/attendance/{course_id}', {
          params: { path: { course_id: id }, query: { limit: 20, offset: attendanceOffset } },
        }),
      ),
  })
  const workspace = useQuery({
    queryKey: ['course-assessment-list', id],
    queryFn: () =>
      take(
        api.GET('/api/v1/courses/{course_id}/workspace', {
          params: { path: { course_id: id }, query: { limit: 100 } },
        }),
      ),
  })
  const [scenario, setScenario] = useState<Schema['GradeMetrics']>()
  const [projection, setProjection] = useState<Schema['AttendanceProjection']>()
  const [edit, setEdit] = useState<string>()
  const save = useSave()
  const a = attendance.data
  const g = grade.data
  const assessments = workspace.data?.assessments.items || []
  const results = workspace.data?.results.items || []
  const targets = g?.policy_id
  const policy = useQuery({
    queryKey: ['current-policy', targets],
    enabled: !!targets,
    queryFn: () =>
      take(api.GET('/api/v1/policies/{policy_id}', { params: { path: { policy_id: targets! } } })),
  })
  return (
    <div className="stack">
      <ErrorNote
        error={workspace.error || grade.error || attendance.error}
        retry={() => {
          void grade.refetch()
          void attendance.refetch()
          void workspace.refetch()
        }}
      />
      {g && (
        <Section
          title="Grade indicators"
          className="panel"
          action={<ActionLink to={'/courses/' + id + '/policy'}>Course policy</ActionLink>}
        >
          <div className="metrics">
            <div>
              <span>Earned marks</span>
              <strong>{displayMark(g.earned)}</strong>
            </div>
            <div>
              <span>Remaining attainable</span>
              <strong>{displayMark(g.remaining_attainable)}</strong>
            </div>
            <div>
              <span>Estimated grade</span>
              <strong>{g.estimated_grade || '—'}</strong>
            </div>
            <div>
              <span>Official grade</span>
              <strong>{g.official_grade || '—'}</strong>
            </div>
          </div>
          {gradeNotice(g) && <p className="metadata">{gradeNotice(g)}</p>}
          {g.official_provenance && <Source value={g.official_provenance} />}
          {policy.data?.policy.categories && (
            <div className="actions">
              {policy.data.policy.categories.map((rule) => (
                <Pill key={rule.name}>
                  {rule.name} {rule.weight}%
                </Pill>
              ))}
            </div>
          )}
        </Section>
      )}
      <Section title="Assessment components" className="panel">
        {workspace.isPending ? (
          <Loading />
        ) : assessments.length ? (
          <div className="responsive-table">
            <table>
              <thead>
                <tr>
                  <th>Assessment</th>
                  <th>Category</th>
                  <th>Score</th>
                  <th>Earned weight</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {assessments.map((row) => {
                  const component = g?.contributions?.find((value) => value.assessment_id === row.id),
                    result = results.find((value) => value.assessment_id === row.id)
                  return (
                    <tr key={row.id}>
                      <td data-label="Assessment">{row.data.title}</td>
                      <td data-label="Category">
                        <form
                          className="actions compact-form"
                          onSubmit={(e) => {
                            e.preventDefault()
                            const value = String(new FormData(e.currentTarget).get('category')).trim()
                            void save.run(
                              () =>
                                take(
                                  api.PUT('/api/v1/grades/assessments/{assessment_id}/category', {
                                    params: { path: { assessment_id: row.id } },
                                    body: { category: value || null },
                                  }),
                                ),
                              'Category saved',
                            )
                          }}
                        >
                          <input
                            aria-label={'Category for ' + row.data.title}
                            name="category"
                            defaultValue={row.data.category || ''}
                            placeholder="Unassigned"
                          />
                          <Button type="submit">Save</Button>
                        </form>
                      </td>
                      <td data-label="Score">
                        {displayMark(result?.data.score)} / {displayMark(row.data.maximum)}{' '}
                        <small>
                          {nameKey(result?.data.state || 'unknown')}
                          {result && ' · ' + nameKey(result.data.classification)}
                        </small>
                        {row.provenance.source === 'manual' && (
                          <details className="fold">
                            <summary>Record score</summary>
                            <form
                              className="actions compact-form"
                              onSubmit={(e) => {
                                e.preventDefault()
                                const value = String(new FormData(e.currentTarget).get('score'))
                                void save.run(
                                  () =>
                                    take(
                                      api.PUT('/api/v1/grades/assessments/{assessment_id}/result', {
                                        params: { path: { assessment_id: row.id } },
                                        body: {
                                          score: value || null,
                                          state: value ? 'actual' : 'unknown',
                                          classification: 'student_reported',
                                        },
                                      }),
                                    ),
                                  'Score saved',
                                )
                              }}
                            >
                              <input
                                name="score"
                                type="number"
                                step="any"
                                min="0"
                                max={row.data.maximum || undefined}
                                aria-label={'Score for ' + row.data.title}
                                defaultValue={result?.data.score ?? ''}
                              />
                              <Button type="submit">Record</Button>
                            </form>
                          </details>
                        )}
                      </td>
                      <td data-label="Earned weight">{displayMark(component?.weighted)}</td>
                      <td data-label="Source">
                        <Source value={row.provenance} />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No assessment components.</Empty>
        )}
        <details className="fold">
          <summary>Add manual assessment</summary>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              const v = new FormData(e.currentTarget)
              const form = e.currentTarget
              void save.run(
                () =>
                  take(
                    api.POST('/api/v1/courses/{course_id}/assessments', {
                      params: { path: { course_id: id } },
                      body: {
                        title: String(v.get('title')),
                        category: String(v.get('category')) || null,
                        maximum: String(v.get('max')),
                        due_date: String(v.get('due')) || null,
                        submission: 'unknown',
                      },
                    }),
                  ),
                'Assessment added',
                () => form.reset(),
              )
            }}
          >
            <div className="form-grid">
              <Field label="Assessment title">
                <input name="title" required />
              </Field>
              <Field label="Category">
                <input name="category" />
              </Field>
              <Field label="Maximum score">
                <input name="max" type="number" step="any" min="0.01" required />
              </Field>
              <Field label="Due date">
                <input name="due" type="date" />
              </Field>
            </div>
            <Button type="submit">Save assessment</Button>
          </form>
        </details>
        <ErrorNote error={save.error} />
      </Section>
      <Section title="Grade what-if" className="panel">
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            const fields = new FormData(e.currentTarget)
            const scores: Record<string, string> = {}
            for (const row of assessments) {
              const value = String(fields.get(row.id) || '')
              if (value) scores[row.id] = value
            }
            void save.run(
              () =>
                take(
                  api.POST('/api/v1/grades/{course_id}/simulations', {
                    params: { path: { course_id: id } },
                    body: { scores, target: String(fields.get('target') || '') || null },
                  }),
                ),
              'Scenario calculated',
              setScenario,
            )
          }}
        >
          <div className="form-grid">
            <Field label="Target grade">
              <select name="target">
                <option value="">No target</option>
                {Object.keys(policy.data?.policy.thresholds || {}).map((key) => (
                  <option key={key}>{key}</option>
                ))}
              </select>
            </Field>
            {assessments
              .filter(
                (row) =>
                  row.data.maximum &&
                  !results.some(
                    (result) => result.assessment_id === row.id && result.data.state === 'actual',
                  ),
              )
              .map((row) => (
                <Field key={row.id} label={row.data.title + ' hypothetical score'}>
                  <input
                    type="number"
                    min="0"
                    max={row.data.maximum || undefined}
                    step="any"
                    name={row.id}
                  />
                </Field>
              ))}
          </div>
          <Button type="submit" className="primary" disabled={save.busy}>
            <Calculator size={16} /> Run grade simulation
          </Button>
        </form>
        {scenario && (
          <div className="notice" role="status">
            <Pill>Hypothetical</Pill>
            <span>
              Earned {displayMark(scenario.earned)} · maximum {displayMark(scenario.maximum_attainable)}
              {scenario.target_feasible != null &&
                (scenario.target_feasible ? ' · Target feasible' : ' · Target unreachable')}
              {gradeNotice(scenario) && ' · ' + gradeNotice(scenario)}
            </span>
          </div>
        )}
      </Section>
      <Section
        title="Attendance"
        className="panel"
        action={<ActionLink to="/utilities#import">Authorized import</ActionLink>}
      >
        {attendance.isPending ? (
          <Loading />
        ) : (
          a && (
            <>
              <div className="metrics attendance-metrics">
                <div>
                  <span>Attendance rate</span>
                  <strong>
                    {a.metrics.percentage != null ? displayMark(a.metrics.percentage) + '%' : '—'}
                  </strong>
                  <small>{a.metrics.denominator} known eligible sessions</small>
                </div>
                <div>
                  <span>Estimated mark loss</span>
                  <strong>{displayMark(a.metrics.estimated_loss, 4)}</strong>
                  <small>{a.metrics.estimate_status}</small>
                </div>
              </div>
              <div className="actions counts">
                {(['attended', 'missed', 'unknown', 'upcoming'] as const).map((status) => (
                  <Pill key={status}>
                    {status} {a.metrics[status]}
                  </Pill>
                ))}
              </div>
              {!!a.source_summaries.length && (
                <div className="stack">
                  {a.source_summaries.map((row) => (
                    <p key={row.id}>
                      {row.data.attended} attended of {row.data.held} held{' '}
                      <Source value={row.provenance} />
                    </p>
                  ))}
                </div>
              )}
              {a.sessions.items.length ? (
                <ul className="clean-list">
                  {a.sessions.items.map((entry) => (
                    <li key={entry.id}>
                      <div className="list-row">
                        <span>
                          <strong>{dayLabel(entry.data.day)}</strong>
                          <small>{nameKey(entry.data.classification)}</small>
                        </span>
                        <Pill>{entry.data.status}</Pill>
                        <Button onClick={() => setEdit(edit === entry.id ? undefined : entry.id)}>
                          {edit === entry.id ? 'Cancel' : 'Correct'}
                        </Button>
                      </div>
                      {edit === entry.id && (
                        <AttendanceEditor id={id} entry={entry} after={() => setEdit(undefined)} />
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>No individual sessions recorded.</Empty>
              )}
              {(attendanceOffset > 0 || a.sessions.next_offset != null) && (
                <div className="actions">
                  <Button
                    disabled={!attendanceOffset}
                    onClick={() => setAttendanceOffset(Math.max(0, attendanceOffset - 20))}
                  >
                    Previous
                  </Button>
                  <Button
                    disabled={a.sessions.next_offset == null}
                    onClick={() => setAttendanceOffset(a.sessions.next_offset ?? 0)}
                  >
                    Next
                  </Button>
                </div>
              )}
            </>
          )
        )}
        <details className="fold">
          <summary>Record a session manually</summary>
          <AttendanceEditor id={id} />
        </details>
        <details className="fold">
          <summary>Attendance impact simulator</summary>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              const v = new FormData(e.currentTarget)
              void save.run(
                () =>
                  take(
                    api.POST('/api/v1/attendance/{course_id}/simulations', {
                      params: { path: { course_id: id } },
                      body: {
                        additional_attended: Number(v.get('attended')),
                        additional_missed: Number(v.get('missed')),
                      },
                    }),
                  ),
                'Attendance scenario calculated',
                setProjection,
              )
            }}
          >
            <div className="form-grid">
              <Field label="Additional attended">
                <input type="number" name="attended" min="0" max="500" defaultValue="0" required />
              </Field>
              <Field label="Additional missed">
                <input type="number" name="missed" min="0" max="500" defaultValue="0" required />
              </Field>
            </div>
            <Button type="submit" disabled={save.busy}>
              Project attendance
            </Button>
          </form>
          {projection && (
            <div className="notice" role="status">
              <Pill>Hypothetical</Pill>
              <span>
                {displayMark(projection.projected.percentage)}% · eligible denominator{' '}
                {projection.projected.denominator} · estimated mark loss{' '}
                {displayMark(projection.projected.estimated_loss, 4)}
              </span>
            </div>
          )}
        </details>
      </Section>
    </div>
  )
}

export function Progress() {
  const [query, setQuery] = useSearchParams()
  const courses = useCourses()
  const id = query.get('course') || courses.data?.items[0]?.id || ''
  return (
    <div className="page">
      <Heading
        title="Grades & attendance"
        detail="Recorded marks, session history and policy-based estimates."
        actions={<CourseSelect value={id} change={(course) => setQuery(course ? { course } : {})} />}
      />
      <ErrorNote error={courses.error} />
      {courses.isPending ? (
        <Loading />
      ) : id ? (
        <GradesAndAttendance key={id} id={id} />
      ) : (
        <Empty>Add a course to track academic progress.</Empty>
      )}
    </div>
  )
}

function GPAForm() {
  const save = useSave()
  const [result, setResult] = useState<Schema['GPAView']>()
  const [issue, setIssue] = useState('')
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setIssue('')
    const f = new FormData(e.currentTarget)
    const field = (name: string) => String(f.get(name) || '').trim()
    const gradePoints: Record<string, string> = {}
    for (const line of field('scale')
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean)) {
      const [grade, point, ...extra] = line.split('=').map((s) => s.trim())
      if (!grade || !point || extra.length || grade in gradePoints) {
        setIssue('Use unique Grade=points values, one per line.')
        return
      }
      gradePoints[grade] = point
    }
    const term = field('term')
    const proposed: Schema['GPAScenario']['proposed'] = field('grade')
      ? [
          {
            course_key: field('course_key'),
            title: field('title'),
            term,
            completed_on: field('completed'),
            credits: field('credits'),
            grade: field('grade'),
            classification: 'student_reported',
          },
        ]
      : []
    void save.run(
      () =>
        take(
          api.POST('/api/v1/analytics/gpa-scenarios', {
            body: {
              rules: {
                confirmed_credit_rules: true,
                confirmed_grade_points: true,
                confirmed_retake_rules: true,
                grade_points: gradePoints,
                retakes: field('retakes') as Schema['GPAScale']['retakes'],
                history_complete: field('complete') === 'on',
              },
              target_term: term,
              proposed,
            },
          }),
        ),
      'GPA scenario calculated',
      setResult,
    )
  }
  return (
    <>
      <form className="stack" onSubmit={submit}>
        <div className="form-grid">
          <Field label="Target term">
            <input name="term" required />
          </Field>
          <Field label="Retake policy">
            <select name="retakes">
              <option value="all_attempts">Count all attempts</option>
              <option value="latest_attempt">Count latest attempt</option>
            </select>
          </Field>
        </div>
        <Field label="Verified grade points (Grade=points)">
          <textarea name="scale" rows={3} required placeholder={'A=4.0\nB=3.0'} />
        </Field>
        <details className="fold">
          <summary>Add a hypothetical course attempt</summary>
          <div className="form-grid">
            {[
              ['course_key', 'Course code'],
              ['title', 'Course title'],
              ['grade', 'Proposed grade'],
            ].map(([name, label]) => (
              <Field key={name} label={label}>
                <input name={name} />
              </Field>
            ))}
            <Field label="Credits">
              <input name="credits" type="number" step=".01" min=".01" max="30" />
            </Field>
            <Field label="Completion date">
              <input name="completed" type="date" />
            </Field>
          </div>
        </details>
        <label className="check">
          <input type="checkbox" required /> I verified the credit rules, grade points and retake policy
        </label>
        <label className="check">
          <input type="checkbox" name="complete" /> My relevant course history is complete
        </label>
        <ErrorNote error={issue || save.error} />
        <Button type="submit" className="primary" disabled={save.busy}>
          Calculate GPA scenario
        </Button>
      </form>
      {result && (
        <div className="notice" role="status">
          <Pill>Hypothetical</Pill>
          <span>
            {result.status === 'calculated'
              ? 'Term GPA ' +
                displayMark(result.gpa) +
                ' · CGPA ' +
                displayMark(result.cgpa) +
                ' · credits ' +
                displayMark(result.attempted_credits)
              : explain(result.reason || 'unavailable')}
          </span>
        </div>
      )}
    </>
  )
}

export function Analytics() {
  const [offset, setOffset] = useState(0)
  const past = useQuery({
    queryKey: ['history', offset],
    queryFn: () =>
      take(api.GET('/api/v1/analytics/history', { params: { query: { limit: 30, offset } } })),
  })
  const save = useSave()
  const items = past.data?.courses.items || []
  const gradeRows = past.data?.published_course_grades.items || []
  const overviews = past.data?.term_and_cumulative.items || []
  const hasNext =
    past.data?.courses.next_offset != null ||
    past.data?.published_course_grades.next_offset != null ||
    past.data?.term_and_cumulative.next_offset != null
  return (
    <div className="page">
      <Heading title="Academic analytics" detail="Academic history and hypothetical scenarios." />
      <Section
        title="Academic history"
        className="panel"
        action={<ActionLink to="/utilities#import">Import records</ActionLink>}
      >
        <ErrorNote error={past.error} retry={() => void past.refetch()} />
        {past.isPending ? (
          <Loading />
        ) : !items.length && !gradeRows.length && !overviews.length ? (
          <Empty>No academic history to show.</Empty>
        ) : (
          <ul className="clean-list">
            {items.map((item) => (
              <li key={item.id} className="list-row">
                <span>
                  <strong>
                    {item.data.course_key} · {item.data.title}
                  </strong>
                  <small>
                    {item.data.term} · {item.data.credits} credits · {nameKey(item.data.classification)}
                  </small>
                </span>
                <Pill>{item.data.grade}</Pill>
                <Source value={item.provenance} />
              </li>
            ))}
            {gradeRows.map((item) => (
              <li key={item.id} className="list-row">
                <span>
                  <strong>Published grade {item.data.grade}</strong>
                  <small>{item.data.term || 'Term unavailable'}</small>
                </span>
                <Source value={item.provenance} />
              </li>
            ))}
            {overviews.map((item) => (
              <li key={item.id} className="list-row">
                <span>
                  <strong>
                    {item.data.term || 'Cumulative'} · {dayLabel(item.data.as_of)}
                  </strong>
                  <small>
                    {item.data.credits} credits · GPA {displayMark(item.data.gpa)} · CGPA{' '}
                    {displayMark(item.data.cgpa)}
                  </small>
                </span>
                <Source value={item.provenance} />
              </li>
            ))}
          </ul>
        )}
        {(offset > 0 || hasNext) && (
          <div className="actions">
            <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>
              Previous
            </Button>
            <Button disabled={!hasNext} onClick={() => setOffset(offset + 30)}>
              Next
            </Button>
          </div>
        )}
        <details className="fold">
          <summary>Add student-reported history</summary>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              const f = new FormData(e.currentTarget),
                form = e.currentTarget
              const field = (name: string) => String(f.get(name))
              void save.run(
                () =>
                  take(
                    api.POST('/api/v1/analytics/history', {
                      body: {
                        course_key: field('code'),
                        title: field('title'),
                        term: field('term'),
                        completed_on: field('date'),
                        credits: field('credits'),
                        grade: field('grade'),
                        classification: 'student_reported',
                      },
                    }),
                  ),
                'History recorded',
                () => form.reset(),
              )
            }}
          >
            <div className="form-grid">
              {[
                ['code', 'Course code'],
                ['title', 'Title'],
                ['term', 'Term'],
                ['grade', 'Grade'],
              ].map(([key, label]) => (
                <Field key={key} label={label}>
                  <input name={key} required />
                </Field>
              ))}
              <Field label="Completed on">
                <input type="date" name="date" required />
              </Field>
              <Field label="Credits">
                <input type="number" name="credits" min=".01" max="30" step=".01" required />
              </Field>
            </div>
            <ErrorNote error={save.error} />
            <Button type="submit">Save record</Button>
          </form>
        </details>
      </Section>
      <Section title="GPA and CGPA scenario" className="panel" action={<Calculator size={20} />}>
        <GPAForm />
      </Section>
    </div>
  )
}

export function Utilities() {
  const [id, setId] = useState('')
  return (
    <div className="page">
      <Heading
        title="Utilities"
        detail="Work with verified policies, attendance and permitted source files."
      />
      <div className="two-col">
        <Section title="Outline and attendance" className="panel">
          <CourseSelect value={id} change={setId} />
          {id && (
            <div className="actions">
              <ActionLink to={'/courses/' + id + '/policy'}>
                Outline analyzer <ArrowRight size={15} />
              </ActionLink>
              <ActionLink to={'/progress?course=' + id}>Attendance tools</ActionLink>
            </div>
          )}
        </Section>
        <Section title="GPA and CGPA" className="panel">
          <p className="muted">Calculate a hypothetical scenario with verified academic rules.</p>
          <ActionLink to="/analytics">
            Open academic analytics <ArrowRight size={15} />
          </ActionLink>
        </Section>
      </div>
      <AssistedImport />
    </div>
  )
}
