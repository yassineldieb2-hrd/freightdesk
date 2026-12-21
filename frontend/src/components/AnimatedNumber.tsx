import { animate, useReducedMotion } from 'motion/react'
import { useEffect, useRef } from 'react'

interface Props {
  value: number
  format?: (n: number) => string
  className?: string
  /** Delay before the first count-up, to sit inside an entrance sequence. */
  delay?: number
  from?: number
}

/**
 * Counts between values instead of swapping digits. Writes text directly to the node so a
 * tween never re-renders React; tabular numerals keep the width steady while it runs.
 */
export function AnimatedNumber({ value, format = (n) => String(Math.round(n)), className, delay = 0, from = 0 }: Props) {
  const ref = useRef<HTMLSpanElement>(null)
  const current = useRef<number>(from)
  const reduce = useReducedMotion()

  useEffect(() => {
    const node = ref.current
    if (!node) return
    if (reduce) {
      node.textContent = format(value)
      current.current = value
      return
    }
    const controls = animate(current.current, value, {
      duration: Math.min(1.1, 0.45 + Math.abs(value - current.current) / 900),
      delay,
      ease: [0.23, 1, 0.32, 1],
      onUpdate: (v) => {
        current.current = v
        node.textContent = format(v)
      },
    })
    return () => controls.stop()
    // format is intentionally excluded: callers pass inline formatters
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, reduce, delay])

  return (
    <span ref={ref} className={`tabular ${className ?? ''}`}>
      {format(from)}
    </span>
  )
}
