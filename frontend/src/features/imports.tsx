import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, FileCheck, FileUp } from 'lucide-react'
import { Button, ErrorNote, Field, Pill, Section } from '../components/ui'
import { api, take, type Schema } from '../lib/api'
import { useCourses, useSave, useTerms } from '../lib/data'
import { nameKey } from '../lib/display'

type Format = Schema['PreviewInput']['format']
const groupKey = (row: Schema['PreviewRow']) => row.course_code + '\n' + row.term

export function AssistedImport() {
  const [format, setFormat] = useState<Format>('json')
  const [input, setInput] = useState('')
  const [preview, setPreview] = useState<Schema['ImportPreview']>()
  const [mappings, setMappings] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [offset, setOffset] = useState(0)
  const [stale, setStale] = useState(false)
  const save = useSave()
  const courses = useCourses()
  const terms = useTerms()
  const connections = useQuery({
    queryKey: ['connections'],
    queryFn: () => take(api.GET('/api/v1/connections')),
  })
  const rds3 = connections.data?.find((connection) => connection.provider === 'rds3')
  const canImport = !!rds3 && rds3.state !== 'disconnected'
  const unresolved = new Map(
    preview?.rows
      .filter((row) => row.state === 'mapping_required' && row.course_code && row.term)
      .map((row) => [groupKey(row), row]) || [],
  )
  async function fileChanged(file?: File) {
    if (!file) return
    setError('')
    if (file.size > 520000 || !/\.(csv|json)$/i.test(file.name)) {
      setError('Choose a UTF-8 CSV or JSON file under 520 KB.')
      return
    }
    try {
      const text = await file.text()
      setInput(text)
      setFormat(file.name.toLowerCase().endsWith('.csv') ? 'csv' : 'json')
      setPreview(undefined)
      setMappings({})
      setOffset(0)
    } catch {
      setError('This file could not be read.')
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const choices = Object.entries(mappings)
      .filter(([, course]) => course)
      .map(([group, course_id]) => {
        const [source_code, source_term] = group.split('\n')
        return { source_code, source_term, course_id }
      })
    void save.run(
      () =>
        take(
          api.POST('/api/v1/connections/rds3/import-previews', {
            body: { format, content: input, mappings: choices },
          }),
        ),
      'Preview ready',
      (value) => {
        setPreview(value)
        setStale(false)
        setOffset(0)
      },
    )
  }
  return (
    <div id="import">
      <Section title="Assisted RDS3 import" className="panel" action={<FileUp size={19} />}>
        <p className="muted">
          Use a permitted export, check the matched course and term, then confirm the import.
        </p>
        <div className="actions">
          <a href="/templates/authorized-example.csv" download className="button">
            <Download size={15} /> CSV template
          </a>
          <a href="/templates/authorized-example.json" download className="button">
            <Download size={15} /> JSON template
          </a>
          {!canImport && connections.data && (
            <Button
              onClick={() =>
                void save.run(
                  () =>
                    take(
                      api.PUT('/api/v1/connections/{provider}', {
                        params: { path: { provider: 'rds3' } },
                        body: { mode: 'import' },
                      }),
                    ),
                  'Assisted import enabled',
                )
              }
            >
              Enable assisted import
            </Button>
          )}
        </div>
        <form className="stack" onSubmit={submit}>
          <div className="form-grid">
            <Field label="CSV or JSON file">
              <input
                type="file"
                accept=".csv,.json,text/csv,application/json"
                onChange={(e) => void fileChanged(e.target.files?.[0])}
              />
            </Field>
            <Field label="Import format">
              <select
                value={format}
                onChange={(e) => {
                  setFormat(e.target.value as Format)
                  setPreview(undefined)
                }}
              >
                <option value="json">JSON</option>
                <option value="csv">CSV</option>
              </select>
            </Field>
          </div>
          <Field label="Or paste authorized records">
            <textarea
              rows={5}
              value={input}
              maxLength={520000}
              onChange={(e) => {
                setInput(e.target.value)
                setPreview(undefined)
                setMappings({})
              }}
              required
            />
          </Field>
          {[...unresolved].map(([key, row]) => (
            <Field key={key} label={'Map ' + row.course_code + ' · ' + row.term}>
              <select
                value={mappings[key] || ''}
                onChange={(e) => {
                  setMappings({ ...mappings, [key]: e.target.value })
                  setStale(true)
                }}
              >
                <option value="">Choose an owned course and semester</option>
                {courses.data?.items.map((course) => (
                  <option key={course.id} value={course.id}>
                    {course.code} · {course.title} ·{' '}
                    {terms.data?.items.find((term) => term.id === course.term_id)?.label}
                  </option>
                ))}
              </select>
            </Field>
          ))}
          <Button type="submit" disabled={save.busy}>
            <FileCheck size={16} /> {unresolved.size ? 'Validate mappings' : 'Preview records'}
          </Button>
        </form>
        {preview && (
          <div className="stack">
            <div className="section-heading">
              <h3>Import report</h3>
              <Pill tone={preview.payload ? 'good' : 'warn'}>{preview.rows.length} rows</Pill>
            </div>
            <div className="responsive-table">
              <table>
                <thead>
                  <tr>
                    <th>Row / type</th>
                    <th>Source record</th>
                    <th>Target course and term</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.slice(offset, offset + 20).map((row) => (
                    <tr key={row.row}>
                      <td data-label="Row">
                        {row.row} · {row.kind}
                      </td>
                      <td data-label="Source">
                        {row.external_id || 'Unavailable'}
                        <small>
                          {row.course_code} {row.term}
                        </small>
                      </td>
                      <td data-label="Target">
                        {row.target || (row.kind === 'overviews' ? 'Term overview' : 'Mapping required')}
                      </td>
                      <td data-label="Status">
                        <Pill
                          tone={row.state === 'ready' || row.state === 'duplicate' ? 'good' : 'warn'}
                        >
                          {nameKey(row.state)}
                        </Pill>
                        {row.errors?.map((error) => (
                          <small key={error}>{nameKey(error)}</small>
                        ))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {preview.rows.length > 20 && (
              <div className="actions">
                <Button onClick={() => setOffset(offset - 20)} disabled={!offset}>
                  Previous rows
                </Button>
                <Button
                  disabled={offset + 20 >= preview.rows.length}
                  onClick={() => setOffset(offset + 20)}
                >
                  Next rows
                </Button>
              </div>
            )}
            {preview.payload && !stale && (
              <form
                className="stack"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (preview.payload)
                    void save.run(
                      () =>
                        take(api.POST('/api/v1/connections/rds3/imports', { body: preview.payload! })),
                      'Authorized records imported',
                      () => setPreview(undefined),
                    )
                }}
              >
                <label className="check">
                  <input type="checkbox" required /> I have permission and verified every canonical
                  course and semester mapping
                </label>
                <Button className="primary" type="submit" disabled={save.busy || !canImport}>
                  Import records
                </Button>
              </form>
            )}
          </div>
        )}
        <ErrorNote error={error || save.error || connections.error} />
        {save.notice && (
          <span className="success" role="status">
            {save.notice}
          </span>
        )}
      </Section>
    </div>
  )
}
