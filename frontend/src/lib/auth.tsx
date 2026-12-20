import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { createClient } from '@supabase/supabase-js'
import { setBearer } from './api'

const url = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
const supabase =
  url && key
    ? createClient(url, key, {
        auth: { flowType: 'pkce', detectSessionInUrl: false },
      })
    : null
const demoKey = 'nsu.demo.identity'
type DemoIdentity = 'demo-alice' | 'demo-bob'
const validDemo = (value: string | null): value is DemoIdentity =>
  value === 'demo-alice' || value === 'demo-bob'

interface AuthState {
  kind: 'real' | 'demo' | null
  ready: boolean
  error: string
  googleAvailable: boolean
  demo: (identity: DemoIdentity) => void
  google: () => Promise<void>
  logout: () => Promise<void>
}
const Auth = createContext<AuthState | null>(null)

export function AuthProvider({ children, canDemo }: { children: ReactNode; canDemo: boolean }) {
  const cache = useQueryClient()
  const [ready, setReady] = useState(false)
  const [kind, setKind] = useState<AuthState['kind']>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let open = true
    const demo = sessionStorage.getItem(demoKey)
    if (canDemo && validDemo(demo)) {
      setBearer(demo)
      setKind('demo')
      setReady(true)
    } else {
      sessionStorage.removeItem(demoKey)
      if (!supabase) {
        setBearer(null)
        setReady(true)
      }
    }
    if (!supabase) return
    const { data: listener } = supabase.auth.onAuthStateChange((event, session) => {
      if (!open || (canDemo && validDemo(sessionStorage.getItem(demoKey)))) return
      setBearer(session?.access_token || null)
      setKind(session ? 'real' : null)
      setReady(true)
      if (event === 'SIGNED_OUT') cache.clear()
    })
    if (location.pathname === '/auth/callback') {
      const code = new URLSearchParams(location.search).get('code')
      history.replaceState({}, '', '/')
      if (code)
        void supabase.auth.exchangeCodeForSession(code).then(({ error: loginError }) => {
          if (open && loginError) setError('Google sign-in could not complete. Start a new sign-in.')
        })
      else setError('Google sign-in was cancelled or denied.')
    }
    return () => {
      open = false
      listener.subscription.unsubscribe()
    }
  }, [cache, canDemo])

  return (
    <Auth.Provider
      value={{
        kind,
        ready,
        error,
        googleAvailable: !!supabase,
        demo(identity) {
          if (!canDemo) return
          cache.clear()
          sessionStorage.setItem(demoKey, identity)
          setBearer(identity)
          setKind('demo')
          setError('')
        },
        async google() {
          if (!supabase) return
          sessionStorage.removeItem(demoKey)
          const { error: loginError } = await supabase.auth.signInWithOAuth({
            provider: 'google',
            options: { redirectTo: location.origin + '/auth/callback' },
          })
          if (loginError) setError('Google sign-in is unavailable. Check your Supabase configuration.')
        },
        async logout() {
          sessionStorage.removeItem(demoKey)
          if (kind === 'real' && supabase) await supabase.auth.signOut({ scope: 'local' })
          setBearer(null)
          setKind(null)
          cache.clear()
        },
      }}
    >
      {children}
    </Auth.Provider>
  )
}

export function useAuth() {
  const result = useContext(Auth)
  if (!result) throw new Error('Authentication context is missing')
  return result
}
