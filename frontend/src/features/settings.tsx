import { useEffect, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  Bell,
  BookOpen,
  Database,
  GraduationCap,
  Mail,
  Plug2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { useWorkspace } from '../app/context'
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
} from '../components/ui'
import { api, explain, take, type Schema } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSave } from '../lib/data'
import { nameKey, stampLabel } from '../lib/display'
import { useJob } from '../lib/jobs'

type Provider = Schema['ConnectionView']['provider']
type OAuthProvider = Exclude<Provider, 'rds3'>
const providers = [
  { id: 'gmail', name: 'Gmail', detail: 'Approved academic labels and notices.', icon: Mail },
  { id: 'canvas', name: 'Canvas', detail: 'Courses, modules, assignments and grades.', icon: BookOpen },
  {
    id: 'classroom',
    name: 'Google Classroom',
    detail: 'Coursework, announcements and materials.',
    icon: GraduationCap,
  },
  {
    id: 'rds3',
    name: 'RDS3',
    detail: 'Assisted attendance and academic history import.',
    icon: Database,
  },
] as const
const oauthKey = 'nsu.provider.consent'

function ConnectionCard({
  provider,
  row,
}: {
  provider: (typeof providers)[number]
  row?: Schema['ConnectionView']
}) {
  const { capabilities, profile } = useWorkspace()
  const save = useSave()
  const tracker = useJob()
  const { id, name, detail, icon: Icon } = provider
  const canOAuth = capabilities.oauth_providers.includes(id)
  const isOnline = row && !['disconnected', 'expired', 'blocked'].includes(row.state)
  const label = row ? nameKey(row.state) : 'Not connected'
  const recover = !row || ['failed', 'expired', 'blocked', 'disconnected'].includes(row.state)
  function connect() {
    if (id === 'rds3') {
      void save.run(
        () =>
          take(
            api.PUT('/api/v1/connections/{provider}', {
              params: { path: { provider: id } },
              body: { mode: 'import' },
            }),
          ),
        'Assisted import enabled',
      )
      return
    }
    void save.run(
      () =>
        take(
          api.POST('/api/v1/connections/{provider}/oauth/start', { params: { path: { provider: id } } }),
        ),
      'Opening provider authorization',
      (data) => {
        const destination = new URL(data.authorization_url)
        if (destination.protocol !== 'https:') return
        sessionStorage.setItem(
          oauthKey,
          JSON.stringify({ provider: id, state: destination.searchParams.get('state') }),
        )
        location.assign(destination)
      },
    )
  }
  return (
    <article className="panel connection-card">
      <div className="section-heading">
        <span className="list-icon">
          <Icon size={21} />
        </span>
        <Pill tone={row?.stale ? 'warn' : isOnline ? 'good' : ''}>{label}</Pill>
      </div>
      <h2>{name}</h2>
      <p className="muted">{detail}</p>
      {row && (
        <p className="metadata">
          Last successful sync {stampLabel(row.last_success, profile.settings.timezone)}
          {row.mode === 'mock' && ' · fictional snapshot'}
        </p>
      )}
      {row?.error_code && <ErrorNote error={explain(row.error_code)} />}
      {!canOAuth && id !== 'rds3' && <p className="metadata">Approved OAuth setup required.</p>}
      <div className="actions">
        {(canOAuth || id === 'rds3') && (recover || id !== 'rds3') && (
          <Button disabled={save.busy} onClick={connect}>
            {id === 'rds3' ? 'Enable assisted import' : row ? 'Reconnect' : 'Connect'}
          </Button>
        )}
        {id === 'rds3' && capabilities.rds3_mock && row?.mode !== 'mock' && (
          <Button
            disabled={save.busy}
            onClick={() =>
              void save.run(
                () =>
                  take(
                    api.PUT('/api/v1/connections/{provider}', {
                      params: { path: { provider: 'rds3' } },
                      body: { mode: 'mock' },
                    }),
                  ),
                'Fictional connector enabled',
              )
            }
          >
            Connect fictional snapshot
          </Button>
        )}
        {id === 'rds3' && <ActionLink to="/utilities#import">Import records</ActionLink>}
        {isOnline && row.mode !== 'import' && (
          <Button
            className="primary"
            disabled={tracker.busy}
            onClick={() =>
              void tracker.run(() =>
                take(
                  api.POST('/api/v1/connections/{provider}/refresh', {
                    params: { path: { provider: id } },
                  }),
                ),
              )
            }
          >
            <RefreshCw size={15} /> Sync now
          </Button>
        )}
      </div>
      <JobStatus tracker={tracker} />
      <ErrorNote error={save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      {isOnline && row.mode !== 'import' && (
        <details className="fold">
          <summary>Sync schedule</summary>
          <form
            className="actions"
            onSubmit={(event) => {
              event.preventDefault()
              const value = String(new FormData(event.currentTarget).get('interval'))
              void save.run(
                () =>
                  take(
                    api.PUT('/api/v1/connections/{provider}/schedule', {
                      params: { path: { provider: id } },
                      body: { interval_minutes: value ? Number(value) : null },
                    }),
                  ),
                'Schedule updated',
              )
            }}
          >
            <Field label="Automatic sync">
              <select name="interval" defaultValue={row.interval_minutes ?? ''}>
                <option value="">Paused</option>
                {[15, 30, 60, 360, 1440].map((value) => (
                  <option key={value} value={value}>
                    {value} min
                  </option>
                ))}
                {row.interval_minutes != null &&
                  ![15, 30, 60, 360, 1440].includes(row.interval_minutes) && (
                    <option value={row.interval_minutes}>{row.interval_minutes} min</option>
                  )}
              </select>
            </Field>
            <Button type="submit" disabled={save.busy}>
              Save schedule
            </Button>
          </form>
        </details>
      )}
      {row && (
        <details className="fold">
          <summary>Manage stored data</summary>
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault()
              const purge = new FormData(event.currentTarget).get('purge') === 'on'
              void save.run(
                () =>
                  take(
                    api.DELETE('/api/v1/connections/{provider}', {
                      params: { path: { provider: id }, query: { purge } },
                    }),
                  ),
                purge ? 'Connection and stored source data removed' : 'Disconnected',
                (result) => {
                  if (result.provider_revocation === 'manual_required')
                    window.dispatchEvent(new CustomEvent('nsu-revocation', { detail: name }))
                },
              )
            }}
          >
            <label className="check">
              <input type="checkbox" name="purge" /> Remove previously imported and synchronized records
            </label>
            <Button className="danger" type="submit" disabled={save.busy}>
              {row.state === 'disconnected' ? 'Apply removal' : 'Disconnect'}
            </Button>
          </form>
        </details>
      )}
    </article>
  )
}

