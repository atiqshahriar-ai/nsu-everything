import '@fontsource-variable/manrope'
import '@fontsource-variable/newsreader'
import './styles/theme.css'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Entry } from './app/Entry'
import { Dashboard, Courses, CourseWorkspace } from './features/courses'
import { Connections, ProviderCallback, Settings, Notifications } from './features/settings'
import { Inbox } from './features/inbox'
import { Calendar } from './features/calendar'
import { Progress, Policies, Utilities, Analytics } from './features/academic'
import { Planner } from './features/planner'

document.documentElement.dataset.theme = localStorage.getItem('nsu.theme')?.toLowerCase() || 'terracotta'

const cache = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 20_000, retry: 1, refetchOnWindowFocus: false },
  },
})
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <Routes>
        <Route element={<Entry />}>
          <Route index element={<Dashboard />} />
          <Route path="/courses" element={<Courses />} />
          <Route path="/courses/:id" element={<CourseWorkspace />} />
          <Route path="/courses/:id/policy" element={<Policies />} />
          <Route path="/calendar" element={<Calendar />} />
          <Route path="/inbox" element={<Inbox />} />
          <Route path="/inbox/:id" element={<Inbox />} />
          <Route path="/progress" element={<Progress />} />
          <Route path="/planner" element={<Planner />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/utilities" element={<Utilities />} />
          <Route path="/connections" element={<Connections />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/integrations/callback" element={<ProviderCallback />} />
          <Route path="/auth/callback" element={<Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
