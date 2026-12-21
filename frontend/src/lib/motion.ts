import { useReducedMotion } from 'motion/react'

// Curves pulled from the animation standards (Emil Kowalski) the project was reviewed against.
export const EASE_OUT = [0.23, 1, 0.32, 1] as const
export const EASE_IN_OUT = [0.77, 0, 0.175, 1] as const
export const EASE_DRAWER: [number, number, number, number] = [0.32, 0.72, 0, 1]
export const SURFACE_ENTER = [0.2, 0, 0, 1] as const // Stitch token: surface-enter

/** Sheet / modal spring: settles quickly with a whisper of overshoot. */
export const SHEET_SPRING = { type: 'spring', duration: 0.5, bounce: 0.12 } as const
export const SNAP_SPRING = { type: 'spring', duration: 0.35, bounce: 0.15 } as const

export function useMotionOK(): boolean {
  return !useReducedMotion()
}

export const GSAP_EASE_OUT = 'expo.out'

/** Entrance choreography plays once per tab session; later visits get a quiet fade. */
export function firstVisit(key: string): boolean {
  try {
    if (sessionStorage.getItem(key)) return false
    sessionStorage.setItem(key, '1')
    return true
  } catch {
    return true
  }
}
