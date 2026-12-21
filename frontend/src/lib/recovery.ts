import type { Incident, Recommendation, StopForecast, Vehicle } from './api'
import { eur } from './format'

type VehicleLookup = (id: number | null | undefined) => Vehicle | undefined

export function recUnit(rec: Recommendation, vehicleById: VehicleLookup): string {
  if (rec.action_type === 'reassign_shipment') return vehicleById(rec.replacement_vehicle_id)?.registration ?? 'Replacement unit'
  if (rec.action_type === 'reschedule_appointments') return 'New dock slots'
  return 'Keep current plan'
}

export const recLabel = (rec: Recommendation, vehicleById: VehicleLookup) =>
  `${recUnit(rec, vehicleById)} · ${eur(rec.estimated_cost_eur)}`

export function recBadge(rec: Recommendation, isTop: boolean): { text: string; tone: 'accent' | 'neutral' | 'muted' | 'error' } {
  if (!rec.feasible) return { text: 'Not feasible', tone: 'error' }
  if (isTop) return { text: 'Recommended', tone: 'accent' }
  if (rec.action_type === 'reschedule_appointments') return { text: 'Uncertain', tone: 'muted' }
  return { text: 'Alternative', tone: 'neutral' }
}

export function sortedOptions(inc: Incident): Recommendation[] {
  return [...inc.recommendations].sort((a, b) => Number(b.feasible) - Number(a.feasible) || a.rank - b.rank)
}

export function topOption(inc: Incident): Recommendation | undefined {
  const selected = inc.recommendations.find((r) => r.status === 'selected')
  return selected ?? sortedOptions(inc).find((r) => r.feasible && r.status === 'proposed') ?? sortedOptions(inc).find((r) => r.feasible)
}

/** One-line effect of a plan, phrased like the Stitch copy: "Cuts total lateness from 408 to 151 min". */
export function recEffect(rec: Recommendation, inc: Incident): string {
  const before = inc.impact?.summary.total_late_minutes ?? 0
  const after = rec.late_minutes_after
  if (rec.action_type === 'reschedule_appointments') return `Request later dock windows; ${after === 0 ? 'no late arrivals if accepted' : `${after} min late if accepted`}.`
  if (after > before) return `Raises total lateness from ${before} to ${after} min.`
  if (after === before) return `Keeps total lateness at ${before} min.`
  if (after === 0) return `Removes all ${before} min of lateness.`
  return `Cuts total lateness from ${before} to ${after} min, saving ${before - after} min.`
}

export function recCaveat(rec: Recommendation): { text: string; warn: boolean } | null {
  if (!rec.feasible) return { text: rec.infeasible_reasons.join(' · ') || 'Not feasible with current fleet.', warn: true }
  if (rec.action_type === 'reschedule_appointments') {
    const n = new Set(rec.customer_drafts.map((d) => d.customer)).size
    return { text: `Customer acceptance uncertain${n > 1 ? ` across ${n} accounts` : ''}.`, warn: true }
  }
  if (rec.action_type === 'absorb_delay') return { text: 'No extra cost beyond late penalties; customers are informed.', warn: false }
  if (rec.action_type === 'reassign_shipment') return { text: `Cost includes empty run, driver time and dispatch fee.`, warn: false }
  return null
}

/** Per-appointment lateness after a plan is applied, merged from the plan's forecasts. */
export function lateAfter(rec: Recommendation | undefined): Map<number, number> {
  const out = new Map<number, number>()
  if (!rec) return out
  const plan = (rec as unknown as { plan?: Record<string, { stops?: StopForecast[]; forecast?: { stops?: StopForecast[] } }> }).plan ?? {}
  const groups = [plan.incident_vehicle_forecast?.stops, plan.replacement?.forecast?.stops]
  for (const stops of groups) {
    for (const s of stops ?? []) if (s.appointment_id > 0) out.set(s.appointment_id, s.late_minutes)
  }
  return out
}

export function affectedStops(inc: Incident): StopForecast[] {
  return (inc.impact?.forecast.stops ?? []).filter((s) => s.late_minutes > 0)
}

export function customersAffected(inc: Incident): number {
  return new Set(affectedStops(inc).map((s) => s.customer_id)).size
}
