import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError, type Activity, type Incident, type Recommendation } from '../lib/api'
import { activityText, CHANNEL_LABEL, dayTime, delayLine, eur, LANG_LABEL, pad2, SOURCE_LABEL, time, typeLabel } from '../lib/format'
import { useLockBody, useMediaQuery } from '../lib/hooks'
import { EASE_DRAWER, EASE_OUT, SHEET_SPRING, SNAP_SPRING } from '../lib/motion'
import { affectedStops, lateAfter, recBadge, recCaveat, recEffect, recLabel, recUnit, sortedOptions, topOption } from '../lib/recovery'
import { useIncident } from '../state/incident'
import { AnimatedNumber } from './AnimatedNumber'
import { Icon } from './brand'
import { ProcessingSteps, type Step } from './ProcessingSteps'
import { Badge, Button, Spinner } from './ui'

type Tab = 'options' | 'shipments' | 'messages' | 'activity'
type Confirm = null | 'approve' | 'reject'
type Run = null | { kind: 'approve' | 'reject'; phase: number; error?: ApiError; done?: boolean }

const DECIDER = 'dispatcher.demo'
// Option rows stagger in once per incident; switching tabs back is frequent and should be instant.
const staggered = new Set<string>()
const REJECT_REASONS = ['Customer prefers to wait', 'Handling by phone', 'Plan needs changes']

