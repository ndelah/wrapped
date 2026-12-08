// Generative art for the cards. Everything is drawn from the card's art parameters with a
// seeded generator, so the screen, PNG and PDF exports all come from this one renderer.
import type { Art as ArtParams } from '../api'
import { rng } from './rng'

export const W = 630
export const H = 880

function noise2(seed: number) {
  const rand = rng(seed)
  const size = 256
  const grid = Array.from({ length: size * size }, () => rand())
  const at = (x: number, y: number) => grid[((y & 255) * size + (x & 255)) % grid.length]
  const smooth = (t: number) => t * t * (3 - 2 * t)
  return (x: number, y: number) => {
    const x0 = Math.floor(x)
    const y0 = Math.floor(y)
    const sx = smooth(x - x0)
    const sy = smooth(y - y0)
    const a = at(x0, y0) + (at(x0 + 1, y0) - at(x0, y0)) * sx
    const b = at(x0, y0 + 1) + (at(x0 + 1, y0 + 1) - at(x0, y0 + 1)) * sx
    return a + (b - a) * sy
  }
}

function weighted(rand: () => number, weights: number[]): number {
  const total = weights.reduce((a, b) => a + b, 0) || 1
  let r = rand() * total
  for (let i = 0; i < weights.length; i++) {
    r -= weights[i]
    if (r <= 0) return i
  }
  return weights.length - 1
}

/** Tree rings: one per month, from January at the centre outwards. */
export function Rings({ art, cx = W / 2, cy = 330, radius = 250 }: { art: ArtParams; cx?: number; cy?: number; radius?: number }) {
  const rand = rng(art.seed)
  const { accents, ink } = art.palette
  const main = accents[art.accent % accents.length]
  const step = (radius - 30) / 12
  const rings = art.rings.map((v, m) => {
    const base = 30 + m * step + step / 2
    const amp = 1.5 + v * step * 0.45 + rand() * 2
    const freq = 2 + Math.floor(rand() * 6)
    const phase = rand() * Math.PI * 2
    const pts: string[] = []
    for (let i = 0; i <= 144; i++) {
      const t = (i / 144) * Math.PI * 2
      const r = base + amp * Math.sin(freq * t + phase) + amp * 0.35 * Math.sin((freq + 3) * t)
      pts.push(`${(cx + r * Math.cos(t)).toFixed(1)},${(cy + r * Math.sin(t)).toFixed(1)}`)
    }
    return { d: `M${pts.join('L')}Z`, v }
  })
  return (
    <g>
      {rings.map((r, i) => (
        <path
          key={i}
          d={r.d}
          fill="none"
          stroke={r.v > 0.05 ? main : ink}
          strokeOpacity={r.v > 0.05 ? 0.35 + r.v * 0.65 : 0.18}
          strokeWidth={1.2 + r.v * 9}
          strokeLinejoin="round"
        />
      ))}
      {art.bursts.map((b, i) => {
        const a = (b.month / 12) * Math.PI * 2 - Math.PI / 2
        const r0 = radius + 8
        return (
          <g key={i} stroke={accents[b.accent % accents.length]} strokeWidth={3} strokeLinecap="round">
            {[-0.09, 0, 0.09].map((d, j) => (
              <line
                key={j}
                x1={cx + r0 * Math.cos(a + d)}
                y1={cy + r0 * Math.sin(a + d)}
                x2={cx + (r0 + 22 - Math.abs(d) * 80) * Math.cos(a + d)}
                y2={cy + (r0 + 22 - Math.abs(d) * 80) * Math.sin(a + d)}
              />
            ))}
          </g>
        )
      })}
    </g>
  )
}

