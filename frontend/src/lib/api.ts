// Typed client for the FreightDesk FastAPI backend. All calls go through the Vite proxy (/api),
// which adds the X-API-Key header server-side, so no secret is shipped to the browser.
// In a VITE_DEMO=1 build (public portfolio site) calls are answered by recorded responses instead: see demo.ts.
import { DEMO, demoCall } from './demo'

export type IncidentStatus =
  | 'needs_clarification' | 'open' | 'analysed' | 'awaiting_approval'
  | 'approved' | 'rejected' | 'resolved' | 'failed'
export type Certainty = 'confirmed' | 'estimated' | 'unknown'
export type ActionType = 'absorb_delay' | 'reschedule_appointments' | 'reassign_shipment'

export interface StopForecast {
  appointment_id: number
  shipment_id: number
  shipment_reference: string
  customer_id: number
  customer_name: string
  kind: 'pickup' | 'delivery' | 'transshipment'
  location_name: string
  scheduled_at: string
  estimated_arrival: string
  window_end: string
  shift_minutes: number
  late_minutes: number
  status: 'on_time' | 'at_risk' | 'missed'
  penalty_eur: number
}

export interface Impact {
  calculated_at: string
  basis: { delay_minutes: number; delay_certainty: Certainty; vehicle_free_at: string; position: string; note: string }
  forecast: { stops: StopForecast[]; total_late_minutes: number; penalty_eur: number }
  summary: {
    stops_affected: number
    appointments_missed: number
    total_late_minutes: number
    estimated_penalties_eur: number
    downstream_customers: string[]
  }
}

export interface CustomerDraft {
  to: string
  subject: string
  body: string
  customer: string
  customer_id: number
  language: string
  is_estimate: boolean
  shipment_reference: string
  estimated_new_time?: string
}

export interface Recommendation {
  id: number
  incident_id: number
  rank: number
  action_type: ActionType
  title: string
  replacement_vehicle_id: number | null
  shipment_ids: number[]
  feasible: boolean
  infeasible_reasons: string[]
  estimated_cost_eur: number
  cost_breakdown: Record<string, number>
  late_minutes_after: number
  explanation: string
  customer_drafts: CustomerDraft[]
  status: 'proposed' | 'selected' | 'rejected' | 'superseded' | 'stale'
}

export interface Decision {
  id: number
  recommendation_id: number | null
  decision: 'approved' | 'modified' | 'rejected'
  decided_by: string
  reason: string | null
  created_at: string
}

export interface Notification {
  id: number
  incident_id: number | null
  channel: 'email' | 'driver_app' | 'slack' | 'sms'
  audience: 'customer' | 'driver' | 'dispatcher'
  recipient: string
  subject: string | null
  body: string
  language: string
  status: 'draft' | 'queued' | 'sent_simulated' | 'sent' | 'failed'
  delivery_mode: string
  created_at: string
  sent_at: string | null
}

export interface Incident {
  id: number
  status: IncidentStatus
  incident_type: string
  delay_minutes: number | null
  delay_certainty: Certainty
  location_text: string | null
  urgency: 'low' | 'medium' | 'high' | 'critical'
  language: string
  summary: string
  clarification_question: string | null
  extraction_source: string
  occurred_at: string
  created_at: string
  version: number
  vehicle_id: number
  registration: string
  driver_name: string
  shipment_reference: string | null
  driver_message: string
  impact: Impact | null
  recommendations: Recommendation[]
  decisions: Decision[]
  notifications: Notification[]
}

export interface IncidentListItem {
  id: number
  status: IncidentStatus
  incident_type: string
  delay_minutes: number | null
  urgency: string
  summary: string
  registration: string
  created_at: string
}

export interface Appointment {
  id: number
  kind: 'pickup' | 'delivery'
  location_name: string
  window_start: string
  window_end: string
  scheduled_at: string
  estimated_at: string | null
  status: 'scheduled' | 'at_risk' | 'missed' | 'rescheduled' | 'completed'
}

export interface Shipment {
  id: number
  reference: string
  customer_id: number
  customer_name: string
  vehicle_id: number | null
  registration: string | null
  origin_name: string
  destination_name: string
  weight_kg: number
  pallets: number
  cargo_description: string
  status: 'planned' | 'in_transit' | 'unloading' | 'delivered' | 'at_risk' | 'reassigned' | 'cancelled'
  appointments: Appointment[]
}

export interface Vehicle {
  id: number
  registration: string
  vehicle_type: string
  capacity_kg: number
  capacity_pallets: number
  home_depot: string
  current_location: string
  status: 'available' | 'on_route' | 'unloading' | 'broken_down' | 'maintenance'
  cost_per_km_eur: number
  driver_name: string | null
  driver_status: string | null
}