export function DecisionSheet() {
  const { incident, sheetOpen, setSheetOpen, refresh, markEvent, vehicleById, sendEstimate, setSimulateOpen } = useIncident()
  const desktop = useMediaQuery('(min-width: 768px)')
  const reduce = useReducedMotion()
  const [tab, setTab] = useState<Tab>('options')
  const [selected, setSelected] = useState<number | null>(null)
  const [confirm, setConfirm] = useState<Confirm>(null)
  const [reason, setReason] = useState(REJECT_REASONS[0])
  const [run, setRun] = useState<Run>(null)
  const closeRef = useRef<HTMLButtonElement>(null)
  useLockBody(sheetOpen)

  const options = useMemo(() => (incident ? sortedOptions(incident) : []), [incident])
  const top = incident ? topOption(incident) : undefined
  const decided = incident?.status === 'approved' || incident?.status === 'rejected'
  const chosen = options.find((o) => o.id === selected) ?? top

  // New incident → reset local state.
  useEffect(() => {
    setSelected(top?.id ?? null)
    setConfirm(null)
    setRun(null)
    setTab('options')
    // Keyed on created_at too: a demo reset reuses ids.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incident?.id, incident?.created_at])

  useEffect(() => {
    if (!sheetOpen) return
    const id = window.setTimeout(() => closeRef.current?.focus(), 80)
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      if (confirm) setConfirm(null)
      else if (!run || run.done || run.error) setSheetOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.clearTimeout(id)
      window.removeEventListener('keydown', onKey)
    }
  }, [sheetOpen, confirm, run, setSheetOpen])

  async function approve() {
    if (!incident || !chosen) return
    setConfirm(null)
    setRun({ kind: 'approve', phase: 0 })
    try {
      await wait(reduce ? 0 : 450)
      setRun({ kind: 'approve', phase: 1 })
      await api.approve(incident.id, { decided_by: DECIDER, recommendation_id: chosen.id, expected_version: incident.version })
      setRun({ kind: 'approve', phase: 2 })
      await api.dispatch(incident.id)
      setRun({ kind: 'approve', phase: 3 })
      await refresh()
      setRun({ kind: 'approve', phase: 4, done: true })
      markEvent('approved')
    } catch (e) {
      setRun((r) => ({ kind: 'approve', phase: r?.phase ?? 0, error: e as ApiError }))
    }
  }

  async function reject() {
    if (!incident) return
    setConfirm(null)
    setRun({ kind: 'reject', phase: 0 })
    try {
      await api.reject(incident.id, { decided_by: DECIDER, reason })
      setRun({ kind: 'reject', phase: 1 })
      await refresh()
      setRun({ kind: 'reject', phase: 2, done: true })
      markEvent('rejected')
    } catch (e) {
      setRun({ kind: 'reject', phase: 0, error: e as ApiError })
    }
  }

  const sheetMotion = reduce
    ? { initial: { opacity: 0 }, animate: { opacity: 1 }, exit: { opacity: 0 } }
    : desktop
      ? { initial: { x: '100%' }, animate: { x: 0 }, exit: { x: '100%', transition: { duration: 0.24, ease: EASE_DRAWER } } }
      : { initial: { y: '100%' }, animate: { y: 0 }, exit: { y: '100%', transition: { duration: 0.24, ease: EASE_DRAWER } } }

  const busy = Boolean(run && !run.done && !run.error)

  return (
    <AnimatePresence>
      {sheetOpen && incident && (
        <motion.div
          key="backdrop"
          className="fixed inset-0 z-40 flex justify-end bg-primary/25"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.2 } }}
          transition={{ duration: 0.22, ease: EASE_OUT }}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) setSheetOpen(false)
          }}
        >
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-labelledby="sheet-title"
            {...sheetMotion}
            transition={SHEET_SPRING}
            className="flex h-full w-full flex-col overflow-hidden border-outline-strong bg-surface shadow-[-24px_0_60px_-30px_rgb(16_16_14/0.45)] md:max-w-[500px] md:border-l"
          >
            <header className="flex items-center justify-between gap-gutter-md border-b border-outline bg-surface-elevated px-page-margin-mobile py-3.5 md:px-gutter-lg md:py-gutter-md">
              <div className="min-w-0">
                <p className={`text-label-sm uppercase ${incident.status === 'approved' ? 'text-success' : 'text-warning'}`}>
                  {pad2(incident.id)} / {typeLabel(incident.incident_type)} · Demo
                </p>
                <h2 id="sheet-title" className="text-headline-sm md:text-headline-md">
                  {incident.status === 'approved' ? 'Recovery dispatched' : incident.status === 'rejected' ? 'Recovery held' : 'Review options'}
                </h2>
              </div>
              <button
                ref={closeRef}
                type="button"
                aria-label="Close decision sheet"
                disabled={busy}
                onClick={() => setSheetOpen(false)}
                className="pressable grid h-9 w-9 shrink-0 place-items-center rounded-full border border-outline-strong bg-surface-container-low hover:bg-surface-container-high disabled:opacity-40"
              >
                <Icon name="close" />
              </button>
            </header>

            <div className="flex flex-1 flex-col gap-gutter-lg overflow-y-auto overscroll-contain px-page-margin-mobile py-gutter-md md:px-gutter-lg [&>*]:shrink-0">
              <DriverCard incident={incident} />

              {incident.status === 'needs_clarification' && <ClarifyBox incident={incident} onSend={sendEstimate} />}

              <AnimatePresence initial={false}>
                {run && (
                  <motion.section
                    key="run"
                    initial={reduce ? { opacity: 0 } : { opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.3, ease: EASE_OUT }}
                    className="overflow-hidden"
                  >
                    <RunPanel run={run} incident={incident} rec={chosen} unit={chosen ? recUnit(chosen, vehicleById) : ''} onRetry={run.kind === 'approve' ? approve : reject} onDismiss={() => { setRun(null); void refresh() }} />
                  </motion.section>
                )}
              </AnimatePresence>

              <Tabs incident={incident} tab={tab} setTab={setTab} options={options} />

              <AnimatePresence mode="wait" initial={false}>
                <motion.div
                  key={tab}
                  initial={reduce ? { opacity: 0 } : { opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, transition: { duration: 0.1 } }}
                  transition={{ duration: 0.2, ease: EASE_OUT }}
                >
                  {tab === 'options' && (
                    <OptionsPanel incident={incident} options={options} selected={chosen?.id ?? null} onSelect={setSelected} locked={decided || busy} />
                  )}
                  {tab === 'shipments' && <ShipmentsPanel incident={incident} rec={chosen} onNavigate={() => setSheetOpen(false)} />}
                  {tab === 'messages' && <MessagesPanel incident={incident} rec={chosen} />}
                  {tab === 'activity' && <ActivityPanel incident={incident} />}
                </motion.div>
              </AnimatePresence>
            </div>

            <footer className="border-t border-outline bg-surface-elevated px-page-margin-mobile py-3 md:px-gutter-lg md:py-gutter-md">
              <AnimatePresence mode="popLayout" initial={false}>
                {confirm ? (
                  <motion.div
                    key="confirm"
                    initial={reduce ? { opacity: 0 } : { opacity: 0, y: 16 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: 8, transition: { duration: 0.12 } }}
                    transition={SNAP_SPRING}
                    className="flex flex-col gap-gutter-sm"
                  >
                    {confirm === 'approve' && chosen ? (
                      <>
                        <p className="text-title-md">Confirm dispatch approval</p>
                        <p className="text-body-sm text-on-surface-muted">{approveSummary(incident, chosen, recUnit(chosen, vehicleById))}</p>
                      </>
                    ) : (
                      <>
                        <p className="text-title-md">Reject all options?</p>
                        <p className="text-body-sm text-on-surface-muted">The incident stays logged; no vehicle is reserved and no customer is messaged.</p>
                        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Reason">
                          {REJECT_REASONS.map((r) => (
                            <button
                              key={r}
                              type="button"
                              role="radio"
                              aria-checked={reason === r}
                              onClick={() => setReason(r)}
                              className={`pressable rounded-full border px-3 py-1 text-label-md ${reason === r ? 'border-primary bg-primary text-on-primary' : 'border-outline-strong bg-surface-elevated hover:bg-surface-container-high'}`}
                            >
                              {r}
                            </button>
                          ))}
                        </div>
                      </>
                    )}
                    <div className="flex items-center gap-gutter-sm pt-1">
                      <Button variant="secondary" className="px-5 py-2.5" onClick={() => setConfirm(null)}>Back</Button>
                      <Button className="flex-1 px-5 py-2.5" onClick={confirm === 'approve' ? approve : reject} autoFocus>
                        {confirm === 'approve' ? 'Confirm & dispatch' : 'Confirm rejection'}
                      </Button>
                    </div>
                  </motion.div>
                ) : decided || (run?.done ?? false) ? (
                  <motion.div key="after" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex items-center gap-gutter-sm">
                    <Button variant="secondary" className="px-5 py-2.5" onClick={() => setSheetOpen(false)}>Close</Button>
                    <Button className="flex-1 px-5 py-2.5" onClick={() => { setSheetOpen(false); setSimulateOpen(true) }}>
                      Simulate another incident
                    </Button>
                  </motion.div>
                ) : (
                  <motion.div key="actions" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex items-center gap-gutter-sm">
                    <Button variant="secondary" className="px-5 py-2.5" disabled={busy || incident.status === 'needs_clarification'} onClick={() => setConfirm('reject')}>
                      Reject
                    </Button>
                    <Button className="flex-1 px-5 py-2.5" disabled={busy || !chosen || !chosen.feasible || incident.status !== 'awaiting_approval'} onClick={() => setConfirm('approve')}>
                      {busy ? <Spinner /> : null}
                      {incident.status === 'needs_clarification'
                        ? 'Waiting for estimate'
                        : chosen
                          ? `Approve ${recLabel(chosen, vehicleById)}`
                          : 'No recovery needed'}
                    </Button>
                  </motion.div>
                )}
              </AnimatePresence>
            </footer>
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

