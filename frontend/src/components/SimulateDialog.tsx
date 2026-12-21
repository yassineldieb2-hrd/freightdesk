import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type ApiError, type Scenario } from '../lib/api'
import { LANG_LABEL, SOURCE_LABEL } from '../lib/format'
import { useElapsed, useLockBody } from '../lib/hooks'
import { EASE_OUT, SHEET_SPRING } from '../lib/motion'
import { useIncident, type Route } from '../state/incident'
import { Icon } from './brand'
import { ProcessingSteps, type Step } from './ProcessingSteps'
import { Badge, Button, Skeleton } from './ui'

const LANG_OF: Record<Scenario['id'], string> = { warehouse_delay: 'pl', breakdown: 'en', uncertain_delay: 'en' }
const SHORT_TITLE: Record<Scenario['id'], string> = {
  warehouse_delay: 'Warehouse delay',
  breakdown: 'Breakdown',
  uncertain_delay: 'Unknown delay',
}

type Phase = 'pick' | 'running' | 'error'

export function SimulateDialog() {
  const { simulateOpen, setSimulateOpen, runScenario, health, setSheetOpen } = useIncident()
  const navigate = useNavigate()
  const reduce = useReducedMotion()
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null)
  const [loadError, setLoadError] = useState<ApiError | null>(null)
  const [choice, setChoice] = useState<Scenario['id']>('breakdown')
  const [route, setRoute] = useState<Route>('n8n')
  const [reset, setReset] = useState(true)
  const [phase, setPhase] = useState<Phase>('pick')
  const [error, setError] = useState<ApiError | null>(null)
  const [done, setDone] = useState(false)
  const closeRef = useRef<HTMLButtonElement>(null)
  const elapsed = useElapsed(phase === 'running')
  useLockBody(simulateOpen)

  useEffect(() => {
    if (!simulateOpen) return
    setPhase('pick')
    setDone(false)
    setError(null)
    if (!scenarios) {
      setLoadError(null)
      api.scenarios().then(setScenarios).catch(setLoadError)
    }
    const id = window.setTimeout(() => closeRef.current?.focus(), 60)
    return () => window.clearTimeout(id)
  }, [simulateOpen, scenarios])

  useEffect(() => {
    if (!simulateOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && phase !== 'running') setSimulateOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [simulateOpen, phase, setSimulateOpen])

  const ai = health ? SOURCE_LABEL[health.ai_provider] ?? health.ai_provider : 'AI'
  const steps = useMemo<Step[]>(() => {
    const list: Step[] = []
    if (reset) list.push({ label: 'Resetting demo fleet', estimate: 1 })
    list.push({ label: route === 'n8n' ? 'Driver message received by n8n' : 'Driver message received', detail: route === 'n8n' ? 'Workflow A · webhook' : undefined, estimate: route === 'n8n' ? 2.5 : 0.8 })
    list.push({ label: 'Reading the message', detail: `${ai} · language, incident type, delay`, estimate: 9 })
    if (choice === 'uncertain_delay') {
      list.push({ label: 'Checking what is missing', detail: 'Delay unknown → ask the driver', estimate: 2 })
    } else {
      list.push({ label: 'Forecasting downstream stops', detail: 'Driver hours, dock windows, penalties', estimate: 2.5 })
      list.push({ label: 'Ranking recovery options', detail: 'Cost × SLA-weighted lateness', estimate: 3 })
    }
    return list
  }, [reset, route, choice, ai])

  async function run(r: Route = route) {
    setRoute(r)
    setPhase('running')
    setDone(false)
    setError(null)
    try {
      await runScenario(choice, r, reset)
      setDone(true)
      window.setTimeout(() => {
        setSimulateOpen(false)
        setSheetOpen(false)
        navigate('/incidents')
      }, reduce ? 150 : 650)
    } catch (e) {
      setError(e as ApiError)
      setPhase('error')
    }
  }

  return (
    <AnimatePresence>
      {simulateOpen && (
        <motion.div
          key="sim"
          className="fixed inset-0 z-50 flex items-end justify-center bg-primary/25 p-0 sm:items-center sm:p-gutter-md"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.16 } }}
          transition={{ duration: 0.2, ease: EASE_OUT }}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && phase !== 'running') setSimulateOpen(false)
          }}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-labelledby="sim-title"
            className="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-xl border border-outline-strong bg-surface shadow-[0_30px_80px_-30px_rgb(16_16_14/0.55)] sm:max-w-md sm:rounded-xl"
            initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.97, y: 8, transition: { duration: 0.16, ease: EASE_OUT } }}
            transition={SHEET_SPRING}
          >
            <header className="flex items-center justify-between border-b border-outline bg-surface-elevated px-gutter-lg py-gutter-md">
              <div>
                <p className="text-label-sm uppercase text-on-surface-muted">Demo scenario picker</p>
                <h2 id="sim-title" className="text-headline-sm">
                  {phase === 'running' ? (done ? 'Incident ready' : 'Triaging driver message') : 'Simulate incident'}
                </h2>
              </div>
              <button
                ref={closeRef}
                type="button"
                aria-label="Close scenario picker"
                disabled={phase === 'running'}
                onClick={() => setSimulateOpen(false)}
                className="pressable grid h-8 w-8 place-items-center rounded-full border border-outline-strong bg-surface-container-low hover:bg-surface-container-high disabled:opacity-40"
              >
                <Icon name="close" />
              </button>
            </header>

            <div className="flex-1 overflow-y-auto p-gutter-lg">
              <AnimatePresence mode="wait" initial={false}>
                {phase === 'pick' && (
                  <motion.div key="pick" className="flex flex-col gap-gutter-md" exit={{ opacity: 0, transition: { duration: 0.12 } }}>
                    {loadError && (
                      <div className="flex flex-col gap-2 rounded-lg border border-error/40 bg-error-soft p-gutter-md">
                        <p className="text-title-md text-error">Scenarios didn’t load</p>
                        <p className="text-body-sm text-on-surface-muted">{loadError.message}</p>
                        <Button variant="secondary" className="self-start px-4 py-2 text-label-md" onClick={() => { setLoadError(null); api.scenarios().then(setScenarios).catch(setLoadError) }}>
                          <Icon name="refresh" /> Retry
                        </Button>
                      </div>
                    )}
                    {!scenarios && !loadError && (
                      <div className="flex flex-col gap-gutter-sm">
                        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[76px] rounded-lg" />)}
                      </div>
                    )}
                    {scenarios && (
                      <fieldset className="flex flex-col gap-gutter-sm">
                        <legend className="sr-only">Scenario</legend>
                        {scenarios.map((s, i) => {
                          const on = s.id === choice
                          return (
                            <motion.label
                              key={s.id}
                              initial={reduce ? false : { opacity: 0, y: 6 }}
                              animate={{ opacity: 1, y: 0 }}
                              transition={{ delay: 0.04 * i, duration: 0.25, ease: EASE_OUT }}
                              className={`pressable relative flex cursor-pointer flex-col gap-1 rounded-lg border bg-surface-elevated p-gutter-md ${on ? 'border-primary ring-1 ring-primary' : 'border-outline-strong hover:border-primary/60'}`}
                            >
                              <input type="radio" name="scenario" value={s.id} checked={on} onChange={() => setChoice(s.id)} className="sr-only" />
                              <span className="flex items-center justify-between gap-2">
                                <span className="text-title-md">
                                  <span className="tabular text-on-surface-muted">0{i + 1}</span> {SHORT_TITLE[s.id]}
                                </span>
                                <Badge tone={on ? 'accent' : 'muted'}>{LANG_LABEL[LANG_OF[s.id]]}</Badge>
                              </span>
                              <span className="line-clamp-2 text-body-sm text-on-surface-muted">“{s.message}”</span>
                            </motion.label>
                          )
                        })}
                      </fieldset>
                    )}

                    <div className="flex flex-col gap-2">
                      <p className="text-label-md text-on-surface-muted">Send through</p>
                      <div role="radiogroup" aria-label="Integration route" className="relative grid grid-cols-2 rounded-full border border-outline-strong bg-surface-container-low p-1">
                        {(['n8n', 'api'] as Route[]).map((r) => (
                          <button
                            key={r}
                            type="button"
                            role="radio"
                            aria-checked={route === r}
                            onClick={() => setRoute(r)}
                            className="relative z-10 rounded-full py-1.5 text-label-md"
                          >
                            {route === r && <motion.span layoutId="route-pill" className="absolute inset-0 -z-10 rounded-full bg-primary" transition={{ type: 'spring', duration: 0.35, bounce: 0.15 }} />}
                            <span className={route === r ? 'text-on-primary' : 'text-on-surface-muted'}>{r === 'n8n' ? 'n8n workflow' : 'Direct API'}</span>
                          </button>
                        ))}
                      </div>
                    </div>

                    <label className="flex cursor-pointer items-center justify-between gap-3 text-body-md">
                      <span>
                        Start from fresh demo data
                        <span className="block text-body-sm text-on-surface-muted">Resets fleet, shipments and earlier incidents.</span>
                      </span>
                      <input type="checkbox" checked={reset} onChange={(e) => setReset(e.target.checked)} className="peer sr-only" />
                      <span aria-hidden="true" className="relative h-6 w-10 shrink-0 rounded-full bg-outline-strong transition-colors duration-200 peer-checked:bg-primary peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent after:absolute after:top-0.5 after:left-0.5 after:h-5 after:w-5 after:rounded-full after:bg-surface-elevated after:shadow after:transition-transform after:duration-200 after:[transition-timing-function:var(--ease-out-strong)] peer-checked:after:translate-x-4" />
                    </label>
                  </motion.div>
                )}

                {phase !== 'pick' && (
                  <motion.div
                    key="run"
                    className="flex flex-col gap-gutter-lg"
                    initial={reduce ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(3px)' }}
                    animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                    transition={{ duration: 0.25, ease: EASE_OUT }}
                  >
                    <ProcessingSteps steps={steps} done={done} failed={phase === 'error'} />
                    <div className="flex items-center justify-between border-t border-outline pt-gutter-sm text-body-sm text-on-surface-muted">
                      <span>{route === 'n8n' ? 'Via n8n Cloud → FreightDesk API' : 'Direct to FreightDesk API'}</span>
                      <span className="tabular">{elapsed.toFixed(1)} s</span>
                    </div>
                    {phase === 'error' && error && (
                      <div className="flex flex-col gap-2 rounded-lg border border-error/40 bg-error-soft p-gutter-md">
                        <p className="text-title-md text-error">{route === 'n8n' ? 'The n8n workflow didn’t answer' : 'The scenario failed'}</p>
                        <p className="text-body-sm text-on-surface-muted">{error.message}{route === 'n8n' ? ' The tunnel URL changes when it restarts; the direct route skips n8n.' : ''}</p>
                      </div>
                    )}
                    {phase === 'running' && !done && elapsed > 8 && (
                      <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="text-body-sm text-on-surface-muted">
                        Still working. A cold local model plus the n8n round trip can take up to a minute; later runs are faster.
                      </motion.p>
                    )}
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            <footer className="flex items-center justify-end gap-gutter-sm border-t border-outline bg-surface-elevated px-gutter-lg py-gutter-md">
              {phase === 'pick' && (
                <>
                  <Button variant="secondary" className="px-5 py-2.5" onClick={() => setSimulateOpen(false)}>Cancel</Button>
                  <Button className="px-6 py-2.5" disabled={!scenarios} onClick={() => run()}>
                    Run scenario <Icon name="arrow" />
                  </Button>
                </>
              )}
              {phase === 'error' && (
                <>
                  {route === 'n8n' && <Button variant="secondary" className="px-4 py-2.5" onClick={() => run('api')}>Use direct API</Button>}
                  <Button className="px-5 py-2.5" onClick={() => run()}><Icon name="refresh" /> Retry</Button>
                </>
              )}
              {phase === 'running' && (
                <p className="mr-auto text-body-sm text-on-surface-muted">{done ? 'Opening incident…' : 'Keep this open — it closes when the incident is ready.'}</p>
              )}
            </footer>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
