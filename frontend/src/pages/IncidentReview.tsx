import { useRef } from 'react'
import { AnimatedNumber } from '../components/AnimatedNumber'
import { Icon } from '../components/brand'
import { CityStage } from '../components/CityStage'
import { FreightTicket } from '../components/FreightTicket'
import { Badge, Button, Skeleton } from '../components/ui'
import type { Incident } from '../lib/api'
import { delayLine, pad2, shortPlace, typeLabel } from '../lib/format'
import { gsap, useGSAP } from '../lib/gsap'
import { firstVisit } from '../lib/motion'
import { affectedStops, customersAffected } from '../lib/recovery'
import { useIncident } from '../state/incident'

function statusBadge(inc: Incident) {
  switch (inc.status) {
    case 'needs_clarification':
      return <Badge tone="warning">Awaiting estimate</Badge>
    case 'approved':
      return <Badge tone="success">Dispatched</Badge>
    case 'rejected':
      return <Badge tone="neutral">Held</Badge>
    case 'resolved':
      return <Badge tone="success">No impact</Badge>
    case 'awaiting_approval':
      return <Badge tone="accent">Needs decision</Badge>
    default:
      return null
  }
}

export function IncidentReview() {
  const { incident, loading, error, event, setSheetOpen, setSimulateOpen, reloadAll } = useIncident()
  const scope = useRef<HTMLDivElement>(null)

  // Text column choreography: masked line reveal, then figures, then the ticket settles in.
  useGSAP(
    () => {
      if (loading) return
      const mm = gsap.matchMedia()
      mm.add({ motion: '(prefers-reduced-motion: no-preference)' }, (ctx) => {
        const q = gsap.utils.selector(scope)
        if (!(ctx.conditions as { motion: boolean }).motion) {
          gsap.from(q('[data-enter]'), { autoAlpha: 0, duration: 0.35 })
          return
        }
        const cinematic = firstVisit('fd:review-entrance')
        const k = cinematic ? 1 : 0.45
        const tl = gsap.timeline({ defaults: { ease: 'expo.out' }, delay: cinematic ? 0.35 : 0 })
        tl.from(q('[data-eyebrow]'), { autoAlpha: 0, x: -8, duration: 0.6 * k })
          .from(q('[data-line]'), { yPercent: 108, duration: 1.1 * k, stagger: 0.09 * k }, '<0.05')
          .from(q('[data-sub]'), { autoAlpha: 0, y: 10, duration: 0.7 * k }, '<0.35')
          .from(q('[data-metric]'), { autoAlpha: 0, y: 14, duration: 0.7 * k, stagger: 0.08 * k }, '<0.1')
          .from(q('[data-cta]'), { autoAlpha: 0, y: 12, duration: 0.6 * k }, '<0.12')
          .from(q('[data-ticket]'), { autoAlpha: 0, y: 28, duration: 0.9 * k }, cinematic ? 1.5 : '<0.05')
          .from(q('[data-ticket] [data-bar]'), { scaleY: 0, transformOrigin: '50% 100%', duration: 0.4, stagger: 0.012, ease: 'power2.out' }, '<0.2')
      })
      return () => mm.revert()
    },
    { scope, dependencies: [loading, incident?.id], revertOnUpdate: true },
  )

  if (error && !incident) {
    return (
      <Shell scope={scope}>
        <section className="flex max-w-[480px] flex-col gap-gutter-md py-section">
          <p className="text-label-md uppercase text-error">API unavailable</p>
          <h1 className="text-headline-lg-mobile md:text-headline-lg">FreightDesk can’t reach its backend</h1>
          <p className="text-body-lg text-on-surface-muted">{error.message}</p>
          <Button className="self-start px-6 py-3" onClick={() => reloadAll()}>
            <Icon name="refresh" /> Try again
          </Button>
        </section>
      </Shell>
    )
  }

  const stops = incident ? affectedStops(incident) : []
  const allDeliveries = stops.length > 0 && stops.every((s) => s.kind === 'delivery')
  const atRiskLabel = allDeliveries || !stops.length ? 'deliveries at risk' : 'stops at risk'

  return (
    <Shell scope={scope} stage={<CityStage incident={incident} event={event} variant="full" className="h-full w-full" />}>
      <section className="flex w-full flex-col items-start gap-gutter-lg pt-gutter-lg md:my-auto md:w-[34%] md:max-w-[440px] md:pt-0">
        <div data-eyebrow data-enter className="inline-flex min-h-6 items-center gap-2.5">
          <span role="status" aria-label="Active incident" className={`inline-block h-2.5 w-2.5 shrink-0 ${incident?.status === 'approved' || incident?.status === 'resolved' ? 'bg-success' : 'bg-accent'}`} />
          {loading ? (
            <Skeleton className="h-3 w-32" />
          ) : incident ? (
            <>
              <span className="text-label-md uppercase tracking-wider">
                {pad2(incident.id)} / {typeLabel(incident.incident_type)}
              </span>
              {statusBadge(incident)}
            </>
          ) : (
            <span className="text-label-md uppercase tracking-wider">No open incidents</span>
          )}
        </div>

        <div className="flex flex-col gap-gutter-md">
          <h1 className="text-balance text-display-xl-mobile md:text-display-xl md:[@media(max-height:880px)]:text-[88px]">
            <span className="block overflow-hidden pb-[0.06em]"><span data-line className="block">{incident || loading ? 'Incident' : 'All'}</span></span>
            <span className="-mt-[0.06em] block overflow-hidden pb-[0.06em]"><span data-line className="block">{incident || loading ? 'review' : 'clear'}</span></span>
          </h1>
          <p data-sub data-enter className="min-h-[1.4em] text-body-lg">
            {loading ? <Skeleton className="h-4 w-48" /> : incident ? `${shortPlace(incident)} · ${delayLine(incident)}` : 'Simulate a driver message to watch FreightDesk triage it.'}
          </p>
        </div>

        {/* Mobile: cropped artwork card keeps the route visible in normal flow. */}
        <div data-enter className="relative h-52 w-full overflow-hidden rounded-xl border border-outline-strong bg-surface-container-low md:hidden">
          <CityStage incident={incident} event={event} variant="card" className="h-full w-full" />
          <span className="absolute right-2.5 bottom-2 rounded-sm bg-surface-elevated/90 px-2 py-0.5 text-label-md text-on-surface-muted">Illustrative route · Demo</span>
        </div>

        {incident && incident.status === 'needs_clarification' && (
          <div data-metric className="flex items-start gap-gutter-xl pt-gutter-xs">
            <div className="flex flex-col">
              <span className="text-metric-lg-mobile text-on-surface-muted md:text-metric-lg">—</span>
              <span className="text-body-md text-on-surface-muted">impact pending a delay estimate</span>
            </div>
          </div>
        )}
        {incident && incident.status !== 'needs_clarification' && (
          <div className="flex items-start gap-gutter-xl pt-gutter-xs">
            <div data-metric className="flex flex-col">
              <AnimatedNumber value={stops.length} delay={0.9} className="text-metric-lg-mobile md:text-metric-lg" />
              <span className="text-body-md text-on-surface-muted">{atRiskLabel}</span>
            </div>
            <div className="h-14 w-px self-center bg-outline md:h-16" aria-hidden="true" />
            <div data-metric className="flex flex-col">
              <AnimatedNumber value={customersAffected(incident)} delay={1} className="text-metric-lg-mobile md:text-metric-lg" />
              <span className="text-body-md text-on-surface-muted">customers affected</span>
            </div>
          </div>
        )}
        {loading && (
          <div className="flex gap-gutter-xl pt-gutter-xs">
            <Skeleton className="h-14 w-20" />
            <Skeleton className="h-14 w-20" />
          </div>
        )}

        {/* Ticket in normal flow on mobile. */}
        {incident && (
          <div className="w-full md:hidden">
            <FreightTicket incident={incident} compact />
          </div>
        )}

        <div data-cta className="sticky bottom-4 z-20 w-full pt-gutter-sm md:static md:w-auto">
          {incident ? (
            <Button className="w-full px-7 py-3.5 shadow-[0_10px_30px_-12px_rgb(16_16_14/0.6)] md:w-auto" onClick={() => setSheetOpen(true)}>
              {incident.status === 'approved' || incident.status === 'rejected' ? 'View decision' : incident.status === 'needs_clarification' ? 'Add delay estimate' : 'Review options'}
              <Icon name="arrow" />
            </Button>
          ) : !loading ? (
            <Button className="w-full px-7 py-3.5 md:w-auto" onClick={() => setSimulateOpen(true)}>
              Simulate incident <Icon name="arrow" />
            </Button>
          ) : null}
        </div>
      </section>

      {incident && (
        <section className="relative hidden flex-1 flex-col items-end justify-end md:flex">
          <FreightTicket incident={incident} />
        </section>
      )}
    </Shell>
  )
}

function Shell({ scope, stage, children }: { scope: React.RefObject<HTMLDivElement | null>; stage?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div ref={scope} className="relative flex min-h-[calc(100dvh-96px)] flex-1 flex-col">
      {stage && (
        <div className="pointer-events-none fixed inset-0 z-0 hidden select-none md:block" aria-hidden="false">
          <div className="pointer-events-auto absolute inset-0">{stage}</div>
          <div className="pointer-events-none absolute inset-y-0 left-0 w-[42%] bg-gradient-to-r from-surface via-surface/85 to-transparent" />
        </div>
      )}
      <main className="relative z-10 flex w-full flex-1 flex-col justify-between gap-gutter-lg px-page-margin-mobile pb-gutter-xl md:flex-row md:items-end md:px-page-margin">
        {children}
      </main>
    </div>
  )
}