const wait = (ms: number) => new Promise((r) => window.setTimeout(r, ms))

function approveSummary(inc: Incident, rec: Recommendation, unit: string): string {
  const customers = new Set(rec.customer_drafts.map((d) => d.customer)).size
  const msg = customers ? `, and queues simulated notifications for ${customers} customer${customers > 1 ? 's' : ''}` : ''
  if (rec.action_type === 'reassign_shipment') return `This reserves ${unit} (${eur(rec.estimated_cost_eur)}), moves ${rec.shipment_ids.length} shipment${rec.shipment_ids.length > 1 ? 's' : ''}${msg}.`
  if (rec.action_type === 'reschedule_appointments') return `This requests new dock slots (${eur(rec.estimated_cost_eur)})${msg}. Customers may decline.`
  return `This keeps ${inc.registration} on its route (${eur(rec.estimated_cost_eur)} in penalties)${msg}.`
}

function DriverCard({ incident }: { incident: Incident }) {
  const exposure = incident.impact?.summary.estimated_penalties_eur ?? 0
  return (
    <section className="flex flex-col gap-gutter-sm rounded-lg border border-outline bg-surface-elevated p-gutter-md">
      <div className="flex items-center justify-between gap-gutter-sm">
        <span className="text-label-md text-on-surface-muted">
          Driver message · {incident.driver_name} · {incident.registration}
        </span>
        <Badge tone={incident.delay_minutes == null ? 'warning' : 'neutral'} className="tabular">{delayLine(incident)}</Badge>
      </div>
      <p className="text-pretty text-body-md">“{incident.driver_message}”</p>
      {incident.language !== 'en' && incident.summary && (
        <p className="text-body-sm text-on-surface-muted">
          <span className="text-on-surface">AI summary ({LANG_LABEL[incident.language] ?? incident.language} → English):</span> {incident.summary}
        </p>
      )}
      <div className="flex items-center justify-between border-t border-outline pt-gutter-sm">
        <span className="text-body-sm text-on-surface-muted">
          Estimated exposure <span className="text-on-surface-muted">· {SOURCE_LABEL[incident.extraction_source] ?? incident.extraction_source}</span>
        </span>
        <AnimatedNumber value={exposure} format={(n) => eur(n)} className="text-title-md" />
      </div>
    </section>
  )
}

