import { useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, LockKeyhole, Sparkles } from 'lucide-react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, take, type Schema } from '../lib/api'
import { AuthProvider, useAuth } from '../lib/auth'
import { Button, ErrorNote, Field, Loading } from '../components/ui'
import { Logo, Shell } from './Shell'

function Login({ capabilities }: { capabilities: Schema['Capabilities'] }) {
  const auth = useAuth()
  return (
    <div className="entry">
      <div className="entry-art">
        <Logo />
        <div>
          <span className="eyebrow">Academic workspace</span>
          <h1>
            Your semester.
            <br />
            <em>In focus.</em>
          </h1>
          <p>Courses, deadlines and the work that moves your semester forward.</p>
        </div>
        <span className="entry-caption">North South University · Academic prototype</span>
      </div>
      <div className="entry-panel">
        <div className="entry-content">
          <span className="mobile-entry-brand">
            <Logo />
          </span>
          <span className="entry-icon">
            <LockKeyhole size={23} />
          </span>
          <h2>Sign in to your workspace</h2>
          <ErrorNote error={auth.error} />
          {capabilities.google_sign_in && auth.googleAvailable ? (
            <Button className="primary full" onClick={() => void auth.google()}>
              Continue with Google <ArrowRight size={17} />
            </Button>
          ) : (
            <p className="muted">University sign-in requires a configured Supabase deployment.</p>
          )}
          {capabilities.demo_auth && (
            <div className="entry-demo">
              <Sparkles size={18} />
              <div>
                <h3>Explore the synthetic demo</h3>
                <p>Fictional academic records served by the same application API.</p>
              </div>
              <Button className="primary full" onClick={() => auth.demo('demo-alice')}>
                Enter demo as Alice <ArrowRight size={17} />
              </Button>
              <Button className="full" onClick={() => auth.demo('demo-bob')}>
                Enter demo as Bob
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function Onboarding() {
  const auth = useAuth()
  const query = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const profile = await take(api.PUT('/api/v1/me', { body: { display_name: name } }))
      query.setQueryData(['profile', auth.kind], profile)
      navigate('/', { replace: true })
    } catch (problem) {
      setError(problem)
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="standalone">
      <Logo />
      <section className="panel">
        <h1>Set up your workspace</h1>
        <p className="muted">Choose a display name, then add a term or connect academic sources.</p>
        <form onSubmit={submit}>
          <Field label="Display name">
            <input required maxLength={240} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <ErrorNote error={error} />
          <div className="actions">
            <Button type="submit" className="primary" disabled={busy}>
              Create workspace
            </Button>
            <Button onClick={() => void auth.logout()}>Sign out</Button>
          </div>
        </form>
      </section>
    </main>
  )
}

function Session({ capabilities }: { capabilities: Schema['Capabilities'] }) {
  const auth = useAuth()
  const location = useLocation()
  const profile = useQuery({
    queryKey: ['profile', auth.kind],
    queryFn: () => take(api.GET('/api/v1/me')),
    enabled: auth.ready && !!auth.kind,
    retry: false,
  })
  if (!auth.ready)
    return (
      <div className="standalone">
        <Loading />
      </div>
    )
  if (!auth.kind) return <Login capabilities={capabilities} />
  if (profile.error instanceof ApiError && profile.error.code === 'onboarding_required')
    return <Onboarding />
  if (profile.error)
    return (
      <div className="standalone">
        <ErrorNote error={profile.error} retry={() => void profile.refetch()} />
        <Button onClick={() => void auth.logout()}>Sign out</Button>
      </div>
    )
  if (!profile.data)
    return (
      <div className="standalone">
        <Loading />
      </div>
    )
  if (location.pathname === '/auth/callback') return <Navigate to="/" replace />
  return <Shell profile={profile.data} capabilities={capabilities} />
}

export function Entry() {
  const config = useQuery({
    queryKey: ['capabilities'],
    queryFn: () => take(api.GET('/api/v1/capabilities')),
    retry: 1,
    staleTime: 300_000,
  })
  if (!config.data)
    return (
      <div className="standalone">
        <Logo />
        {config.isPending ? (
          <Loading />
        ) : (
          <ErrorNote error={config.error} retry={() => void config.refetch()} />
        )}
      </div>
    )
  return (
    <AuthProvider canDemo={config.data.demo_auth}>
      <Session capabilities={config.data} />
    </AuthProvider>
  )
}
