import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { EASE_OUT } from '../lib/motion'

export interface Step {
  label: string
  detail?: string
  /** Rough expected duration in seconds, used to advance the visual when the backend can't stream progress. */
  estimate?: number
}

interface Props {
  steps: Step[]
  /** Real progress when known (index of the step running now). Otherwise steps advance on their estimates. */
  activeIndex?: number
  done: boolean
  failed?: boolean
}

/**
 * Calm progress for slow AI and dispatch work: each step resolves with a drawn check, the
 * running step breathes, and the last step waits for the real response instead of faking it.
 */
export function ProcessingSteps({ steps, activeIndex, done, failed }: Props) {
  const reduce = useReducedMotion()
  const [timed, setTimed] = useState(0)

  useEffect(() => {
    if (activeIndex !== undefined || done || failed) return
    setTimed(0)
    let i = 0
    let id: number
    const next = () => {
      const est = steps[i]?.estimate ?? 2
      id = window.setTimeout(() => {
        i = Math.min(i + 1, steps.length - 1)
        setTimed(i)
        if (i < steps.length - 1) next()
      }, est * 1000)
    }
    next()
    return () => window.clearTimeout(id)
  }, [activeIndex, done, failed, steps])

  const current = done ? steps.length : activeIndex ?? timed

  return (
    <ol className="flex flex-col gap-3" aria-live="polite">
      {steps.map((s, i) => {
        const state = i < current ? 'done' : i === current ? (failed ? 'failed' : 'active') : 'pending'
        return (
          <li key={s.label} className="flex items-start gap-3">
            <StepDot state={state} reduce={!!reduce} />
            <div className="min-w-0 pt-px">
              <p className={`text-body-md transition-colors duration-200 ${state === 'pending' ? 'text-on-surface-muted/70' : 'text-on-surface'} ${state === 'active' ? 'font-semibold' : ''}`}>
                {state === 'active' && !reduce ? <Shimmer>{s.label}</Shimmer> : s.label}
              </p>
              <AnimatePresence initial={false}>
                {s.detail && state !== 'pending' && (
                  <motion.p
                    initial={{ opacity: 0, y: -2 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2, ease: EASE_OUT }}
                    className="text-body-sm text-on-surface-muted"
                  >
                    {s.detail}
                  </motion.p>
                )}
              </AnimatePresence>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function StepDot({ state, reduce }: { state: 'done' | 'active' | 'pending' | 'failed'; reduce: boolean }) {
  return (
    <span className="relative mt-0.5 grid h-5 w-5 shrink-0 place-items-center">
      {state === 'active' && (
        <>
          <span className={`absolute inset-0 rounded-full bg-accent/20 ${reduce ? '' : 'animate-marker-pulse'}`} />
          <span className="h-2.5 w-2.5 rounded-full bg-accent" />
        </>
      )}
      {state === 'pending' && <span className="h-2 w-2 rounded-full border border-outline-strong" />}
      {state === 'failed' && <span className="grid h-5 w-5 place-items-center rounded-full bg-error text-[11px] font-bold text-white">!</span>}
      {state === 'done' && (
        <motion.svg viewBox="0 0 20 20" className="h-5 w-5" initial={reduce ? false : { scale: 0.8 }} animate={{ scale: 1 }} transition={{ type: 'spring', duration: 0.35, bounce: 0.3 }}>
          <circle cx="10" cy="10" r="10" fill="#10100E" />
          <motion.path
            d="M6 10.4 8.7 13 14 7.4"
            fill="none"
            stroke="#FBF1E9"
            strokeWidth="1.9"
            strokeLinecap="round"
            strokeLinejoin="round"
            initial={reduce ? false : { pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.28, ease: EASE_OUT, delay: 0.05 }}
          />
        </motion.svg>
      )}
    </span>
  )
}

function Shimmer({ children }: { children: string }) {
  return (
    <span className="relative inline-block">
      <span>{children}</span>
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[linear-gradient(100deg,transparent_30%,rgb(255_88_0/0.55)_50%,transparent_70%)] bg-[length:200%_100%] bg-clip-text text-transparent [animation:fd-sheen_1.8s_linear_infinite]"
      >
        {children}
      </span>
    </span>
  )
}