function ClarifyBox({ incident, onSend }: { incident: Incident; onSend: (m: number) => Promise<Incident> }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const minutes = Number(value)
  const valid = Number.isInteger(minutes) && minutes >= 15 && minutes <= 720

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!valid) {
      setError('Enter a whole number of minutes between 15 and 720.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSend(minutes)
    } catch (err) {
      setError((err as ApiError).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-gutter-sm rounded-lg border border-warning/40 bg-warning-soft p-gutter-md">
      <div className="flex items-center gap-2">
        <Icon name="hourglass" className="text-warning" />
        <p className="text-title-md">Awaiting delay estimate</p>
      </div>
      <p className="text-body-sm text-on-surface-muted">
        {incident.clarification_question
          ? <>FreightDesk asked the driver: <span className="text-on-surface">“{incident.clarification_question}”</span> Approval stays locked until a delay arrives — enter one from the carrier desk to continue.</>
          : 'Approval stays unavailable until an estimated delay arrives from the driver or carrier desk.'}
      </p>
      <div className="flex items-center gap-gutter-sm pt-1">
        <label className="sr-only" htmlFor="estimate">Delay in minutes</label>
        <input
          id="estimate"
          type="number"
          inputMode="numeric"
          min={15}
          max={720}
          step={5}
          value={value}
          onChange={(e) => { setValue(e.target.value); setError(null) }}
          placeholder="Minutes, e.g. 180"
          disabled={busy}
          aria-invalid={Boolean(error)}
          className="min-w-0 flex-1 rounded-md border border-outline-strong bg-surface-elevated px-3 py-2 text-body-md outline-none transition-colors focus:border-primary"
        />
        <Button type="submit" className="px-4 py-2 text-label-md" disabled={busy}>
          {busy ? <><Spinner /> Re-forecasting</> : 'Save estimate'}
        </Button>
      </div>
      {error && <p role="alert" className="text-body-sm text-error">{error}</p>}
    </form>
  )
}

function Tabs({ incident, tab, setTab, options }: { incident: Incident; tab: Tab; setTab: (t: Tab) => void; options: Recommendation[] }) {
  const stops = affectedStops(incident).length
  const msgs = incident.notifications.length
  const items: { id: Tab; label: string }[] = [
    { id: 'options', label: `Options (${options.filter((o) => o.feasible).length})` },
    { id: 'shipments', label: `Shipments (${stops})` },
    { id: 'messages', label: msgs ? `Messages (${msgs})` : 'Messages' },
    { id: 'activity', label: 'Activity' },
  ]
  return (
    <LayoutGroup id="sheet-tabs">
      <div role="tablist" aria-label="Incident detail" className="no-scrollbar -mb-gutter-sm flex items-center gap-gutter-md overflow-x-auto border-b border-outline">
        {items.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`relative shrink-0 pb-2 text-label-md transition-colors duration-150 ${tab === t.id ? 'text-on-surface' : 'text-on-surface-muted hover:text-on-surface'}`}
          >
            {t.label}
            {tab === t.id && <motion.span layoutId="tab-underline" className="absolute inset-x-0 -bottom-px h-0.5 bg-accent" transition={{ type: 'spring', duration: 0.35, bounce: 0.12 }} />}
          </button>
        ))}
      </div>
    </LayoutGroup>
  )
}

