import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Check, ClipboardList, Plus, Sparkles } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Heading,
  JobStatus,
  Loading,
  Pill,
  Section,
} from '../components/ui'
import { api, take, type Schema } from '../lib/api'
import { useCourses, useSave } from '../lib/data'
import { dayKey, dayLabel, nameKey } from '../lib/display'
import { useJob } from '../lib/jobs'

type Course = Schema['Course']
const states = ['pending', 'in_progress', 'completed'] as const

function PlanRequest({ courses, done }: { courses: Course[]; done: (id: string) => void }) {
  const [dates, setDates] = useState([dayKey()])
  const [message, setMessage] = useState('')
  const save = useSave(),
    tracker = useJob()
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const courseIds = f.getAll('courses').map(String)
    if (!courseIds.length) {
      setMessage('Choose at least one course.')
      return
    }
    setMessage('')
    const body: Schema['PlanRequest'] = {
      course_ids: courseIds,
      goal: String(f.get('goal')),
      availability: dates.map((day, index) => ({ day, minutes: Number(f.get('minutes' + index)) })),
    }
    const mode = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')
    if (mode === 'manual')
      void save.run(
        () => take(api.POST('/api/v1/study-plans', { body: { ...body, tasks: [] } })),
        'Manual draft saved',
        (plan) => done(plan.id),
      )
    else
      void tracker.run(
        () => take(api.POST('/api/v1/study-plans/generate', { body })),
        (job) => done(String(job.result?.plan_id || '')),
      )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <Field label="Study goal">
        <input
          name="goal"
          placeholder="Review verified topics before the next deadline"
          required
          maxLength={240}
        />
      </Field>
      <fieldset className="check-grid">
        <legend>Courses to include</legend>
        {courses.map((course) => (
          <label key={course.id} className="check">
            <input
              name="courses"
              value={course.id}
              type="checkbox"
              defaultChecked={courses.length === 1}
            />
            {course.code} · {course.title}
          </label>
        ))}
      </fieldset>
      <div className="section-heading">
        <h3>Study availability</h3>
        <Button onClick={() => setDates([...dates, dayKey()])} disabled={dates.length >= 31}>
          <Plus size={15} /> Add day
        </Button>
      </div>
      {dates.map((date, index) => (
        <div key={index} className="form-grid">
          <Field label="Available date">
            <input
              type="date"
              value={date}
              min={dayKey()}
              required
              onChange={(e) => setDates(dates.map((d, i) => (i === index ? e.target.value : d)))}
            />
          </Field>
          <Field label="Minutes available">
            <input name={'minutes' + index} type="number" min="5" max="720" defaultValue={60} required />
          </Field>
          {dates.length > 1 && (
            <Button onClick={() => setDates(dates.filter((_, i) => i !== index))}>Remove day</Button>
          )}
        </div>
      ))}
      <ErrorNote error={message || save.error} />
      <JobStatus tracker={tracker} />
      <div className="actions">
        <Button
          type="submit"
          value="ai"
          className="primary"
          disabled={tracker.busy || save.busy || !courses.length}
        >
          <Sparkles size={16} /> Generate study plan
        </Button>
        <Button type="submit" value="manual" disabled={save.busy || !courses.length}>
          Start manual draft
        </Button>
      </div>
    </form>
  )
}

