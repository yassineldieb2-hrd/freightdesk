import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, type Driver, type Health, type Incident, type Scenario, type Vehicle } from '../lib/api'

export type Route = 'n8n' | 'api'
export type IncidentEvent = { kind: 'approved' | 'rejected' | 'clarified' | 'simulated'; at: number }

interface IncidentCtx {
  incident: Incident | null
  loading: boolean
  error: ApiError | null
  health: Health | null
  vehicles: Vehicle[]
  drivers: Driver[]
  event: IncidentEvent | null
  sheetOpen: boolean
  simulateOpen: boolean
  setSheetOpen: (v: boolean) => void
  setSimulateOpen: (v: boolean) => void
  refresh: () => Promise<Incident | null>
  reloadAll: () => Promise<void>
  runScenario: (id: Scenario['id'], route: Route, resetFirst: boolean) => Promise<Incident>
  sendEstimate: (minutes: number) => Promise<Incident>
  markEvent: (kind: IncidentEvent['kind']) => void
  vehicleById: (id: number | null | undefined) => Vehicle | undefined
}

const Ctx = createContext<IncidentCtx | null>(null)

const PRIORITY = ['awaiting_approval', 'needs_clarification', 'approved', 'rejected', 'analysed', 'open', 'resolved']

export function IncidentProvider({ children }: { children: ReactNode }) {
  const [incident, setIncident] = useState<Incident | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [vehicles, setVehicles] = useState<Vehicle[]>([])
  const [drivers, setDrivers] = useState<Driver[]>([])
  const [event, setEvent] = useState<IncidentEvent | null>(null)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [simulateOpen, setSimulateOpen] = useState(false)
  const idRef = useRef<number | null>(null)

  const load = useCallback(async (id: number) => {
    const inc = await api.incident(id)
    idRef.current = inc.id
    setIncident(inc)
    return inc
  }, [])

  const pickLatest = useCallback(async () => {
    const list = await api.incidents()
    if (!list.length) {
      idRef.current = null
      setIncident(null)
      return null
    }
    // Newest incident wins, unless an older one still needs a dispatcher.
    const newest = list[0]
    const open = list.find((i) => i.status === 'awaiting_approval' || i.status === 'needs_clarification')
    const chosen = PRIORITY.indexOf(newest.status) <= 1 || !open ? newest : open
    return load(chosen.id)
  }, [load])

  const reloadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [h, v, d] = await Promise.all([api.health(), api.vehicles(), api.drivers()])
      setHealth(h)
      setVehicles(v)
      setDrivers(d)
      await pickLatest()
    } catch (e) {
      setError(e as ApiError)
    } finally {
      setLoading(false)
    }
  }, [pickLatest])

  useEffect(() => {
    void reloadAll()
  }, [reloadAll])

  const refresh = useCallback(async () => {
    if (idRef.current == null) return pickLatest()
    const [inc, v] = await Promise.all([load(idRef.current), api.vehicles()])
    setVehicles(v)
    return inc
  }, [load, pickLatest])

  const markEvent = useCallback((kind: IncidentEvent['kind']) => setEvent({ kind, at: Date.now() }), [])

  const runScenario = useCallback(
    async (id: Scenario['id'], route: Route, resetFirst: boolean) => {
      let inc: Incident | null = null
      if (route === 'n8n') {
        const res = await api.simulateViaN8n(id, resetFirst)
        const newId = res.n8n_response?.incident_id
        inc = newId ? await load(newId) : await pickLatest()
      } else {
        const res = await api.simulateDirect(id, resetFirst)
        inc = res.incident ? await load(res.incident.id) : await pickLatest()
      }
      if (!inc) throw new ApiError(500, 'no_incident', 'The scenario ran but no incident was created.')
      const v = await api.vehicles()
      setVehicles(v)
      setEvent({ kind: 'simulated', at: Date.now() })
      return inc
    },
    [load, pickLatest],
  )

  const sendEstimate = useCallback(
    async (minutes: number) => {
      const current = incident
      if (!current) throw new ApiError(400, 'no_incident', 'No incident selected.')
      const phone = drivers.find((d) => d.full_name === current.driver_name)?.phone
      if (!phone) throw new ApiError(400, 'no_driver', 'The driver for this incident could not be found.')
      // Sent through the same intake as a real driver reply, so the backend merges it into the incident.
      const res = await api.createIncident({
        text: `Estimated delay is about ${minutes} minutes.`, sender_phone: phone, channel: 'dispatcher', analyse: true,
      })
      const fresh = await load(res.incident?.id ?? current.id)
      setEvent({ kind: 'clarified', at: Date.now() })
      return fresh
    },
    [incident, drivers, load],
  )

  const vehicleById = useCallback((id: number | null | undefined) => vehicles.find((v) => v.id === id), [vehicles])

  const value = useMemo<IncidentCtx>(
    () => ({
      incident, loading, error, health, vehicles, drivers, event, sheetOpen, simulateOpen,
      setSheetOpen, setSimulateOpen, refresh, reloadAll, runScenario, sendEstimate, markEvent, vehicleById,
    }),
    [incident, loading, error, health, vehicles, drivers, event, sheetOpen, simulateOpen, refresh, reloadAll, runScenario, sendEstimate, markEvent, vehicleById],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useIncident() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useIncident outside IncidentProvider')
  return c
}