function OptionsPanel({ incident, options, selected, onSelect, locked }: { incident: Incident; options: Recommendation[]; selected: number | null; onSelect: (id: number) => void; locked: boolean }) {
  const { vehicleById } = useIncident()
  const reduce = useReducedMotion()
  const feasible = options.filter((o) => o.feasible)
  const infeasible = options.filter((o) => !o.feasible)
  const [showAll, setShowAll] = useState(false)
  const topId = feasible[0]?.id
  const staggerKey = `${incident.id}-${incident.created_at}`
  const [stagger] = useState(() => !staggered.has(staggerKey))
  useEffect(() => {
    staggered.add(staggerKey)
  }, [staggerKey])

  if (incident.status === 'needs_clarification') {
    return <p className="text-body-sm text-on-surface-muted">Options are calculated as soon as a delay estimate is known.</p>
  }
  if (!options.length) {
    return (
      <div className="rounded-lg border border-outline bg-surface-elevated p-gutter-md">
        <p className="text-title-md">No recovery needed</p>
        <p className="text-body-sm text-on-surface-muted">The forecast shows every stop still inside its window, so the schedule absorbs this delay.</p>
      </div>
    )
  }

  const row = (o: Recommendation, i: number) => {
    const isSel = o.id === selected
    const badge = recBadge(o, o.id === topId)
    const caveat = recCaveat(o)
    const dim = locked && o.status !== 'selected' && incident.status === 'approved'
    return (
      <motion.button
        key={o.id}
        type="button"
        role="radio"
        aria-checked={isSel}
        disabled={locked || !o.feasible}
        onClick={() => onSelect(o.id)}
        initial={reduce || !stagger ? false : { opacity: 0, y: 8 }}
        animate={{ opacity: dim ? 0.5 : 1, y: 0 }}
        transition={{ delay: 0.05 * i, duration: 0.3, ease: EASE_OUT }}
        className={`pressable relative flex w-full flex-col gap-1 rounded-lg bg-surface-elevated p-gutter-md text-left disabled:cursor-default ${
          isSel ? 'border-2 border-primary' : 'border border-outline-strong m-px enabled:hover:border-primary/70'
        } ${!o.feasible ? 'opacity-70' : ''}`}
      >
        <span className="flex w-full items-center justify-between gap-2">
          <span className="tabular text-title-md">{recLabel(o, vehicleById)}</span>
          {o.status === 'selected' ? <Badge tone="success"><Icon name="check" className="h-3 w-3" /> Dispatched</Badge> : <Badge tone={badge.tone}>{badge.text}</Badge>}
        </span>
        <span className="text-body-sm">{recEffect(o, incident)}</span>
        {caveat && <span className={`text-body-sm ${caveat.warn ? 'text-warning' : 'text-on-surface-muted'}`}>{caveat.text}</span>}
      </motion.button>
    )
  }

  return (
    <div className="flex flex-col gap-gutter-sm" role="radiogroup" aria-label="Recovery options">
      <p className="text-body-sm text-on-surface-muted">
        {locked && incident.status === 'approved' ? 'The selected plan is live. Other options are kept for the record.' : 'Select a dispatch action. Lateness figures are model estimates, not promises.'}
      </p>
      {feasible.map(row)}
      {infeasible.length > 0 && (
        <>
          <button type="button" onClick={() => setShowAll((v) => !v)} className="self-start text-label-md text-on-surface-muted underline decoration-outline-strong underline-offset-4 hover:text-on-surface">
            {showAll ? 'Hide' : 'Show'} {infeasible.length} option{infeasible.length > 1 ? 's' : ''} ruled out
          </button>
          <AnimatePresence initial={false}>
            {showAll && (
              <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.25, ease: EASE_OUT }} className="flex flex-col gap-gutter-sm overflow-hidden">
                {infeasible.map((o, i) => row(o, i))}
              </motion.div>
            )}
          </AnimatePresence>
        </>
      )}
    </div>
  )
}

