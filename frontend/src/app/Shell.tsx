import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowDownRight,
  Bell,
  BookOpen,
  CalendarDays,
  ChartNoAxesCombined,
  ChevronsUpDown,
  CircleHelp,
  Clock3,
  GraduationCap,
  LayoutDashboard,
  ListTodo,
  Mail,
  Menu,
  Plug2,
  Search,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { api, take, type Schema } from '../lib/api'
import { dayKey, dayLabel } from '../lib/display'
import { useAuth } from '../lib/auth'
import { Pill } from '../components/ui'

const main = [
  ['/', 'Home', LayoutDashboard],
  ['/courses', 'Courses', BookOpen],
  ['/calendar', 'Calendar', CalendarDays],
  ['/inbox', 'Smart Inbox', Mail],
  ['/progress', 'Grades & Attendance', GraduationCap],
  ['/planner', 'Study Planner', ListTodo],
  ['/analytics', 'Academic Analytics', ChartNoAxesCombined],
  ['/utilities', 'Utilities', Clock3],
] as const
const system = [
  ['/connections', 'Connected Accounts', Plug2],
  ['/settings', 'Settings', Settings2],
] as const
export function Logo() {
  return (
    <span className="brand">
      <span className="brand-mark" aria-hidden="true">
        <GraduationCap size={24} />
      </span>
      <span>
        NSU <strong>Everything</strong>
      </span>
    </span>
  )
}

export function Shell({
  profile,
  capabilities,
}: {
  profile: Schema['Profile']
  capabilities: Schema['Capabilities']
}) {
  const [termId, setTermId] = useState('')
  const [menu, setMenu] = useState(false)
  useEffect(() => {
    if (!menu) return
    function close(event: KeyboardEvent) {
      if (event.key === 'Escape') setMenu(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [menu])
  const auth = useAuth()
  const location = useLocation()
  const page =
    [...main, ...system].find(([url]) =>
      url === '/' ? location.pathname === '/' : location.pathname.startsWith(url),
    )?.[1] || 'Workspace'
  const notifications = useQuery({
    queryKey: ['notification-count'],
    queryFn: () =>
      take(
        api.GET('/api/v1/notifications', {
          params: { query: { unread: true, limit: 100 } },
        }),
      ),
    refetchInterval: 45_000,
  })
  const unread = notifications.data?.items.length || 0

  function group(items: (typeof main)[number][] | (typeof system)[number][]) {
    return items.map(([url, title, Icon]) => (
      <NavLink end={url === '/'} key={url} to={url} onClick={() => setMenu(false)}>
        <Icon size={18} />
        {title}
      </NavLink>
    ))
  }

  return (
    <div className="shell">
      <a className="skip" href="#main-content">
        Skip to content
      </a>
      {menu && (
        <button className="drawer-backdrop" aria-label="Close menu" onClick={() => setMenu(false)} />
      )}
      <aside className={'sidebar ' + (menu ? 'drawer-open' : '')}>
        <Link to="/" className="brand-link" onClick={() => setMenu(false)}>
          <Logo />
        </Link>
        <button
          className="mobile-close icon-button"
          onClick={() => setMenu(false)}
          aria-label="Close navigation"
        >
          <X size={20} />
        </button>
        <nav aria-label="Main navigation">
          <span className="nav-caption">Workspace</span>
          {group([...main])}
          <span className="nav-caption">Preferences</span>
          {group([...system])}
        </nav>
        <div className="sidebar-footer">
          {auth.kind === 'demo' && (
            <div className="demo-tile">
              <Sparkles size={16} />
              <span>Synthetic demo workspace</span>
            </div>
          )}
          <Link to="/settings" className="identity" onClick={() => setMenu(false)}>
            <span className="avatar">{profile.display_name.slice(0, 1).toUpperCase()}</span>
            <span>
              <strong>{profile.display_name}</strong>
              <small>Student workspace</small>
            </span>
            <ChevronsUpDown size={14} />
          </Link>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            onClick={() => setMenu(!menu)}
            aria-expanded={menu}
            aria-label="Open navigation"
          >
            <Menu size={21} />
          </button>
          <div className="breadcrumb">
            <span>Workspace</span>
            <ArrowDownRight size={13} />
            <strong>{page}</strong>
          </div>
          <span className="mobile-brand">NSU Everything</span>
          <div className="top-tools">
            <Link aria-label="Search inbox" className="icon-button" to="/inbox?search=1">
              <Search size={19} />
            </Link>
            <Link
              aria-label={'Notifications' + (unread ? ' (' + unread + ' unread)' : '')}
              className="icon-button bell"
              to="/notifications"
            >
              <Bell size={19} />
              {!!unread && <i />}
            </Link>
            <Link className="icon-button help-tool" aria-label="Help and utilities" to="/utilities">
              <CircleHelp size={18} />
            </Link>
          </div>
        </header>
        <main id="main-content" tabIndex={-1}>
          <Outlet context={{ profile, capabilities, termId, setTermId }} />
        </main>
        <footer className="workspace-footer">
          <span>{dayLabel(dayKey(), 'long')}</span>
          <span>Dhaka academic calendar {auth.kind === 'demo' && <Pill>Demo</Pill>}</span>
        </footer>
      </div>
      <nav aria-label="Mobile navigation" className="bottom-nav">
        {main.slice(0, 4).map(([url, title, Icon]) => (
          <NavLink end={url === '/'} key={url} to={url}>
            <Icon size={19} />
            {title === 'Smart Inbox' ? 'Inbox' : title}
          </NavLink>
        ))}
        <button type="button" aria-expanded={menu} onClick={() => setMenu(!menu)}>
          <Menu size={19} />
          More
        </button>
      </nav>
    </div>
  )
}
