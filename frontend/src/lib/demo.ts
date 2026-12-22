// DEMO MODE (mock). Used only when the app is built with VITE_DEMO=1, for the public portfolio site.
// There is no backend online: every answer below was recorded from the real FastAPI backend (local
// PostgreSQL + Ollama) by scripts/record_demo.py, and is replayed here with a small state machine so
// the full flow (simulate → review → approve or reject → recovery) can be clicked through.

type Payload = { ok: boolean; data?: unknown; error?: { code: string; message: string; details?: unknown } }
type Recording = { recordedAt: string; states: Record<string, Record<string, Payload>> }

export const DEMO = import.meta.env.VITE_DEMO === '1'

const KEY = 'fd-demo-state'
let recording: Promise<Recording> | null = null
let state = (typeof sessionStorage !== 'undefined' && sessionStorage.getItem(KEY)) || 'clear'

function setState(next: string) {
  state = next
  try {
    sessionStorage.setItem(KEY, next)
  } catch {
    /* private mode: state just won't survive a reload */
  }
}

function load(): Promise<Recording> {
  recording ??= fetch('/demo/recordings.json').then((r) => {
    if (!r.ok) throw new Error('Demo data missing')
    return r.json() as Promise<Recording>
  })
  return recording
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

const fail = (message: string): Payload => ({ ok: false, error: { code: 'demo_mode', message } })

/** Moves every timestamp forward by whole days, so the scenario happens "today" while the clock
 *  times stay identical to the ones written inside recorded messages. */
function shiftDates(p: Payload, recordedAt: string): Payload {
  const days = Math.floor((Date.now() - Date.parse(recordedAt)) / 86_400_000)
  if (days <= 0) return p
  const ms = days * 86_400_000
  const json = JSON.stringify(p).replace(
    /"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))"/g,
    (_, iso: string) => JSON.stringify(new Date(Date.parse(iso) + ms).toISOString()),
  )
  return JSON.parse(json) as Payload
}

export async function demoCall(method: 'GET' | 'POST', path: string, body?: unknown): Promise<Payload> {
  const rec = await load()
  const here = rec.states[state] ?? rec.states.clear
  const b = (body ?? {}) as Record<string, unknown>
  let out: Payload | undefined

  if (method === 'GET') {
    out = here[`GET ${path}`] ?? fail('This view is not part of the recorded demo.')
    await wait(120)
  } else if (path === '/demo/reset') {
    setState('clear')
    out = rec.states.clear['POST /demo/reset']
  } else if (path === '/simulate') {
    const scenario = String(b.scenario)
    const target = rec.states[scenario]
    if (!target) return fail('Unknown scenario.')
    await wait(scenario === 'uncertain_delay' ? 5500 : 7500) // the real run takes ~10 s with local AI
    setState(scenario)
    const sim = target['POST simulate'] as { ok: boolean; data: { incident: { id: number; status: string } } }
    out = b.via === 'n8n'
      ? { ok: true, data: { n8n_response: { incident_id: sim.data.incident.id, status: sim.data.incident.status } } }
      : sim
  } else if (/^\/incidents\/\d+\/approve$/.test(path)) {
    const next = `${state}|approved:${String(b.recommendation_id)}`
    if (!rec.states[next]) return fail('This option was not recorded for the demo.')
    await wait(600)
    setState(next)
    out = rec.states[next]['POST approve']
  } else if (path.startsWith('/notifications/dispatch')) {
    await wait(500)
    out = here['POST dispatch'] ?? { ok: true, data: { sent: [], failed: [] } }
  } else if (/^\/incidents\/\d+\/reject$/.test(path)) {
    const next = `${state}|rejected`
    if (!rec.states[next]) return fail('Rejecting was not recorded for this step.')
    await wait(500)
    setState(next)
    out = rec.states[next]['POST reject']
  } else if (path === '/incidents') {
    const minutes = Number(/(\d+)\s*minutes/.exec(String(b.text ?? ''))?.[1])
    const options = Object.keys(rec.states)
      .filter((k) => k.startsWith(`${state}|clarified:`) && !k.slice(state.length + 11).includes('|'))
      .map((k) => Number(k.slice(state.length + 11)))
      .sort((x, y) => x - y)
    const next = `${state}|clarified:${minutes}`
    if (!rec.states[next]) {
      return fail(`Demo mode has recorded answers for ${options.join(', ')} minutes. Try one of those.`)
    }
    await wait(3500)
    setState(next)
    out = rec.states[next]['POST create']
  } else {
    out = fail('This action is not part of the recorded demo.')
  }
  return shiftDates(out ?? fail('Not recorded.'), rec.recordedAt)
}