function ShipmentsPanel({ incident, rec, onNavigate }: { incident: Incident; rec?: Recommendation; onNavigate: () => void }) {
  const stops = affectedStops(incident)
  const after = lateAfter(rec)
  if (!stops.length) return <p className="text-body-sm text-on-surface-muted">No shipments are late in the current forecast.</p>
  return (
    <div className="flex flex-col gap-gutter-sm">
      <div className="overflow-hidden rounded-lg border border-outline bg-surface-elevated">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-outline bg-surface-container-low">
              <th className="px-3 py-2 text-label-md text-on-surface-muted">Shipment</th>
              <th className="px-3 py-2 text-label-md text-on-surface-muted">Customer</th>
              <th className="px-3 py-2 text-right text-label-md text-on-surface-muted">Late now → plan</th>
            </tr>
          </thead>
          <tbody className="tabular divide-y divide-outline text-body-sm">
            {stops.map((s) => {
              const a = after.get(s.appointment_id)
              return (
                <tr key={s.appointment_id}>
                  <td className="px-3 py-2.5 font-semibold">
                    {s.shipment_reference}
                    <span className="block font-normal text-on-surface-muted">{s.kind} · {s.location_name} · {time(s.scheduled_at)}</span>
                  </td>
                  <td className="px-3 py-2.5">{s.customer_name}</td>
                  <td className={`px-3 py-2.5 text-right ${a === 0 ? 'text-success' : 'text-warning'}`}>
                    {s.late_minutes} → {a ?? s.late_minutes} min
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {incident.impact?.basis.note && <p className="text-body-sm text-on-surface-muted">{incident.impact.basis.note}</p>}
      <Link to="/shipments" onClick={onNavigate} className="self-start text-label-md underline decoration-accent underline-offset-4">
        Open full Shipments view →
      </Link>
    </div>
  )
}

function MessagesPanel({ incident, rec }: { incident: Incident; rec?: Recommendation }) {
  const sent = incident.notifications
  if (sent.length) {
    return (
      <ul className="flex flex-col gap-gutter-sm">
        {sent.map((n) => (
          <MessageCard
            key={n.id}
            head={`To: ${n.audience === 'customer' ? n.recipient : n.audience === 'driver' ? 'Driver' : n.recipient} · ${CHANNEL_LABEL[n.channel]}`}
            subject={n.subject}
            body={n.body}
            status={n.status === 'sent_simulated' ? `Sent · simulated ${time(n.sent_at)}` : n.status === 'failed' ? 'Failed' : 'Queued'}
            tone={n.status === 'failed' ? 'error' : n.status === 'sent_simulated' || n.status === 'sent' ? 'success' : 'muted'}
          />
        ))}
      </ul>
    )
  }
  const drafts = rec?.customer_drafts ?? []
  if (!drafts.length) return <p className="text-body-sm text-on-surface-muted">No customer messages for this option.</p>
  return (
    <ul className="flex flex-col gap-gutter-sm">
      {drafts.map((d, i) => (
        <MessageCard key={i} head={`To: ${d.customer} · ${LANG_LABEL[d.language] ?? d.language}`} subject={d.subject} body={d.body} status="Draft · sends on approval" tone="muted" />
      ))}
    </ul>
  )
}

function MessageCard({ head, subject, body, status, tone }: { head: string; subject: string | null; body: string; status: string; tone: 'success' | 'muted' | 'error' }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="flex flex-col gap-1 rounded-lg border border-outline bg-surface-elevated p-gutter-md">
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-label-sm uppercase text-on-surface-muted">{head}</span>
        <Badge tone={tone}>{status}</Badge>
      </div>
      {subject && <p className="text-body-sm font-semibold">{subject}</p>}
      <p className={`whitespace-pre-line text-body-sm ${open ? '' : 'line-clamp-3'}`}>{body}</p>
      <button type="button" onClick={() => setOpen((v) => !v)} className="self-start text-label-md text-on-surface-muted hover:text-on-surface">
        {open ? 'Show less' : 'Show full message'}
      </button>
    </li>
  )
}

function ActivityPanel({ incident }: { incident: Incident }) {
  const [items, setItems] = useState<Activity[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setError(null)
    api.activity({ entity_type: 'incident', entity_id: incident.id, limit: 30 })
      .then((a) => live && setItems(a))
      .catch((e: ApiError) => live && setError(e.message))
    return () => {
      live = false
    }
  }, [incident.id, incident.version, incident.status])
  if (error) return <p className="text-body-sm text-error">{error}</p>
  if (!items) return <div className="flex justify-center py-4 text-on-surface-muted"><Spinner /></div>
  if (!items.length) return <p className="text-body-sm text-on-surface-muted">No activity yet.</p>
  return (
    <ol className="relative flex flex-col gap-gutter-sm">
      {items.map((a) => (
        <li key={a.id} className="flex items-start justify-between gap-2 rounded-lg border border-outline bg-surface-elevated p-3">
          <div>
            <p className="text-body-sm">{activityText(a)}</p>
            <p className="text-body-sm text-on-surface-muted">{a.actor} · {dayTime(a.created_at)}</p>
          </div>
        </li>
      ))}
    </ol>
  )
}

function RunPanel({ run, incident, rec, unit, onRetry, onDismiss }: { run: NonNullable<Run>; incident: Incident; rec?: Recommendation; unit: string; onRetry: () => void; onDismiss: () => void }) {
  const customers = rec ? new Set(rec.customer_drafts.map((d) => d.customer)).size : 0
  const steps: Step[] =
    run.kind === 'approve'
      ? [
          { label: 'Re-validating plan', detail: 'Fresh driver hours and vehicle availability' },
          { label: rec?.action_type === 'reassign_shipment' ? `Reserving ${unit}` : 'Applying plan', detail: `${rec?.shipment_ids.length ?? 0} shipment(s) · appointments re-timed` },
          { label: `Notifying ${customers} customer${customers === 1 ? '' : 's'} and the driver`, detail: 'Delivery simulated — no real messages leave the demo' },
          { label: 'Recovery dispatched' },
        ]
      : [{ label: 'Recording decision' }, { label: 'Recovery held' }]
  const conflict = run.error && run.error.status === 409
  return (
    <div className={`flex flex-col gap-gutter-md rounded-lg border-2 p-gutter-md ${run.error ? 'border-error/50 bg-error-soft' : run.done ? 'border-success/40 bg-success-soft' : 'border-primary bg-surface-container-low'}`}>
      <ProcessingSteps steps={steps} activeIndex={run.done ? steps.length : run.phase} done={Boolean(run.done)} failed={Boolean(run.error)} />
      {run.done && run.kind === 'approve' && (
        <p className="text-body-sm">
          {incident.notifications.filter((n) => n.status === 'sent_simulated').length} notification(s) delivered in simulated mode. Lateness after recovery:{' '}
          <span className="tabular font-semibold">{rec?.late_minutes_after ?? 0} min</span>.
        </p>
      )}
      {run.error && (
        <div className="flex flex-col gap-2">
          <p className="text-body-sm text-error">{conflict ? 'This incident changed while you were deciding. Reload to see the latest plan.' : run.error.message}</p>
          <div className="flex gap-2">
            <Button variant="secondary" className="px-4 py-2 text-label-md" onClick={onDismiss}>{conflict ? 'Reload incident' : 'Dismiss'}</Button>
            {!conflict && <Button className="px-4 py-2 text-label-md" onClick={onRetry}><Icon name="refresh" /> Retry</Button>}
          </div>
        </div>
      )}
    </div>
  )
}
