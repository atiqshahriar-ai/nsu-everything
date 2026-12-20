import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { AlertCircle, ArrowUpRight, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { useJob } from '../lib/jobs'
import type { Schema } from '../lib/api'
import { nameKey } from '../lib/display'

export function Button({ className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...props} className={'button ' + className} />
}
export function ActionLink({
  to,
  children,
  primary = false,
}: {
  to: string
  children: ReactNode
  primary?: boolean
}) {
  return (
    <Link className={'button ' + (primary ? 'primary' : '')} to={to}>
      {children}
    </Link>
  )
}
export function Heading({
  title,
  detail,
  actions,
}: {
  title: string
  detail?: ReactNode
  actions?: ReactNode
}) {
  return (
    <header className="page-heading">
      <div>
        <h1>{title}</h1>
        {detail && <p>{detail}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </header>
  )
}
export function Section({
  title,
  children,
  action,
  className = '',
}: {
  title: string
  children: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <section className={'section ' + className}>
      <header className="section-heading">
        <h2>{title}</h2>
        {action}
      </header>
      {children}
    </section>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
export function ErrorNote({ error, retry }: { error?: unknown; retry?: () => void }) {
  if (!error) return null
  return (
    <div className="error-note" role="alert">
      <AlertCircle size={17} />
      <span>{error instanceof Error ? error.message : String(error)}</span>
      {retry && <Button onClick={retry}>Retry</Button>}
    </div>
  )
}
export function Loading() {
  return (
    <div className="loading" role="status">
      <LoaderCircle className="spin" size={19} /> Loading workspace…
    </div>
  )
}
export function Pill({ children, tone = '' }: { children: ReactNode; tone?: string }) {
  return <span className={'pill ' + tone}>{children}</span>
}
export function Source({ value }: { value: Schema['Provenance'] }) {
  const label =
    value.source === 'mock'
      ? 'Fictional'
      : value.source === 'import'
        ? 'Authorized import'
        : value.provider || nameKey(value.source)
  return (
    <span className="source">
      <Pill tone={value.stale ? 'warn' : ''}>
        {label}
        {value.stale ? ' · stale' : ''}
      </Pill>
      {value.source_url?.startsWith('https://') && (
        <a href={value.source_url} target="_blank" rel="noopener noreferrer">
          Open source <ArrowUpRight size={13} />
        </a>
      )}
    </span>
  )
}
export function JobStatus({ tracker }: { tracker: ReturnType<typeof useJob> }) {
  return (
    <>
      <ErrorNote error={tracker.fault} />
      {tracker.busy && (
        <div className="job-note" role="status">
          <LoaderCircle size={16} className="spin" />{' '}
          {tracker.job?.state === 'queued' ? 'Queued for the worker' : 'Processing'}{' '}
          <Button onClick={tracker.stop}>Stop watching</Button>
        </div>
      )}
      {!tracker.busy && tracker.job?.state === 'succeeded' && (
        <span className="success" role="status">
          Job completed
        </span>
      )}
    </>
  )
}
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}
