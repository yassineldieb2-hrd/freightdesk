import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import type { Incident } from '../lib/api'
import { eur } from '../lib/format'
import { EASE_OUT } from '../lib/motion'
import { recUnit, topOption } from '../lib/recovery'
import { useIncident } from '../state/incident'
import { Barcode, Icon, LogoMark, TruckGlyph } from './brand'

function ticketCopy(inc: Incident, unit: string, cost: number | null): { title: string; sub: string; done?: boolean } {
  switch (inc.status) {
    case 'needs_clarification':
      return { title: 'Estimate pending', sub: 'Options unlock once the delay is known' }
    case 'resolved':
      return { title: 'No recovery needed', sub: 'Schedule absorbs the delay', done: true }
    case 'rejected':
      return { title: 'Recovery held', sub: 'Dispatcher rejected the options' }
    case 'approved':
      return { title: cost != null ? `${unit} · ${eur(cost)}` : unit, sub: 'Dispatched · customers notified (simulated)', done: true }
    default:
      return cost != null ? { title: `${unit} · ${eur(cost)}`, sub: unit.match(/\d/) ? 'Recommended replacement' : 'Recommended recovery' } : { title: 'Analysing', sub: 'Ranking recovery options' }
  }
}

export function FreightTicket({ incident, compact = false }: { incident: Incident; compact?: boolean }) {
  const { setSheetOpen, vehicleById } = useIncident()
  const reduce = useReducedMotion()
  const top = topOption(incident)
  const unit = top ? recUnit(top, vehicleById) : ''
  const copy = ticketCopy(incident, unit, top?.estimated_cost_eur ?? null)
  const key = `${incident.id}-${incident.status}-${copy.title}`

  return (
    <div
      data-ticket
      role="button"
      tabIndex={0}
      aria-label={`${copy.title}. ${copy.sub}. Open decision sheet`}
      onClick={() => setSheetOpen(true)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          setSheetOpen(true)
        }
      }}
      className={`pressable lift group relative w-full cursor-pointer rounded-xl border border-outline-strong bg-surface-elevated/90 shadow-[0_18px_40px_-28px_rgb(16_16_14/0.55)] backdrop-blur-md hover:border-primary ${compact ? '' : 'md:w-[390px]'}`}
    >
      <span className="ticket-notch ticket-notch--left" aria-hidden="true" />
      <span className="ticket-notch ticket-notch--right" aria-hidden="true" />
      <div className={`flex items-center justify-between gap-gutter-md border-b border-dashed border-outline ${compact ? 'px-gutter-md py-3' : 'px-gutter-lg pt-gutter-md pb-3.5'}`}>
        <div className="flex items-center gap-3">
          <LogoMark size={compact ? 16 : 18} />
          <span className="h-5 w-px bg-outline" aria-hidden="true" />
          <span data-ticket-truck className="text-on-surface">
            <TruckGlyph width={compact ? 28 : 34} />
          </span>
        </div>
        <Barcode width={compact ? 76 : 96} className="text-on-surface" />
      </div>
      <div className={`flex items-center justify-between gap-gutter-sm ${compact ? 'px-gutter-md py-3' : 'px-gutter-lg pt-3.5 pb-gutter-md'}`}>
        <div className="relative min-w-0 overflow-hidden">
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.div
              key={key}
              initial={reduce ? { opacity: 0 } : { opacity: 0, y: 10, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={reduce ? { opacity: 0 } : { opacity: 0, y: -10, filter: 'blur(4px)' }}
              transition={{ duration: 0.3, ease: EASE_OUT }}
            >
              <p className={`tabular truncate ${compact ? 'text-headline-sm' : 'text-headline-md'}`}>{copy.title}</p>
              <p className="flex items-center gap-1 text-body-sm text-on-surface-muted">
                {copy.done && <Icon name="check" className="h-3.5 w-3.5 text-success" />}
                {copy.sub}
              </p>
            </motion.div>
          </AnimatePresence>
        </div>
        <span className="flex shrink-0 items-center gap-1 text-label-md text-on-surface-muted transition-colors group-hover:text-on-surface">
          Open <Icon name="arrow" className="h-3.5 w-3.5 transition-transform duration-200 [transition-timing-function:var(--ease-out-strong)] group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
        </span>
      </div>
    </div>
  )
}