/** Flow field for the cover: time runs left to right, busy months draw denser flow. */
export function Flow({ art, width = W, height = H }: { art: ArtParams; width?: number; height?: number }) {
  const rand = rng(art.seed)
  const n = noise2(art.seed ^ 0x9e3779b9)
  const { accents } = art.palette
  const forms = art.forms.length ? art.forms : [{ weight: 1, accent: 0, name: null }]
  const monthWeights = art.months.map((v) => 0.15 + v)
  const lines: { d: string; color: string; w: number; o: number }[] = []
  const count = 520
  for (let i = 0; i < count; i++) {
    const m = weighted(rand, monthWeights)
    let x = ((m + rand()) / 12) * width
    let y = rand() * height
    const f = forms[weighted(rand, forms.map((f) => f.weight))]
    const pts = [`${x.toFixed(1)},${y.toFixed(1)}`]
    const steps = 18 + Math.floor(rand() * 30)
    for (let s = 0; s < steps; s++) {
      const angle = n(x * 0.006, y * 0.006) * Math.PI * 3.2
      x += Math.cos(angle) * 6
      y += Math.sin(angle) * 6
      if (x < -20 || x > width + 20 || y < -20 || y > height + 20) break
      pts.push(`${x.toFixed(1)},${y.toFixed(1)}`)
    }
    lines.push({
      d: `M${pts.join('L')}`,
      color: accents[f.accent % accents.length],
      w: 0.8 + f.weight * 2.6,
      o: 0.25 + f.weight * 0.6,
    })
  }
  return (
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      {lines.map((l, i) => (
        <path key={i} d={l.d} stroke={l.color} strokeWidth={l.w} strokeOpacity={l.o} />
      ))}
      {art.bursts.map((b, i) => {
        const cx = ((b.month + 0.5) / 12) * width
        const cy = height * (0.25 + rng(art.seed + i)() * 0.4)
        return (
          <g key={`b${i}`} stroke={accents[b.accent % accents.length]} strokeWidth={2.5}>
            {Array.from({ length: 12 }, (_, k) => {
              const a = (k / 12) * Math.PI * 2
              return (
                <line key={k} x1={cx + 10 * Math.cos(a)} y1={cy + 10 * Math.sin(a)} x2={cx + 30 * Math.cos(a)} y2={cy + 30 * Math.sin(a)} />
              )
            })}
          </g>
        )
      })}
    </g>
  )
}

/** Ring clock for the rhythm card: 24 spokes, one per hour of the day. */
export function Clock({ art, cx = W / 2, cy = 330 }: { art: ArtParams; cx?: number; cy?: number }) {
  const hours = art.hours ?? []
  const { accents, ink } = art.palette
  const main = accents[art.accent % accents.length]
  const peak = hours.indexOf(Math.max(...hours))
  return (
    <g>
      <circle cx={cx} cy={cy} r={70} fill="none" stroke={ink} strokeOpacity={0.2} />
      {hours.map((v, h) => {
        const a = (h / 24) * Math.PI * 2 - Math.PI / 2
        const r1 = 80
        const r2 = 80 + 10 + v * 170
        return (
          <line
            key={h}
            x1={cx + r1 * Math.cos(a)}
            y1={cy + r1 * Math.sin(a)}
            x2={cx + r2 * Math.cos(a)}
            y2={cy + r2 * Math.sin(a)}
            stroke={h === peak ? main : ink}
            strokeOpacity={h === peak ? 1 : 0.25 + v * 0.6}
            strokeWidth={h === peak ? 14 : 9}
            strokeLinecap="round"
          />
        )
      })}
      {[0, 6, 12, 18].map((h) => {
        const a = (h / 24) * Math.PI * 2 - Math.PI / 2
        return (
          <text key={h} x={cx + 45 * Math.cos(a)} y={cy + 45 * Math.sin(a) + 7} textAnchor="middle" fontSize={18} fill={ink} fillOpacity={0.6}>
            {h}
          </text>
        )
      })}
    </g>
  )
}

/** Holo gradient for the archetype card. */
export function HoloDefs({ art, id }: { art: ArtParams; id: string }) {
  const a = art.palette.accents
  const angle = art.seed % 360
  return (
    <defs>
      <linearGradient id={id} gradientTransform={`rotate(${angle} 0.5 0.5)`}>
        {[...a, a[0]].map((c, i) => (
          <stop key={i} offset={`${(i / a.length) * 100}%`} stopColor={c} />
        ))}
      </linearGradient>
      <pattern id={`${id}-lines`} width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
        <rect width="7" height="14" fill="#ffffff" fillOpacity="0.12" />
      </pattern>
    </defs>
  )
}
