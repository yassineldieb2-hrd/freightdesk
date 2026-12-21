import type { ButtonHTMLAttributes, ReactNode } from 'react'

type Tone = 'accent' | 'neutral' | 'muted' | 'success' | 'warning' | 'error'

const TONES: Record<Tone, string> = {
  accent: 'bg-accent-soft text-warning',
  neutral: 'bg-surface-container-high text-on-surface',
  muted: 'bg-surface-container-high text-on-surface-muted',
  success: 'bg-success-soft text-success',
  warning: 'bg-warning-soft text-warning',
  error: 'bg-error-soft text-error',
}

export function Badge({ tone = 'neutral', children, className = '' }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-label-md whitespace-nowrap ${TONES[tone]} ${className}`}>
      {children}
    </span>
  )
}

type Variant = 'primary' | 'secondary' | 'quiet'

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-primary text-on-primary hover:bg-[#2a2a27] disabled:bg-primary/40',
  secondary: 'bg-surface-elevated text-on-surface border border-outline-strong hover:bg-surface-container-high disabled:opacity-50',
  quiet: 'text-on-surface hover:bg-surface-container-high disabled:opacity-50',
}

export function Button({ variant = 'primary', className = '', children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type="button"
      {...rest}
      className={`pressable inline-flex items-center justify-center gap-2 rounded-full text-label-lg ${VARIANTS[variant]} ${className}`}
    >
      {children}
    </button>
  )
}

export function Spinner({ className = '' }: { className?: string }) {
  return (
    <svg className={`animate-spin ${className}`} width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.2" strokeWidth="2.5" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return (
    <span className={`relative block overflow-hidden rounded-sm bg-surface-container-high ${className}`} aria-hidden="true">
      <span className="absolute inset-0 animate-shimmer bg-gradient-to-r from-transparent via-surface-elevated/70 to-transparent" />
    </span>
  )
}
