import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import artworkPng from '../assets/city-corridor.png'
import artworkWebp from '../assets/city-corridor.webp'
import artworkSmall from '../assets/city-corridor-800.webp'
import type { Incident } from '../lib/api'
import { coverProjection, DEPOT, incidentProgress, project, ROUTE_D, type Projection } from '../lib/artwork'
import { shortPlace } from '../lib/format'
import { gsap, useGSAP } from '../lib/gsap'
import { firstVisit } from '../lib/motion'
import type { IncidentEvent } from '../state/incident'

interface Props {
  incident: Incident | null
  event: IncidentEvent | null
  variant: 'full' | 'card'
  /** Fires when the entrance sequence is far enough along for the text column to join in. */
  className?: string
}

type Pt = { x: number; y: number }

function useRouteGeometry(t: number) {
  const [geo, setGeo] = useState<{ point: Pt; ahead: string; behind: string; length: number } | null>(null)
  useLayoutEffect(() => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    svg.setAttribute('style', 'position:absolute;width:0;height:0;visibility:hidden')
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    path.setAttribute('d', ROUTE_D)
    svg.appendChild(path)
    document.body.appendChild(svg)
    const L = path.getTotalLength()
    const at = (s: number) => path.getPointAtLength(Math.max(0, Math.min(L, s)))
    const sample = (from: number, to: number) => {
      const n = Math.max(2, Math.round(((to - from) / L) * 120))
      let d = ''
      for (let i = 0; i <= n; i++) {
        const p = at(from + ((to - from) * i) / n)
        d += `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)} `
      }
      return d
    }
    const p = at(t * L)
    setGeo({ point: { x: p.x, y: p.y }, ahead: sample(t * L, L), behind: sample(0, t * L), length: L })
    svg.remove()
  }, [t])
  return geo
}

function useProjection(ref: React.RefObject<HTMLElement | null>, posX: number, posY: number) {
  const [proj, setProj] = useState<Projection | null>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const update = () => setProj(coverProjection(el.clientWidth, el.clientHeight, posX, posY))
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref, posX, posY])
  return proj
}