function PlanDraft({
  plan,
  courses,
  active,
}: {
  plan: Schema['PlanView']
  courses: Course[]
  active: boolean
}) {
  const [tasks, setTasks] = useState(plan.data.tasks)
  const [replace, setReplace] = useState(false)
  const save = useSave()
  function update(index: number, value: Partial<Schema['PlannedTask']>) {
    setTasks(tasks.map((task, i) => (i === index ? { ...task, ...value } : task)))
  }
  function review(action: Schema['PlanReview']['action']) {
    void save.run(
      () =>
        take(
          api.POST('/api/v1/study-plans/{plan_id}/review', {
            params: { path: { plan_id: plan.id } },
            body: { action, tasks: action === 'reject' ? undefined : tasks, replace_active: replace },
          }),
        ),
      action === 'accept' ? 'Plan accepted' : action === 'reject' ? 'Plan rejected' : 'Draft saved',
    )
  }
  const eligible = courses.filter((course) => plan.data.course_ids.includes(course.id))
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        review(
          (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'accept'
            ? 'accept'
            : 'edit',
        )
      }}
    >
      <div className="actions">
        {plan.data.availability.map((slot) => (
          <Pill key={slot.day}>
            {dayLabel(slot.day)} · {slot.minutes} min
          </Pill>
        ))}
      </div>
      {plan.data.warnings?.map((warning) => (
        <p className="warn-text" key={warning}>
          {warning}
        </p>
      ))}
      {tasks.map((task, index) => (
        <div className="fold stack" key={index}>
          <div className="form-grid">
            <Field label="Task title">
              <input
                required
                value={task.title}
                onChange={(e) => update(index, { title: e.target.value })}
              />
            </Field>
            <Field label="Course">
              <select
                value={task.course_id}
                required
                onChange={(e) => update(index, { course_id: e.target.value })}
              >
                {eligible.map((course) => (
                  <option key={course.id} value={course.id}>
                    {course.code} · {course.title}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Topic">
              <input
                value={task.topic || ''}
                onChange={(e) => update(index, { topic: e.target.value || null })}
              />
            </Field>
            <Field label="Due date">
              <select
                value={task.due_date}
                onChange={(e) => update(index, { due_date: e.target.value })}
              >
                {plan.data.availability.map((value) => (
                  <option key={value.day} value={value.day}>
                    {dayLabel(value.day)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Duration (minutes)">
              <input
                type="number"
                min="5"
                max="480"
                required
                value={task.duration_minutes}
                onChange={(e) => update(index, { duration_minutes: Number(e.target.value) })}
              />
            </Field>
          </div>
          <Button onClick={() => setTasks(tasks.filter((_, i) => i !== index))}>Remove task</Button>
        </div>
      ))}
      <Button
        onClick={() =>
          setTasks([
            ...tasks,
            {
              title: '',
              course_id: eligible[0]?.id || '',
              due_date: plan.data.availability[0].day,
              duration_minutes: 25,
              state: 'pending',
            },
          ])
        }
      >
        <Plus size={16} /> Add draft task
      </Button>
      {active && (
        <label className="check">
          <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />{' '}
          Replace the current active plan
        </label>
      )}
      <ErrorNote error={save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      <div className="actions">
        <Button value="accept" type="submit" className="primary" disabled={save.busy || !tasks.length}>
          <Check size={16} /> Accept plan
        </Button>
        <Button value="edit" type="submit" disabled={save.busy}>
          Save draft edits
        </Button>
        <Button className="danger" disabled={save.busy} onClick={() => review('reject')}>
          Reject plan
        </Button>
      </div>
    </form>
  )
}

function TaskEditor({
  entry,
  courses,
  done,
}: {
  entry?: Schema['TaskView']
  courses: Course[]
  done: () => void
}) {
  const save = useSave()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const f = new FormData(event.currentTarget)
    const body: Schema['TaskInput'] = {
      course_id: String(f.get('course') || '') || null,
      plan_id: entry?.plan_id || null,
      task: {
        title: String(f.get('title')),
        topic: String(f.get('topic') || '') || null,
        due_date: String(f.get('date')),
        duration_minutes: Number(f.get('duration')),
        state: f.get('state') as Schema['Task']['state'],
      },
    }
    if (entry)
      void save.run(
        () =>
          take(api.PUT('/api/v1/tasks/{task_id}', { params: { path: { task_id: entry.id } }, body })),
        'Task updated',
        done,
      )
    else void save.run(() => take(api.POST('/api/v1/tasks', { body })), 'Task created', done)
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <Field label="Task title">
          <input name="title" defaultValue={entry?.data.title} maxLength={240} required />
        </Field>
        <Field label="Course">
          <select name="course" defaultValue={entry?.course_id || ''}>
            <option value="">Unassigned</option>
            {courses.map((course) => (
              <option value={course.id} key={course.id}>
                {course.code} · {course.title}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Topic">
          <input name="topic" defaultValue={entry?.data.topic || ''} />
        </Field>
        <Field label="Due date">
          <input name="date" type="date" required defaultValue={entry?.data.due_date || dayKey()} />
        </Field>
        <Field label="Duration (minutes)">
          <input
            name="duration"
            type="number"
            min="5"
            max="480"
            required
            defaultValue={entry?.data.duration_minutes || 30}
          />
        </Field>
        <Field label="Task status">
          <select name="state" defaultValue={entry?.data.state || 'pending'}>
            {states.map((state) => (
              <option value={state} key={state}>
                {nameKey(state)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <ErrorNote error={save.error} />
      <Button type="submit" className="primary" disabled={save.busy}>
        Save task
      </Button>
    </form>
  )
}

export function Planner() {
  const [query] = useSearchParams()
  const target = query.get('task')
  const courses = useCourses()
  const list = useQuery({
    queryKey: ['plans'],
    queryFn: () => take(api.GET('/api/v1/study-plans', { params: { query: { limit: 100 } } })),
  })
  const [selection, setSelection] = useState('')
  const [editor, setEditor] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [planForm, setPlanForm] = useState(false)
  const [offset, setOffset] = useState(0)
  const [filter, setFilter] = useState({
    course: '',
    state: '',
    start: '',
    end: '',
    overdue: false,
    active: false,
  })
  const active = list.data?.items.find((plan) => plan.state === 'active')
  const selected =
    list.data?.items.find((plan) => plan.id === selection) || active || list.data?.items[0]
  const activity = useQuery({
    queryKey: ['plan-progress', active?.id],
    enabled: !!active,
    queryFn: () =>
      take(
        api.GET('/api/v1/study-plans/{plan_id}/progress', { params: { path: { plan_id: active!.id } } }),
      ),
  })
  const tasks = useQuery({
    queryKey: ['tasks', filter, active?.id, offset],
    queryFn: () =>
      take(
        api.GET('/api/v1/tasks', {
          params: {
            query: {
              course_id: filter.course || undefined,
              status: (filter.state || undefined) as (typeof states)[number] | undefined,
              start: filter.start || undefined,
              end: filter.end || undefined,
              overdue: filter.overdue || undefined,
              plan_id: filter.active ? active?.id : undefined,
              limit: 20,
              offset,
            },
          },
        }),
      ),
  })
  const direct = useQuery({
    queryKey: ['task', target],
    enabled: !!target,
    queryFn: () => take(api.GET('/api/v1/tasks/{task_id}', { params: { path: { task_id: target! } } })),
  })
  const save = useSave()
  const all = courses.data?.items || []
  function setState(task: Schema['TaskView'], state: (typeof states)[number]) {
    void save.run(
      () =>
        take(
          api.PUT('/api/v1/tasks/{task_id}', {
            params: { path: { task_id: task.id } },
            body: { course_id: task.course_id, plan_id: task.plan_id, task: { ...task.data, state } },
          }),
        ),
      'Task updated',
    )
  }
  function taskRow(task: Schema['TaskView']) {
    return (
      <li key={task.id} className={target === task.id ? 'task-highlight' : ''}>
        <div className="list-row">
          <span className="list-icon">
            <ClipboardList size={17} />
          </span>
          <span>
            <strong>{task.data.title}</strong>
            <small>
              {dayLabel(task.data.due_date)} · {task.data.duration_minutes} min{' '}
              {task.data.topic && ' · ' + task.data.topic}
            </small>
          </span>
          <Pill tone={task.overdue ? 'warn' : task.data.state === 'completed' ? 'good' : ''}>
            {task.overdue ? 'Overdue' : nameKey(task.data.state || 'pending')}
          </Pill>
          <Button
            disabled={save.busy}
            onClick={() => setState(task, task.data.state === 'completed' ? 'pending' : 'completed')}
          >
            {task.data.state === 'completed' ? 'Reopen' : 'Complete'}
          </Button>
          <Button onClick={() => setEditor(editor === task.id ? null : task.id)}>
            {editor === task.id ? 'Close' : 'Edit'}
          </Button>
        </div>
        {editor === task.id && (
          <div className="fold">
            <TaskEditor entry={task} courses={all} done={() => setEditor(null)} />
            <details>
              <summary>Remove task</summary>
              <Button
                className="danger"
                onClick={() =>
                  void save.run(
                    () =>
                      take(
                        api.DELETE('/api/v1/tasks/{task_id}', {
                          params: { path: { task_id: task.id } },
                        }),
                      ),
                    'Task removed',
                    () => setEditor(null),
                  )
                }
              >
                Confirm task removal
              </Button>
            </details>
          </div>
        )}
      </li>
    )
  }
  const rows = tasks.data?.items || []
  const change = (patch: Partial<typeof filter>) => {
    setFilter({ ...filter, ...patch })
    setOffset(0)
  }
  return (
    <div className="page">
      <Heading
        title="Study planner"
        detail="Turn verified topics and available time into a plan you control."
        actions={
          <>
            <Button className="primary" onClick={() => setPlanForm(!planForm)}>
              <Sparkles size={16} /> New study plan
            </Button>
            <Button onClick={() => setAdding(!adding)}>
              <Plus size={16} /> New task
            </Button>
          </>
        }
      />
      <ErrorNote error={list.error || courses.error || save.error || direct.error} />
      {planForm && (
        <Section
          title="Build a study plan"
          className="panel"
          action={<Button onClick={() => setPlanForm(false)}>Close</Button>}
        >
          <PlanRequest
            courses={all}
            done={(id) => {
              setSelection(id)
              setPlanForm(false)
            }}
          />
        </Section>
      )}
      {activity.data && (
        <Section title="Active plan progress" className="panel">
          <div className="metrics">
            <div>
              <span>Completed tasks</span>
              <strong>
                {activity.data.completed} / {activity.data.total}
              </strong>
            </div>
            <div>
              <span>Completed minutes</span>
              <strong>{activity.data.completed_minutes}</strong>
            </div>
            <div>
              <span>Overdue</span>
              <strong>{activity.data.overdue}</strong>
            </div>
          </div>
          <p className="metadata">Student-reported activity</p>
        </Section>
      )}
      <Section title="Study plans" className="panel" action={<CalendarDays size={19} />}>
        {list.isPending ? (
          <Loading />
        ) : selected ? (
          <div className="stack">
            <Field label="Select plan">
              <select value={selected.id} onChange={(e) => setSelection(e.target.value)}>
                {list.data?.items.map((plan) => (
                  <option value={plan.id} key={plan.id}>
                    {plan.data.goal} · {plan.state}
                  </option>
                ))}
              </select>
            </Field>
            <div className="actions">
              <Pill tone={selected.state === 'active' ? 'good' : 'warn'}>{selected.state}</Pill>
              <Pill>{selected.data.origin}</Pill>
            </div>
            {selected.state === 'draft' ? (
              <PlanDraft key={selected.id} plan={selected} courses={all} active={!!active} />
            ) : (
              <p>{selected.data.goal}</p>
            )}
          </div>
        ) : (
          <Empty>No study plan. Create a draft or add a manual task.</Empty>
        )}
      </Section>
      <Section title="Tasks" className="panel">
        {adding && <TaskEditor courses={all} done={() => setAdding(false)} />}
        <div className="form-grid">
          <Field label="Filter by course">
            <select value={filter.course} onChange={(e) => change({ course: e.target.value })}>
              <option value="">All courses</option>
              {all.map((course) => (
                <option key={course.id} value={course.id}>
                  {course.code}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Filter by state">
            <select value={filter.state} onChange={(e) => change({ state: e.target.value })}>
              <option value="">Any state</option>
              {states.map((value) => (
                <option key={value} value={value}>
                  {nameKey(value)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Due from">
            <input
              type="date"
              value={filter.start}
              onChange={(e) => change({ start: e.target.value })}
            />
          </Field>
          <Field label="Due through">
            <input type="date" value={filter.end} onChange={(e) => change({ end: e.target.value })} />
          </Field>
        </div>
        <div className="actions">
          <label className="check">
            <input
              type="checkbox"
              checked={filter.overdue}
              onChange={(e) => change({ overdue: e.target.checked })}
            />{' '}
            Overdue only
          </label>
          {active && (
            <label className="check">
              <input
                type="checkbox"
                checked={filter.active}
                onChange={(e) => change({ active: e.target.checked })}
              />{' '}
              Active plan only
            </label>
          )}
        </div>
        <ErrorNote error={tasks.error} retry={() => void tasks.refetch()} />
        {tasks.isPending ? (
          <Loading />
        ) : (
          <ul className="clean-list">
            {direct.data && !rows.some((task) => task.id === direct.data!.id) && taskRow(direct.data)}
            {rows.map(taskRow)}
          </ul>
        )}
        {!tasks.isPending && !rows.length && !direct.data && <Empty>No matching tasks.</Empty>}
        {(offset > 0 || tasks.data?.next_offset != null) && (
          <div className="actions">
            <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 20))}>
              Previous
            </Button>
            <Button
              disabled={tasks.data?.next_offset == null}
              onClick={() => setOffset(tasks.data?.next_offset ?? 0)}
            >
              Next
            </Button>
          </div>
        )}
      </Section>
    </div>
  )
}
