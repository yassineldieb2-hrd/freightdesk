// Geometry of the paper-craft city artwork (1600×900). The route path was traced from the
// artwork's own orange road and verified by overlaying it on the image, so SVG motion sits
// exactly on the illustrated route instead of floating near it.

export const ART_W = 1600
export const ART_H = 900

export const ROUTE_D =
  'M 522 686 C 535 662 562 652 600 642 L 700 611 C 800 598 880 591 932 581 C 970 571 967 530 977 502 ' +
  'C 989 468 1013 457 1062 443 L 1180 415 C 1232 403 1259 396 1266 372 C 1272 346 1257 304 1255 272 ' +
  'C 1254 250 1268 244 1298 236 L 1420 203 C 1440 197 1455 189 1462 177'

export const ROUTE_START = { x: 522, y: 686 }
export const ROUTE_END = { x: 1462, y: 177 }

/** Where along the illustrated corridor (0–1) an incident of this type is marked. Illustrative. */
export function incidentProgress(type: string | undefined): number {
  switch (type) {
    case 'unloading_delay':
    case 'loading_delay':
      return 0.06
    case 'breakdown':
    case 'accident':
      return 0.5
    case 'border_delay':
      return 0.86
    default:
      return 0.7
  }
}

/** Replacement depot sits off-route, behind the bridge; the recovery leg is drawn from here. */
export const DEPOT = { x: 1190, y: 560 }

export interface Projection {
  scale: number
  ox: number
  oy: number
  w: number
  h: number
}

/** Same math as CSS object-fit: cover + object-position: px% py%. */
export function coverProjection(w: number, h: number, posX = 1, posY = 0.5): Projection {
  const scale = Math.max(w / ART_W, h / ART_H)
  return { scale, ox: (w - ART_W * scale) * posX, oy: (h - ART_H * scale) * posY, w, h }
}

export const project = (p: Projection, x: number, y: number) => ({ x: p.ox + x * p.scale, y: p.oy + y * p.scale })