export interface Customer {
  id: number
  code: string
  name: string
  country: string
  city: string
  language: string
  contact_name: string
  sla_tier: 'standard' | 'priority' | 'critical'
  late_penalty_eur_per_hour: number
}

export interface Activity {
  id: number
  entity_type: string
  entity_id: number | null
  action: string
  actor: string
  details: unknown
  created_at: string
}

export interface Driver {
  id: number
  full_name: string
  phone: string
  language: string
  registration: string | null
}

export interface Scenario {
  id: 'warehouse_delay' | 'breakdown' | 'uncertain_delay'
  title: string
  phone: string
  message: string
}

export interface Health {
  status: string
  database: string
  ai_provider: string
  notifications_mode: string
}

export class ApiError extends Error {
  status: number
  code: string
  details: unknown
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

async function call<T>(method: 'GET' | 'POST', path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  if (DEMO) {
    const payload = await demoCall(method, path, body)
    if (!payload.ok) {
      const err = payload.error ?? { code: 'demo_mode', message: 'Not available in demo mode' }
      throw new ApiError(400, err.code, err.message, err.details)
    }
    return payload.data as T
  }
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'network', 'The FreightDesk API is not reachable. Start it with .\\scripts\\dev.ps1 api')
  }
  let payload: { ok: boolean; data?: T; error?: { code: string; message: string; details?: unknown } }
  try {
    payload = await res.json()
  } catch {
    throw new ApiError(res.status, 'bad_response', `Unexpected response (${res.status}) from the API`)
  }
  if (!res.ok || !payload.ok) {
    const err = payload.error ?? { code: 'unknown', message: `Request failed (${res.status})` }
    throw new ApiError(res.status, err.code, err.message, err.details)
  }
  return payload.data as T
}

export const api = {
  health: () => call<Health>('GET', '/health'),
  incidents: (status?: string) => call<IncidentListItem[]>('GET', `/incidents${status ? `?status=${status}` : ''}`),
  incident: (id: number) => call<Incident>('GET', `/incidents/${id}`),
  createIncident: (body: { text: string; sender_phone?: string; external_id?: string; channel?: string; analyse?: boolean }) =>
    call<{ duplicate: boolean; clarified: boolean; incident: Incident | null }>('POST', '/incidents', body),
  impact: (id: number) => call<Impact>('POST', `/incidents/${id}/impact`),
  recommend: (id: number) => call<Recommendation[]>('POST', `/incidents/${id}/recommendations`),
  approve: (id: number, body: { decided_by: string; recommendation_id?: number; expected_version?: number; reason?: string }) =>
    call<{ decision: string; recommendation_id: number; incident: Incident }>('POST', `/incidents/${id}/approve`, body),
  reject: (id: number, body: { decided_by: string; reason?: string; recommendation_id?: number }) =>
    call<unknown>('POST', `/incidents/${id}/reject`, body),
  dispatch: (incidentId?: number) =>
    call<{ sent: number[]; failed: number[] }>('POST', `/notifications/dispatch${incidentId ? `?incident_id=${incidentId}` : ''}`),
  notifications: (incidentId?: number) =>
    call<Notification[]>('GET', `/notifications${incidentId ? `?incident_id=${incidentId}` : ''}`),
  activity: (q: { entity_type?: string; entity_id?: number; limit?: number } = {}) => {
    const p = new URLSearchParams()
    if (q.entity_type) p.set('entity_type', q.entity_type)
    if (q.entity_id !== undefined) p.set('entity_id', String(q.entity_id))
    p.set('limit', String(q.limit ?? 30))
    return call<Activity[]>('GET', `/activity?${p}`)
  },
  vehicles: () => call<Vehicle[]>('GET', '/vehicles'),
  shipments: () => call<Shipment[]>('GET', '/shipments'),
  customers: () => call<Customer[]>('GET', '/customers'),
  scenarios: () => call<Scenario[]>('GET', '/simulate/scenarios'),
  simulateViaN8n: (scenario: Scenario['id'], resetFirst: boolean) =>
    call<{ n8n_response: { incident_id?: number; status?: string } }>('POST', '/simulate', {
      scenario, via: 'n8n', reset_first: resetFirst,
    }),
  simulateDirect: (scenario: Scenario['id'], resetFirst: boolean) =>
    call<{ duplicate: boolean; incident: Incident | null }>('POST', '/simulate', {
      scenario, via: 'api', reset_first: resetFirst,
    }),
  drivers: () => call<Driver[]>('GET', '/drivers'),
  reset: () => call<unknown>('POST', '/demo/reset'),
}