export function Connections() {
  const [revocation, setRevocation] = useState('')
  useEffect(() => {
    const listener = (event: Event) => setRevocation((event as CustomEvent<string>).detail)
    window.addEventListener('nsu-revocation', listener)
    return () => window.removeEventListener('nsu-revocation', listener)
  }, [])
  const links = useQuery({
    queryKey: ['connections'],
    queryFn: () => take(api.GET('/api/v1/connections')),
    refetchInterval: 5000,
  })
  const jobList = useQuery({
    queryKey: ['jobs'],
    queryFn: () => take(api.GET('/api/v1/sync/jobs', { params: { query: { limit: 12 } } })),
    refetchInterval: 5000,
  })
  return (
    <div className="page">
      <Heading
        title="Connected accounts"
        detail="Connect sources independently, or continue with manual records."
        actions={
          <ActionLink to="/">
            Go to workspace <ArrowRight size={15} />
          </ActionLink>
        }
      />
      {revocation && (
        <div className="notice" role="status">
          Revoke the remaining grant in {revocation} account settings.
        </div>
      )}
      <ErrorNote error={links.error} retry={() => void links.refetch()} />
      {links.isPending ? (
        <Loading />
      ) : (
        links.data && (
          <div className="two-col">
            {providers.map((provider) => (
              <ConnectionCard
                key={provider.id}
                provider={provider}
                row={links.data.find((link) => link.provider === provider.id)}
              />
            ))}
          </div>
        )
      )}
      <Section title="Recent jobs" className="panel" action={<Plug2 size={18} />}>
        <ErrorNote error={jobList.error} retry={() => void jobList.refetch()} />
        {jobList.data?.items.length ? (
          <ul className="clean-list">
            {jobList.data.items.map((job) => (
              <li className="list-row" key={job.id}>
                <span>
                  <strong>{nameKey(job.kind)}</strong>
                  <small>
                    {stampLabel(job.updated_at)} · attempt {job.attempt}
                    {job.error_code && ' · ' + explain(job.error_code)}
                  </small>
                </span>
                <Pill tone={job.state === 'failed' ? 'warn' : job.state === 'succeeded' ? 'good' : ''}>
                  {job.state}
                </Pill>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No recent jobs.</Empty>
        )}
      </Section>
    </div>
  )
}

export function ProviderCallback() {
  const navigate = useNavigate()
  const [error, setError] = useState<unknown>()
  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const code = params.get('code'),
      state = params.get('state')
    const pending = sessionStorage.getItem(oauthKey)
    sessionStorage.removeItem(oauthKey)
    history.replaceState({}, '', location.pathname)
    let entry: { provider: OAuthProvider; state: string } | null = null
    try {
      entry = pending ? JSON.parse(pending) : null
    } catch {
      /* Restart the expired grant. */
    }
    if (
      !entry ||
      !code ||
      !state ||
      entry.state !== state ||
      !['gmail', 'canvas', 'classroom'].includes(entry.provider)
    ) {
      setError('Provider authorization was cancelled or expired. Start a new connection.')
      return
    }
    void take(
      api.POST('/api/v1/connections/{provider}/oauth/callback', {
        params: { path: { provider: entry.provider } },
        body: { code, state, interval_minutes: 60 },
      }),
    ).then(() => navigate('/connections', { replace: true }), setError)
  }, [navigate])
  return (
    <div className="page">
      <Heading title="Provider authorization" />
      {error ? (
        <>
          <ErrorNote error={error} />
          <ActionLink to="/connections">Return to connections</ActionLink>
        </>
      ) : (
        <Loading />
      )}
    </div>
  )
}

export function Settings() {
  const { profile, capabilities } = useWorkspace()
  const auth = useAuth()
  const save = useSave()
  const [theme, setTheme] = useState(() => localStorage.getItem('nsu.theme') || 'Terracotta')
  const [deleteText, setDeleteText] = useState('')
  const p = profile.settings
  const categories = ['deadline', 'exam', 'class', 'university', 'personal', 'task'] as const
  function preferences(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    void save.run(
      () =>
        take(
          api.PUT('/api/v1/settings', {
            body: {
              timezone: values.get('timezone') === 'UTC' ? 'UTC' : 'Asia/Dhaka',
              ai_consent: values.get('consent') === 'on',
              notifications: {
                enabled: values.get('reminders') === 'on',
                lead_minutes: Number(values.get('lead')),
                categories: categories.filter((c) => values.get(c) === 'on'),
              },
            },
          }),
        ),
      'Preferences saved',
    )
  }
  return (
    <div className="page">
      <Heading
        title="Settings"
        detail="Personalize your workspace and manage your data."
        actions={<Button onClick={() => void auth.logout()}>Sign out</Button>}
      />
      <ErrorNote error={save.error} />
      {save.notice && (
        <span className="success" role="status">
          {save.notice}
        </span>
      )}
      <div className="two-col">
        <Section title="Profile" className="panel">
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault()
              const name = String(new FormData(event.currentTarget).get('name'))
              void save.run(
                () => take(api.PUT('/api/v1/me', { body: { display_name: name } })),
                'Profile updated',
              )
            }}
          >
            <Field label="Display name">
              <input required name="name" defaultValue={profile.display_name} maxLength={240} />
            </Field>
            <Button className="primary" type="submit" disabled={save.busy}>
              Save profile
            </Button>
          </form>
        </Section>
        <Section title="Appearance" className="panel">
          <Field label="Workspace accent">
            <select
              value={theme}
              onChange={(event) => {
                const tone = event.target.value
                setTheme(tone)
                localStorage.setItem('nsu.theme', tone)
                document.documentElement.dataset.theme = tone.toLowerCase()
              }}
            >
              {['Terracotta', 'Sage', 'Dusk', 'Sandstone'].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </Field>
        </Section>
      </div>
      <Section title="Preferences and consent" className="panel" action={<ShieldCheck size={20} />}>
        <form className="stack" onSubmit={preferences}>
          <div className="form-grid">
            <Field label="Display time zone">
              <select name="timezone" defaultValue={p.timezone}>
                <option>Asia/Dhaka</option>
                <option>UTC</option>
              </select>
            </Field>
            <Field label="Reminder lead (minutes)">
              <input
                type="number"
                name="lead"
                min="0"
                max="10080"
                required
                defaultValue={p.notifications?.lead_minutes ?? 1440}
              />
            </Field>
          </div>
          <label className="check">
            <input type="checkbox" name="consent" defaultChecked={p.ai_consent} /> Allow AI processing of
            my authorized academic content
          </label>
          <p className="metadata">
            AI provider {capabilities.ai_provider}. Results remain drafts until reviewed. Clearing
            consent cancels pending AI work.
          </p>
          <label className="check">
            <input type="checkbox" name="reminders" defaultChecked={p.notifications?.enabled ?? true} />{' '}
            Enable in-app reminders
          </label>
          <fieldset className="check-grid">
            <legend>Reminder categories</legend>
            {categories.map((category) => (
              <label key={category} className="check">
                <input
                  type="checkbox"
                  name={category}
                  defaultChecked={p.notifications?.categories?.includes(category)}
                />
                {category}
              </label>
            ))}
          </fieldset>
          <Button type="submit" className="primary" disabled={save.busy}>
            Save preferences
          </Button>
        </form>
      </Section>
      <Section title="Account data" className="panel">
        <div className="actions">
          <ActionLink to="/connections">Manage connections</ActionLink>
        </div>
        <details className="fold">
          <summary>Delete workspace data</summary>
          <form
            className="stack"
            onSubmit={(event) => {
              event.preventDefault()
              void save.run(
                () => take(api.DELETE('/api/v1/me')),
                'Workspace removed',
                () => void auth.logout(),
              )
            }}
          >
            <p className="muted">
              This removes the application workspace and its stored data. Supabase sign-in identity is
              administered separately.
            </p>
            <Field label="Type DELETE to confirm">
              <input value={deleteText} onChange={(event) => setDeleteText(event.target.value)} />
            </Field>
            <Button type="submit" className="danger" disabled={deleteText !== 'DELETE' || save.busy}>
              Delete workspace
            </Button>
          </form>
        </details>
      </Section>
    </div>
  )
}

