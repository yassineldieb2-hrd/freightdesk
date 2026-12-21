import { motion } from 'motion/react'
import { NavLink } from 'react-router-dom'
import { SOURCE_LABEL } from '../lib/format'
import { useIncident } from '../state/incident'
import { Icon, LogoMark } from './brand'

const NAV = [
  { to: '/shipments', label: 'Shipments' },
  { to: '/incidents', label: 'Incidents' },
  { to: '/customers', label: 'Customers' },
  { to: '/network', label: 'Network' },
]

export function SiteHeader() {
  const { setSimulateOpen, health } = useIncident()
  const ai = health ? SOURCE_LABEL[health.ai_provider] ?? health.ai_provider : 'checking…'
  const demoTitle = health
    ? `Demo data · AI: ${ai} · notifications ${health.notifications_mode}`
    : 'Demo data'

  return (
    <>
      <header className="relative z-20 flex w-full items-center justify-between gap-gutter-md px-page-margin-mobile pt-gutter-lg pb-gutter-md md:px-page-margin md:pt-gutter-xl">
        <NavLink to="/incidents" className="inline-flex shrink-0 items-center gap-2.5 rounded-sm" aria-label="FreightDesk home">
          <LogoMark />
          <span className="text-title-md font-extrabold tracking-tight md:text-headline-sm">FreightDesk</span>
        </NavLink>

        <nav aria-label="Primary" className="hidden items-center gap-gutter-xl md:flex">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} className="group relative pb-1.5 text-label-lg">
              {({ isActive }) => (
                <>
                  <span className={`transition-colors duration-150 ${isActive ? 'text-on-surface' : 'text-on-surface-muted group-hover:text-on-surface'}`}>{n.label}</span>
                  {isActive && (
                    <motion.span layoutId="nav-underline" className="absolute inset-x-0 -bottom-px h-0.5 bg-accent" transition={{ type: 'spring', duration: 0.4, bounce: 0.15 }} />
                  )}
                </>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="flex shrink-0 items-center gap-gutter-sm">
          <button
            type="button"
            onClick={() => setSimulateOpen(true)}
            className="pressable inline-flex items-center gap-1.5 rounded-full border border-outline-strong bg-surface-elevated px-3.5 py-1.5 text-label-md hover:bg-surface-container-high"
          >
            <Icon name="tune" className="text-on-surface-muted" />
            Simulate
          </button>
          <span role="status" title={demoTitle} className="inline-flex items-center gap-1.5 rounded-sm bg-surface-container-high px-2.5 py-1 text-label-sm uppercase">
            <span className={`h-1.5 w-1.5 rounded-full ${health?.database === 'ok' ? 'bg-success' : health ? 'bg-error' : 'bg-outline-strong'}`} aria-hidden="true" />
            Demo
          </span>
        </div>
      </header>

      <nav aria-label="Primary mobile" className="relative z-20 flex items-center gap-gutter-lg overflow-x-auto border-b border-outline/60 px-page-margin-mobile pb-3 md:hidden">
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} className="relative whitespace-nowrap pb-1 text-label-md">
            {({ isActive }) => (
              <>
                <span className={isActive ? 'text-on-surface' : 'text-on-surface-muted'}>{n.label}</span>
                {isActive && <motion.span layoutId="nav-underline-m" className="absolute inset-x-0 -bottom-px h-0.5 bg-accent" transition={{ type: 'spring', duration: 0.4, bounce: 0.15 }} />}
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </>
  )
}
