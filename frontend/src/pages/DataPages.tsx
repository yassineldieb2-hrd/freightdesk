import { useCallback, useEffect, useMemo, useState } from 'react'
import { DataPage, type Column } from '../components/DataPage'
import { Badge } from '../components/ui'
import { api, type ApiError, type Customer, type Shipment, type Vehicle } from '../lib/api'
import { eur, pad2, time } from '../lib/format'
import { affectedStops, lateAfter, topOption } from '../lib/recovery'
import { useIncident } from '../state/incident'

function useList<T>(fetcher: () => Promise<T[]>, deps: unknown[]) {
  const [rows, setRows] = useState<T[] | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const load = useCallback(() => {
    setError(null)
    fetcher().then(setRows).catch(setError)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(load, [load])
  return { rows, error, load }
}

const SHIP_STATUS: Record<Shipment['status'], { text: string; tone: 'success' | 'warning' | 'neutral' | 'muted' | 'accent' | 'error' }> = {
  planned: { text: 'Planned', tone: 'muted' },
  in_transit: { text: 'In transit', tone: 'neutral' },
  unloading: { text: 'Unloading', tone: 'neutral' },
  delivered: { text: 'Delivered', tone: 'success' },
  at_risk: { text: 'At risk', tone: 'warning' },
  reassigned: { text: 'Reassigned', tone: 'accent' },
  cancelled: { text: 'Cancelled', tone: 'error' },
}

export function ShipmentsPage() {
  const { incident } = useIncident()
  const { rows, error, load } = useList(api.shipments, [incident?.version, incident?.id])
  const stops = incident ? affectedStops(incident) : []
  const after = lateAfter(incident ? topOption(incident) : undefined)
  const lateBy = useMemo(() => {
    const m = new Map<number, { now: number; plan?: number }>()
    for (const s of stops) {
      const cur = m.get(s.shipment_id) ?? { now: 0 }
      cur.now = Math.max(cur.now, s.late_minutes)
      const a = after.get(s.appointment_id)
      if (a !== undefined) cur.plan = Math.max(cur.plan ?? 0, a)
      m.set(s.shipment_id, cur)
    }
    return m
  }, [stops, after])

  const columns: Column<Shipment>[] = [
    { key: 'ref', label: 'Shipment', render: (s) => <span className="font-semibold">{s.reference}<span className="block text-body-sm font-normal text-on-surface-muted">{s.registration ?? 'Unassigned'}</span></span> },
    { key: 'corridor', label: 'Corridor', render: (s) => <span className="text-on-surface-muted">{s.origin_name} → {s.destination_name}</span> },
    { key: 'customer', label: 'Customer', render: (s) => s.customer_name },
    {
      key: 'window', label: 'Next window', render: (s) => {
        const next = s.appointments.find((a) => a.status !== 'completed')
        return next ? <span className="text-on-surface-muted">{next.kind} {time(next.window_start)}–{time(next.window_end)}</span> : <span className="text-on-surface-muted">—</span>
      },
    },
    {
      key: 'status', label: 'Status', render: (s) => {
        const late = lateBy.get(s.id)
        if (late && incident && incident.status !== 'approved' && s.status !== 'reassigned') return <Badge tone="warning">At risk ({pad2(incident.id)})</Badge>
        const st = SHIP_STATUS[s.status]
        return <Badge tone={st.tone}>{st.text}</Badge>
      },
    },
    {
      key: 'late', label: 'Lateness', align: 'right', render: (s) => {
        const late = lateBy.get(s.id)
        if (!late) return <span className="text-on-surface-muted">0 min</span>
        return (
          <span className={late.plan === 0 ? 'text-success' : 'text-warning'}>
            {late.now} min{late.plan !== undefined && late.plan !== late.now ? <span className="text-on-surface-muted"> → {late.plan}</span> : null}
          </span>
        )
      },
    },
  ]

  return (
    <DataPage
      eyebrow="Corridor manifest · Demo data"
      title="Shipments"
      columns={columns}
      rows={rows}
      error={error}
      onRetry={load}
      rowKey={(s) => s.id}
      highlight={(s) => lateBy.has(s.id) && incident?.status === 'awaiting_approval'}
      empty="No shipments in the demo dataset."
    />
  )
}

const SLA_TONE: Record<Customer['sla_tier'], 'error' | 'accent' | 'muted'> = { critical: 'error', priority: 'accent', standard: 'muted' }

export function CustomersPage() {
  const { incident } = useIncident()
  const { rows, error, load } = useList(api.customers, [])
  const stops = incident ? affectedStops(incident) : []
  const affected = new Map<number, { slots: number; penalty: number; next: string }>()
  for (const s of stops) {
    const cur = affected.get(s.customer_id) ?? { slots: 0, penalty: 0, next: s.scheduled_at }
    cur.slots += 1
    cur.penalty += s.penalty_eur
    if (s.scheduled_at < cur.next) cur.next = s.scheduled_at
    affected.set(s.customer_id, cur)
  }
  const sorted = rows ? [...rows].sort((a, b) => Number(affected.has(b.id)) - Number(affected.has(a.id))) : null

  const columns: Column<Customer>[] = [
    { key: 'name', label: 'Account', render: (c) => <span className="font-semibold">{c.name}<span className="block text-body-sm font-normal text-on-surface-muted">{c.contact_name} · {c.city}, {c.country}</span></span> },
    { key: 'sla', label: 'SLA', render: (c) => <Badge tone={SLA_TONE[c.sla_tier]}>{c.sla_tier}</Badge> },
    { key: 'lang', label: 'Language', render: (c) => <span className="uppercase text-on-surface-muted">{c.language}</span> },
    { key: 'penalty', label: 'Penalty / h', align: 'right', render: (c) => eur(c.late_penalty_eur_per_hour) },
    {
      key: 'slots', label: 'Dock slots at risk', align: 'right', render: (c) => {
        const a = affected.get(c.id)
        if (!a) return <span className="text-on-surface-muted">—</span>
        return <span className="text-warning">{a.slots} · from {time(a.next)}<span className="block text-body-sm text-on-surface-muted">{eur(a.penalty)} exposure</span></span>
      },
    },
  ]

  return (
    <DataPage
      eyebrow="Affected accounts & dock slots · Demo data"
      title="Customers"
      columns={columns}
      rows={sorted}
      error={error}
      onRetry={load}
      rowKey={(c) => c.id}
      highlight={(c) => affected.has(c.id) && incident?.status === 'awaiting_approval'}
      empty="No customers in the demo dataset."
    />
  )
}

const VEHICLE_STATUS: Record<Vehicle['status'], { text: string; tone: 'success' | 'warning' | 'neutral' | 'muted' | 'error' }> = {
  available: { text: 'Available', tone: 'success' },
  on_route: { text: 'On route', tone: 'neutral' },
  unloading: { text: 'Unloading', tone: 'neutral' },
  broken_down: { text: 'Broken down', tone: 'error' },
  maintenance: { text: 'Maintenance', tone: 'muted' },
}

export function NetworkPage() {
  const { incident, vehicles, refresh } = useIncident()
  const [error, setError] = useState<ApiError | null>(null)
  const top = incident ? topOption(incident) : undefined
  const replacement = top?.replacement_vehicle_id
  const sorted = vehicles.length
    ? [...vehicles].sort((a, b) => Number(b.id === replacement) - Number(a.id === replacement) || Number(b.status === 'available') - Number(a.status === 'available'))
    : null

  const columns: Column<Vehicle>[] = [
    {
      key: 'reg', label: 'Unit', render: (v) => (
        <span className="font-semibold">
          {v.registration}
          {v.id === replacement && <Badge tone={incident?.status === 'approved' ? 'success' : 'accent'} className="ml-2 align-middle">{incident?.status === 'approved' ? 'Dispatched' : 'Recommended'}</Badge>}
          <span className="block text-body-sm font-normal text-on-surface-muted">{v.vehicle_type.replace(/_/g, ' ')} · {v.capacity_pallets} pallets</span>
        </span>
      ),
    },
    { key: 'loc', label: 'Position', render: (v) => <span className="text-on-surface-muted">{v.current_location}<span className="block text-body-sm">Home: {v.home_depot}</span></span> },
    { key: 'driver', label: 'Driver', render: (v) => v.driver_name ?? <span className="text-on-surface-muted">—</span> },
    { key: 'status', label: 'Status', render: (v) => <Badge tone={VEHICLE_STATUS[v.status].tone}>{VEHICLE_STATUS[v.status].text}</Badge> },
    { key: 'cost', label: 'Cost / km', align: 'right', render: (v) => eur(v.cost_per_km_eur, 2) },
  ]

  const available = vehicles.filter((v) => v.status === 'available').length

  return (
    <DataPage
      eyebrow="Available recovery units & hubs · Demo data"
      title="Network"
      columns={columns}
      rows={sorted}
      error={error}
      onRetry={() => { setError(null); refresh().catch(setError) }}
      rowKey={(v) => v.id}
      highlight={(v) => v.id === replacement}
      empty="No vehicles in the demo dataset."
      summary={
        <p className="text-body-md text-on-surface-muted">
          <span className="tabular text-on-surface">{available}</span> of <span className="tabular text-on-surface">{vehicles.length}</span> units free for recovery right now.
        </p>
      }
    />
  )
}
