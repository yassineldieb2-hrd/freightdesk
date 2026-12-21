import type { Activity, Incident, Notification } from './api'

const TZ = 'Europe/Warsaw'

export const eur = (v: number | null | undefined, digits = 0) =>
  v == null ? '—' : new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR', maximumFractionDigits: digits }).format(v)

export const time = (iso: string | null | undefined) =>
  iso ? new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: TZ }).format(new Date(iso)) : '—'

export const dayTime = (iso: string | null | undefined) =>
  iso
    ? new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: TZ }).format(new Date(iso))
    : '—'

export function duration(min: number | null | undefined): string {
  if (min == null) return 'Estimate pending'
  if (min < 60) return `${min} min`
  const h = min / 60
  if (Number.isInteger(h)) return `${h} ${h === 1 ? 'hour' : 'hours'}`
  if (Number.isInteger(h * 2)) return `${h} hours`
  return `${Math.floor(h)} h ${min % 60} min`
}

export const pad2 = (n: number) => String(n).padStart(2, '0')

export const TYPE_LABEL: Record<string, string> = {
  unloading_delay: 'Warehouse delay',
  loading_delay: 'Loading delay',
  breakdown: 'Breakdown',
  traffic: 'Traffic',
  accident: 'Accident',
  border_delay: 'Border delay',
  other: 'Disruption',
}

export const typeLabel = (t: string) => TYPE_LABEL[t] ?? t.replace(/_/g, ' ')

export const LANG_LABEL: Record<string, string> = { pl: 'Polish', en: 'English', de: 'German', other: 'Other' }

export const SOURCE_LABEL: Record<string, string> = {
  ollama: 'Local AI · Qwen3 4B',
  anthropic: 'Claude',
  openai: 'OpenAI',
  rules: 'Rule engine',
}

/** Human place for the incident: what the driver said, else the vehicle's reported position. */
export function incidentPlace(inc: Incident): string {
  if (inc.location_text) return inc.location_text
  const pos = inc.impact?.basis.position
  if (pos) return pos.split(/[–—(]/)[0].trim()
  return inc.registration
}

export function shortPlace(inc: Incident): string {
  return incidentPlace(inc).split(/[,–—(]/)[0].trim()
}

export function delayLine(inc: Incident): string {
  if (inc.delay_minutes == null) return 'Estimate pending'
  return `${duration(inc.delay_minutes)} delayed`
}

const ACTION_TEXT: Record<string, string> = {
  incident_created: 'Incident logged from driver message',
  clarification_requested: 'Asked driver for a delay estimate',
  clarification_received: 'Driver sent a delay estimate',
  impact_analysed: 'Impact forecast calculated',
  recommendations_generated: 'Recovery options ranked',
  recovery_approved: 'Recovery approved',
  recovery_modified: 'Recovery approved with changes',
  recovery_rejected: 'Recovery rejected',
  duplicate_ignored: 'Duplicate webhook ignored',
  dispatch_run: 'Notifications delivered (simulated)',
  demo_reset: 'Demo data reset',
}

export function activityText(a: Activity): string {
  const base = ACTION_TEXT[a.action] ?? a.action.replace(/_/g, ' ')
  const ref = a.entity_type === 'incident' && a.entity_id ? ` · Incident ${pad2(a.entity_id)}` : ''
  return base + ref
}

export function activityTone(a: Activity): 'success' | 'warning' | 'neutral' | 'error' {
  if (a.action.startsWith('recovery_approved') || a.action === 'recovery_modified' || a.action === 'dispatch_run') return 'success'
  if (a.action === 'clarification_requested' || a.action === 'recovery_rejected') return 'warning'
  return 'neutral'
}

export const CHANNEL_LABEL: Record<Notification['channel'], string> = {
  email: 'Email',
  driver_app: 'Driver app',
  slack: 'Slack',
  sms: 'SMS',
}

export const STATUS_LABEL: Record<string, string> = {
  needs_clarification: 'Awaiting estimate',
  open: 'Open',
  analysed: 'Analysed',
  awaiting_approval: 'Needs decision',
  approved: 'Dispatched',
  rejected: 'Held',
  resolved: 'No impact',
  failed: 'Failed',
}
