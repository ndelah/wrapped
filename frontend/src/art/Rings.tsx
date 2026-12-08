import { useMemo } from 'react'
import { rng, hashString } from './rng'

// Placeholder for the card art system: twelve tree rings, one per month,
// wobbled by a seeded generator. Real ring data arrives from the year model in later phases.
const PALETTE = ['#ff5a36', '#ffb000', '#2bd9a0', '#3a7bff', '#c04bff']

export function Rings({ seed, size = 320 }: { seed: string; size?: number }) {
  const paths = useMemo(() => {
    const rand = rng(hashString(seed))
    const c = size / 2
    return Array.from({ length: 12 }, (_, m) => {
      const base = 18 + m * ((c - 26) / 12)
      const amp = 2 + rand() * 7
      const freq = 3 + Math.floor(rand() * 5)
      const phase = rand() * Math.PI * 2
      const pts = Array.from({ length: 121 }, (_, i) => {
        const t = (i / 120) * Math.PI * 2
        const r = base + amp * Math.sin(freq * t + phase)
        return `${(c + r * Math.cos(t)).toFixed(1)},${(c + r * Math.sin(t)).toFixed(1)}`
      })
      return { d: `M${pts.join('L')}Z`, color: PALETTE[Math.floor(rand() * PALETTE.length)] }
    })
  }, [seed, size])

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Year rings">
      {paths.map((p, i) => (
        <path key={i} d={p.d} fill="none" stroke={p.color} strokeWidth={2.2} opacity={0.9} />
      ))}
    </svg>
  )
}
