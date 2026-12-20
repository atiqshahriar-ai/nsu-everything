import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

const target = process.env.NSU_API_PROXY || 'http://127.0.0.1:5310'
const previewHost = process.env.CODEX_PREVIEW_HOST
const allowedHosts = previewHost ? [previewHost] : []
const proxy = Object.fromEntries(['/api', '/health', '/ready'].map((path) => [path, { target }]))
function isPublicSupabaseKey(key: string) {
  if (key.startsWith('sb_publishable_')) return true
  try {
    const [, payload] = key.split('.')
    return JSON.parse(Buffer.from(payload, 'base64url').toString()).role === 'anon'
  } catch {
    return false
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  if (env.VITE_SUPABASE_PUBLISHABLE_KEY && !isPublicSupabaseKey(env.VITE_SUPABASE_PUBLISHABLE_KEY)) {
    throw new Error('Configure a Supabase publishable key or legacy anon key for the frontend.')
  }
  return {
    plugins: [react()],
    server: { proxy, strictPort: true, allowedHosts },
    preview: { proxy, strictPort: true, allowedHosts },
    test: { environment: 'jsdom', include: ['src/**/*.test.tsx'] },
  }
})