export function CityStage({ incident, event, variant, className = '' }: Props) {
  const full = variant === 'full'
  const root = useRef<HTMLDivElement>(null)
  const plane = useRef<HTMLDivElement>(null)
  const posX = full ? 1 : 0.72
  const posY = full ? 0.5 : 0.55
  const proj = useProjection(root, posX, posY)
  const t = incidentProgress(incident?.incident_type)
  const geo = useRouteGeometry(t)

  const status = incident?.status
  const recovered = status === 'approved'
  const calm = status === 'resolved'
  const held = status === 'rejected'
  const waiting = status === 'needs_clarification'
  const place = incident ? shortPlace(incident) : ''

  const marker = useMemo(() => (proj && geo ? project(proj, geo.point.x, geo.point.y) : null), [proj, geo])
  const depot = useMemo(() => (proj ? project(proj, DEPOT.x, DEPOT.y) : null), [proj])
  const recoveryD = geo ? `M${DEPOT.x} ${DEPOT.y} C ${DEPOT.x - 40} ${DEPOT.y - 60} ${geo.point.x + 60} ${geo.point.y + 70} ${geo.point.x} ${geo.point.y}` : ''

  const ready = Boolean(proj && geo)

  // ── Entrance choreography + ambient motion (GSAP). Reverted automatically on unmount.
  useGSAP(
    () => {
      if (!ready) return
      const mm = gsap.matchMedia()
      mm.add(
        { motion: '(prefers-reduced-motion: no-preference)', reduce: '(prefers-reduced-motion: reduce)', fine: '(hover: hover) and (pointer: fine)' },
        (ctx) => {
          const { motion, fine } = ctx.conditions as { motion: boolean; fine: boolean }
          const q = gsap.utils.selector(root)
          // Slight overscan so the tilted plane never shows its edges.
          if (full) gsap.set(plane.current, { scale: motion && fine ? 1.035 : 1, transformOrigin: '60% 50%' })
          if (!motion) {
            gsap.from(q('[data-stage-fade]'), { autoAlpha: 0, duration: 0.4, ease: 'power1.out' })
            return
          }
          const cinematic = full && firstVisit('fd:stage-entrance')
          const tl = gsap.timeline({ defaults: { ease: 'expo.out' } })
          if (cinematic) {
            tl.from(q('[data-plane]'), { scale: 1.14, autoAlpha: 0, filter: 'blur(10px)', duration: 1.6, clearProps: 'filter' }, 0)
              .from(q('[data-route-trace]'), { drawSVG: '0%', duration: 1.5, ease: 'power2.inOut' }, 0.45)
              .from(q('[data-route-ahead]'), { autoAlpha: 0, duration: 0.6, ease: 'power1.out' }, 1.5)
              .from(q('[data-marker]'), { scale: 0.4, autoAlpha: 0, duration: 0.7, ease: 'back.out(2.2)' }, 1.45)
              .from(q('[data-pin]'), { y: -14, autoAlpha: 0, duration: 0.8 }, 1.6)
          } else {
            tl.from(q('[data-plane]'), { scale: 1.06, autoAlpha: 0, duration: 0.7 }, 0)
              .from(q('[data-route-trace]'), { drawSVG: '0%', duration: 0.9, ease: 'power2.inOut' }, 0.1)
              .from(q('[data-marker], [data-pin]'), { scale: 0.7, autoAlpha: 0, duration: 0.5, ease: 'back.out(2)' }, 0.5)
          }

          // A signal light travels the corridor and stops at the incident: the truck is stuck here.
          if (geo && !recovered && !calm) {
            const comet = q('[data-comet]')[0]
            const behindEl = q('[data-route-behind]')[0] as unknown as SVGPathElement | undefined
            if (comet && behindEl) {
              gsap.set(comet, { autoAlpha: 0 })
              const loop = gsap.timeline({ repeat: -1, repeatDelay: 4.5, delay: cinematic ? 2.4 : 1 })
              loop
                .to(comet, { autoAlpha: 1, duration: 0.25 }, 0)
                .to(comet, { motionPath: { path: behindEl, align: behindEl, alignOrigin: [0.5, 0.5] }, duration: Math.max(0.8, 2.6 * t), ease: 'power1.inOut' }, 0)
                .to(comet, { autoAlpha: 0, duration: 0.35 }, '>-0.15')
            }
          }

          // Subtle depth: the paper city tilts toward the pointer; floating labels drift further.
          if (full && fine) {
            const el = root.current!
            const rx = gsap.quickTo(plane.current!, 'rotationX', { duration: 1.2, ease: 'power3.out' })
            const ry = gsap.quickTo(plane.current!, 'rotationY', { duration: 1.2, ease: 'power3.out' })
            const fx = gsap.quickTo(q('[data-float]'), 'x', { duration: 1.4, ease: 'power3.out' })
            const fy = gsap.quickTo(q('[data-float]'), 'y', { duration: 1.4, ease: 'power3.out' })
            const onMove = (e: PointerEvent) => {
              const r = el.getBoundingClientRect()
              const nx = (e.clientX - r.left) / r.width - 0.5
              const ny = (e.clientY - r.top) / r.height - 0.5
              rx(-ny * 2.2)
              ry(nx * 3.2)
              fx(nx * 14)
              fy(ny * 10)
            }
            const onLeave = () => { rx(0); ry(0); fx(0); fy(0) }
            window.addEventListener('pointermove', onMove)
            document.documentElement.addEventListener('pointerleave', onLeave)
            return () => {
              window.removeEventListener('pointermove', onMove)
              document.documentElement.removeEventListener('pointerleave', onLeave)
            }
          }
        },
      )
      return () => mm.revert()
    },
    { scope: root, dependencies: [ready, incident?.id, status, t], revertOnUpdate: true },
  )

  // ── Story beats driven by dispatcher actions.
  useGSAP(
    () => {
      if (!event || !ready || Date.now() - event.at > 4000) return
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
      const q = gsap.utils.selector(root)
      if (event.kind === 'approved') {
        gsap.timeline({ defaults: { ease: 'expo.out' } })
          .from(q('[data-depot]'), { scale: 0, autoAlpha: 0, duration: 0.6, ease: 'back.out(2.4)' }, 0.1)
          .from(q('[data-recovery]'), { drawSVG: '0%', duration: 1.3, ease: 'power2.inOut' }, 0.25)
          .from(q('[data-route-ahead]'), { drawSVG: '0%', duration: 1.1, ease: 'power2.inOut' }, 1.2)
          .from(q('[data-marker]'), { scale: 0.6, duration: 0.6, ease: 'back.out(3)' }, 1.3)
      } else if (event.kind === 'clarified' || event.kind === 'rejected') {
        gsap.fromTo(q('[data-marker]'), { scale: 1.25 }, { scale: 1, duration: 0.6, ease: 'back.out(3)' })
      }
    },
    { scope: root, dependencies: [event?.at, ready] },
  )

  const markerTone = recovered || calm ? 'success' : held ? 'ink' : waiting ? 'warning' : 'accent'

  return (
    <div ref={root} className={`relative overflow-hidden [perspective:1400px] ${className}`}>
      <div ref={plane} data-plane data-stage-fade className="absolute inset-0 [transform-style:preserve-3d] will-change-transform">
        <div className="absolute inset-0 [transform-style:preserve-3d]">
          <picture>
            <source type="image/webp" srcSet={`${artworkSmall} 800w, ${artworkWebp} 1600w`} sizes={full ? '100vw' : '(max-width: 768px) 100vw, 50vw'} />
            <img
              src={artworkPng}
              alt="Illustrative paper-craft city with the freight corridor highlighted in orange"
              className={`h-full w-full object-cover select-none ${full ? 'object-right' : 'object-[72%_55%]'}`}
              draggable={false}
              fetchPriority="high"
              decoding="async"
            />
          </picture>

          {proj && geo && (
            <svg className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
              <defs>
                <filter id={`glow-${variant}`} x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="3" />
                </filter>
              </defs>
              <g transform={`translate(${proj.ox} ${proj.oy}) scale(${proj.scale})`}>
                {/* bright signal line laid over the illustrated road */}
                <path d={ROUTE_D} fill="none" stroke="#FF7A33" strokeOpacity="0.35" strokeWidth="9" strokeLinecap="round" filter={`url(#glow-${variant})`} vectorEffect="non-scaling-stroke" data-route-trace />
                <path data-route-behind d={geo.behind} fill="none" stroke="#FFF4EC" strokeWidth={full ? 1.6 : 1.2} strokeLinecap="round" strokeDasharray="1 7" vectorEffect="non-scaling-stroke" opacity="0.95" />
                {/* downstream of the incident: disrupted (ink, flowing) or recovered (solid) */}
                {!calm && (
                  <path
                    d={geo.ahead}
                    fill="none"
                    stroke={recovered ? '#1B6B3A' : '#10100E'}
                    strokeOpacity={recovered ? 0.9 : 0.55}
                    strokeWidth={full ? 2 : 1.5}
                    strokeLinecap="round"
                    strokeDasharray={recovered ? undefined : '5 7'}
                    vectorEffect="non-scaling-stroke"
                    className={recovered ? '' : 'fd-flow'}
                    data-route-ahead
                  />
                )}
                {recovered && (
                  <path d={recoveryD} fill="none" stroke="#10100E" strokeWidth={full ? 2 : 1.5} strokeLinecap="round" vectorEffect="non-scaling-stroke" data-recovery />
                )}
                <circle r="7" fill="#FFF8F2" stroke="#FF5800" strokeWidth="2" vectorEffect="non-scaling-stroke" data-comet style={{ visibility: 'hidden' }} filter="drop-shadow(0 0 6px rgba(255,88,0,.8))" />
              </g>
            </svg>
          )}

          {recovered && depot && (
            <div data-depot className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: depot.x, top: depot.y }}>
              <span className="block h-3 w-3 rounded-full border-2 border-surface-elevated bg-primary shadow-[0_2px_6px_rgb(16_16_14/0.35)]" />
            </div>
          )}

          {marker && incident && (
            <div className="absolute" style={{ left: marker.x, top: marker.y, transform: 'translateZ(40px)' }}>
              <div data-float>
                <Marker tone={markerTone} pulse={!recovered && !calm && !held} small={!full} />
                <div data-pin className={`absolute bottom-full left-1/2 mb-3 flex -translate-x-1/2 flex-col items-center ${full ? '' : 'mb-2'}`}>
                  <span
                    className={`whitespace-nowrap rounded-full font-bold tracking-tight shadow-[0_6px_16px_-6px_rgb(16_16_14/0.45)] ${
                      full ? 'px-5 py-1.5 text-headline-md' : 'px-3.5 py-1 text-headline-sm'
                    } ${recovered || calm ? 'bg-primary text-on-primary' : 'bg-accent text-white'}`}
                  >
                    {place}
                  </span>
                  <span className={`h-0 w-0 border-x-transparent ${full ? 'border-x-[8px] border-t-[9px]' : 'border-x-[6px] border-t-[7px]'} ${recovered || calm ? 'border-t-primary' : 'border-t-accent'}`} />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function Marker({ tone, pulse, small }: { tone: 'accent' | 'warning' | 'success' | 'ink'; pulse: boolean; small: boolean }) {
  const color = { accent: 'bg-accent', warning: 'bg-warning', success: 'bg-success', ink: 'bg-primary' }[tone]
  const size = small ? 'h-3.5 w-3.5' : 'h-[18px] w-[18px]'
  return (
    <div data-marker className="relative -translate-x-1/2 -translate-y-1/2">
      {pulse && (
        <>
          <span className={`absolute inset-0 rounded-full ${color} animate-marker-pulse`} />
          <span className={`absolute inset-0 rounded-full ${color} animate-marker-pulse [animation-delay:1.2s]`} />
        </>
      )}
      <span className={`relative block ${size} rounded-full border-[3px] border-surface-elevated ${color} shadow-[0_3px_10px_-2px_rgb(16_16_14/0.5)]`} />
    </div>
  )
}
