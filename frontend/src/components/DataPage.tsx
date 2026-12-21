import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api, type Activity, type ApiError } from '../lib/api'
import { activityText, activityTone, dayTime, pad2 } from '../lib/format'
import { EASE_OUT } from '../lib/motion'
import { useIncident } from '../state/incident'
import { Icon } from './brand'
import { Button, Skeleton } from './ui'

export interface Column<T> {
  key: string
  label: string
  align?: 'right'
  className?: string
  render: (row: T) => ReactNode
}

interface Props<T> {
  eyebrow: string
  title: string
  columns: Column<T>[]
  rows: T[] | null
  error: ApiError | null
  onRetry: () => void
  rowKey: (row: T) => string | number
  highlight?: (row: T) => boolean
  empty: string
  summary?: ReactNode
}

export function DataPage<T>({ eyebrow, title, columns, rows, error, onRetry, rowKey, highlight, empty, summary }: Props<T>) {
  const { incident, setSheetOpen } = useIncident()
  const reduce = useReducedMotion()

  return (
    <main className="grid w-full flex-1 grid-cols-1 items-start gap-gutter-xl px-page-margin-mobile py-gutter-xl md:px-page-margin lg:grid-cols-12">
      <section className="flex min-w-0 flex-col gap-gutter-md lg:col-span-8">
        <motion.div
          className="flex flex-wrap items-end justify-between gap-gutter-md"
          initial={reduce ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: EASE_OUT }}
        >
          <div>
            <p className="text-label-sm uppercase tracking-wider text-on-surface-muted">{eyebrow}</p>
            <h1 className="mt-1 text-headline-lg-mobile md:text-headline-lg">{title}</h1>
          </div>
          {incident && (
            <Link
              to="/incidents"
              onClick={() => setSheetOpen(true)}
              className="pressable inline-flex items-center gap-1.5 rounded-full bg-primary px-5 py-2.5 text-label-md text-on-primary hover:bg-[#2a2a27]"
            >
              Review incident {pad2(incident.id)} <Icon name="arrow" className="h-3.5 w-3.5" />
            </Link>
          )}
        </motion.div>

        {summary}

        <div className="w-full overflow-x-auto rounded-lg border border-outline-strong bg-surface-elevated">
          {error ? (
            <div className="flex flex-col items-start gap-2 p-gutter-lg">
              <p className="text-title-md text-error">Couldn’t load {title.toLowerCase()}</p>
              <p className="text-body-sm text-on-surface-muted">{error.message}</p>
              <Button variant="secondary" className="px-4 py-2 text-label-md" onClick={onRetry}><Icon name="refresh" /> Retry</Button>
            </div>
          ) : (
            <table className="w-full min-w-[620px] border-collapse text-left">
              <thead>
                <tr className="border-b border-outline bg-surface-container-low">
                  {columns.map((c) => (
                    <th key={c.key} scope="col" className={`px-gutter-md py-3 text-label-md text-on-surface-muted ${c.align === 'right' ? 'text-right' : ''}`}>{c.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="tabular divide-y divide-outline text-body-md">
                {!rows &&
                  [0, 1, 2, 3, 4].map((i) => (
                    <tr key={i}>
                      {columns.map((c) => (
                        <td key={c.key} className="px-gutter-md py-3.5"><Skeleton className="h-3.5 w-full max-w-[120px]" /></td>
                      ))}
                    </tr>
                  ))}
                {rows?.length === 0 && (
                  <tr><td colSpan={columns.length} className="px-gutter-md py-gutter-lg text-body-md text-on-surface-muted">{empty}</td></tr>
                )}
                {rows?.map((r, i) => {
                  const hot = highlight?.(r)
                  return (
                    <motion.tr
                      key={rowKey(r)}
                      initial={reduce ? false : { opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: Math.min(i, 12) * 0.035, duration: 0.3, ease: EASE_OUT }}
                      className={`transition-colors duration-150 hover:bg-surface-container-low ${hot ? 'bg-accent-soft/60' : ''}`}
                    >
                      {columns.map((c) => (
                        <td key={c.key} className={`px-gutter-md py-3 align-top ${c.align === 'right' ? 'text-right' : ''} ${c.className ?? ''}`}>{c.render(r)}</td>
                      ))}
                    </motion.tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      </section>

      <ActivityAside />
    </main>
  )
}

function ActivityAside() {
  const { incident } = useIncident()
  const [items, setItems] = useState<Activity[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const reduce = useReducedMotion()

  useEffect(() => {
    let live = true
    api.activity({ limit: 12 }).then((a) => live && setItems(a)).catch((e: ApiError) => live && setError(e.message))
    return () => {
      live = false
    }
  }, [incident?.version, incident?.status])

  const dot = { success: 'bg-success', warning: 'bg-warning', neutral: 'bg-outline-strong', error: 'bg-error' }

  return (
    <motion.aside
      className="flex flex-col gap-gutter-md lg:sticky lg:top-gutter-lg lg:col-span-4"
      initial={reduce ? false : { opacity: 0, x: 12 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.45, ease: EASE_OUT, delay: 0.1 }}
    >
      <div className="flex items-center justify-between">
        <h2 className="text-headline-sm">Activity</h2>
        <span className="text-label-sm uppercase text-on-surface-muted">Live from API</span>
      </div>
      <div className="rounded-lg border border-outline-strong bg-surface-elevated p-gutter-md">
        {error && <p className="text-body-sm text-error">{error}</p>}
        {!items && !error && (
          <div className="flex flex-col gap-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-9" />)}</div>
        )}
        {items && items.length === 0 && <p className="text-body-sm text-on-surface-muted">Nothing has happened yet. Simulate an incident to start.</p>}
        {items && items.length > 0 && (
          <ol className="flex flex-col">
            {items.map((a, i) => (
              <li key={a.id} className="relative flex gap-3 pb-3 last:pb-0">
                {i < items.length - 1 && <span className="absolute top-3 left-[3.5px] h-full w-px bg-outline" aria-hidden="true" />}
                <span className={`relative mt-1.5 h-2 w-2 shrink-0 rounded-full ${dot[activityTone(a)]}`} aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-body-sm">{activityText(a)}</p>
                  <p className="text-body-sm text-on-surface-muted">{a.actor} · {dayTime(a.created_at)}</p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </motion.aside>
  )
}
