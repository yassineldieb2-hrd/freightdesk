// Marks from the Stitch export, kept as authored SVG (not icon-font stand-ins).

export function LogoMark({ size = 26, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={(size * 28) / 26} viewBox="0 0 26 28" fill="none" aria-hidden="true" className={className}>
      <path d="M2 2H24L18.5 9.5H9.5V12.5H19L14.5 18.5H9.5V26L2 28V2Z" fill="#FF5800" />
    </svg>
  )
}

export function TruckGlyph({ width = 34, className }: { width?: number; className?: string }) {
  return (
    <svg width={width} height={(width * 22) / 36} viewBox="0 0 36 22" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className}>
      <rect x="1.5" y="3" width="21" height="12" rx="1.5" />
      <path d="M22.5 7H29.5L34 11.5V15H22.5V7Z" />
      <circle cx="8" cy="17.5" r="2.5" fill="#FEFCFA" />
      <circle cx="28" cy="17.5" r="2.5" fill="#FEFCFA" />
    </svg>
  )
}

const BARS: [number, number][] = [
  [0, 2], [4, 1], [7, 3], [12, 1], [15, 2], [20, 4], [26, 1], [29, 2], [34, 3], [39, 1], [42, 2], [46, 1],
  [50, 3], [55, 2], [59, 1], [63, 4], [69, 1], [73, 2], [77, 3], [82, 1], [86, 2], [91, 3],
]

/** Decorative barcode; the bars stagger in once when `play` flips on. */
export function Barcode({ width = 96, className }: { width?: number; className?: string }) {
  return (
    <svg width={width} height={(width * 26) / 96} viewBox="0 0 96 26" fill="currentColor" aria-hidden="true" className={className}>
      {BARS.map(([x, w]) => (
        <rect key={x} data-bar x={x} y="0" width={w} height="26" />
      ))}
    </svg>
  )
}

export function Icon({ name, className }: { name: 'arrow' | 'close' | 'tune' | 'check' | 'hourglass' | 'refresh' | 'spark' | 'alert'; className?: string }) {
  const common = { width: 16, height: 16, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true, className }
  switch (name) {
    case 'arrow':
      return <svg {...common}><path d="M7 17 17 7M8 7h9v9" /></svg>
    case 'close':
      return <svg {...common}><path d="M6 6l12 12M18 6 6 18" /></svg>
    case 'tune':
      return <svg {...common}><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></svg>
    case 'check':
      return <svg {...common}><path d="m5 12.5 4.5 4.5L19 7.5" /></svg>
    case 'hourglass':
      return <svg {...common}><path d="M7 3h10M7 21h10M8 3c0 5 8 5 8 9s-8 4-8 9M16 3c0 5-8 5-8 9s8 4 8 9" /></svg>
    case 'refresh':
      return <svg {...common}><path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6" /></svg>
    case 'spark':
      return <svg {...common}><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18" /></svg>
    case 'alert':
      return <svg {...common}><path d="M12 8v5M12 16.5v.5" /><path d="M10.3 3.9 2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" /></svg>
  }
}
