import { useState } from 'react'
import { DEMO } from '../lib/demo'

/** Always-visible label on the public build: this is a mock replay, not a live backend. */
export function DemoBanner() {
  const [open, setOpen] = useState(false)
  if (!DEMO) return null
  return (
    <div className="fixed bottom-3 left-3 z-30 max-w-[min(92vw,420px)] text-body-sm">
      {open && (
        <div className="mb-2 rounded-lg border border-outline bg-surface-elevated p-3 text-on-surface shadow-lg">
          <p className="font-semibold">Demo mode (recorded)</p>
          <p className="mt-1 text-on-surface-muted">
            There is no server behind this page. Every answer was recorded from the real FreightDesk backend
            (PostgreSQL, deterministic planner, local AI via Ollama) and is replayed in your browser. The full
            version runs locally. All companies, people and vehicles are fictional; notifications are simulated.
          </p>
          <p className="mt-2 flex gap-3">
            <a className="text-accent underline" href="https://github.com/yassineldieb2-hrd/freightdesk">Code on GitHub</a>
            <a className="text-accent underline" href="/film">50-second film</a>
          </p>
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="pressable flex items-center gap-2 rounded-full border border-outline-strong bg-primary px-3 py-1.5 font-semibold text-on-primary shadow-md"
      >
        <span className="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
        Demo mode · recorded data
      </button>
    </div>
  )
}