export function Notifications() {
  const [unread, setUnread] = useState(false)
  const [offset, setOffset] = useState(0)
  const { profile } = useWorkspace()
  const items = useQuery({
    queryKey: ['notifications', unread, offset],
    queryFn: () =>
      take(api.GET('/api/v1/notifications', { params: { query: { unread, limit: 30, offset } } })),
  })
  const save = useSave()
  return (
    <div className="page">
      <Heading
        title="Notifications"
        detail="Reminders for confirmed events and study tasks."
        actions={
          <Button
            aria-pressed={unread}
            onClick={() => {
              setUnread(!unread)
              setOffset(0)
            }}
          >
            {unread ? 'Show all' : 'Unread only'}
          </Button>
        }
      />
      <Section title="Activity" className="panel" action={<Bell size={18} />}>
        <ErrorNote error={save.error || items.error} />
        {items.isPending ? (
          <Loading />
        ) : items.data?.items.length ? (
          <ul className="clean-list">
            {items.data.items.map((item) => (
              <li key={item.id} className="list-row">
                <span className="list-icon">
                  <Bell size={15} />
                </span>
                <span>
                  <Link
                    to={
                      item.data.target_type === 'calendar'
                        ? '/calendar?event=' + item.data.target_id
                        : '/planner?task=' + item.data.target_id
                    }
                  >
                    {item.data.title}
                  </Link>
                  <small>
                    {stampLabel(item.data.deliver_at, profile.settings.timezone)} ·{' '}
                    {item.data.classification}
                  </small>
                </span>
                <Button
                  disabled={save.busy}
                  onClick={() =>
                    void save.run(() =>
                      take(
                        api.PATCH('/api/v1/notifications/{notification_id}', {
                          params: { path: { notification_id: item.id } },
                          body: { read: !item.data.read },
                        }),
                      ),
                    )
                  }
                >
                  {item.data.read ? 'Mark unread' : 'Mark read'}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No notifications to show.</Empty>
        )}
      </Section>
      {(offset > 0 || items.data?.next_offset != null) && (
        <div className="actions">
          <Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>
            Previous
          </Button>
          <Button
            disabled={items.data?.next_offset == null}
            onClick={() => setOffset(items.data?.next_offset ?? 0)}
          >
            Next
          </Button>
        </div>
      )}
    </div>
  )
}
