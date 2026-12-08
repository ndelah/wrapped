// Generative art for the cards. Everything is drawn from the card's art parameters with a
// seeded generator, so the screen, PNG and PDF exports all come from this one renderer.
//
// With `anim`, the same drawing comes alive with CSS animations (see art.css): lines draw
// themselves in, rings breathe, light travels along the flow. Without it (exports, thumbnails)
// the output is the identical still image, so nothing animated ever leaks into a PNG or PDF.
import type { CSSProperties } from 'react'
import type { Art as ArtParams } from '../api'
import { rng } from './rng'

export const W = 630
export const H = 880

const s = (n: number) => `${n.toFixed(2)}s`

/** Props that make a shape draw itself in, starting after `delay` seconds. */
function draw(anim: boolean | undefined, delay: number, dur = 1.2): { className?: string; pathLength?: number; style?: CSSProperties } {
  if (!anim) return {}
  return { className: 'a-draw', pathLength: 1, style: { animationDelay: s(delay), animationDuration: s(dur) } }
}

/** A group that rotates/scales around (cx, cy), for breathing and spinning. */
function around(cx: number, cy: number, extra: CSSProperties = {}): CSSProperties {
  return { transformBox: 'view-box', transformOrigin: `${cx}px ${cy}px`, ...extra }
}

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

function Burst({ cx, cy, color, r0, r1, rays, anim, delay, width = 2.5 }: { cx: number; cy: number; color: string; r0: number; r1: number; rays: number; anim?: boolean; delay: number; width?: number }) {
  return (
    <g className={anim ? 'a-burst' : undefined} style={anim ? around(cx, cy, { animationDelay: s(delay) }) : undefined}>
      <g className={anim ? 'a-twinkle' : undefined} style={anim ? around(cx, cy, { animationDelay: s(delay + 0.8) }) : undefined} stroke={color} strokeWidth={width} strokeLinecap="round">
        {Array.from({ length: rays }, (_, k) => {
          const a = (k / rays) * Math.PI * 2
          return <line key={k} x1={cx + r0 * Math.cos(a)} y1={cy + r0 * Math.sin(a)} x2={cx + r1 * Math.cos(a)} y2={cy + r1 * Math.sin(a)} />
        })}
        {anim && <circle cx={cx} cy={cy} r={r0 * 0.5} fill={color} stroke="none" className="a-core" style={around(cx, cy)} />}
      </g>
    </g>
  )
}

/** Tree rings: one per month, from January at the centre outwards. */
export function Rings({ art, cx = W / 2, cy = 330, radius = 250, anim, delay = 0 }: { art: ArtParams; cx?: number; cy?: number; radius?: number; anim?: boolean; delay?: number }) {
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
    return { d: `M${pts.join('L')}Z`, v, spin: 7 + rand() * 9, dir: m % 2 ? 'alternate' : 'alternate-reverse' }
  })
  const ringsDone = delay + 0.2 + 12 * 0.08 + 0.9
  return (
    <g>
      {anim && (
        <circle cx={cx} cy={cy} r={radius * 0.95} fill={main} className="a-glow" style={around(cx, cy, { animationDelay: s(ringsDone - 0.6) })} />
      )}
      {rings.map((r, i) => (
        <g key={i} className={anim ? 'a-breathe' : undefined} style={anim ? around(cx, cy, { animationDuration: s(r.spin), animationDirection: r.dir, animationDelay: s(-i * 0.7) }) : undefined}>
          <path
            d={r.d}
            fill="none"
            stroke={r.v > 0.05 ? main : ink}
            strokeOpacity={r.v > 0.05 ? 0.35 + r.v * 0.65 : 0.18}
            strokeWidth={1.2 + r.v * 9}
            strokeLinejoin="round"
            strokeLinecap="round"
            {...draw(anim, delay + 0.2 + i * 0.08, 0.9 + r.v * 0.6)}
          />
          {anim && r.v > 0.55 && (
            <path d={r.d} fill="none" stroke="#ffffff" strokeOpacity={0.7} strokeWidth={1.4} strokeLinecap="round" pathLength={1} className="a-spark" style={{ animationDelay: s(ringsDone + i * 0.37), animationDuration: s(5 + (i % 4)) }} />
          )}
        </g>
      ))}
      {art.bursts.map((b, i) => {
        const a = (b.month / 12) * Math.PI * 2 - Math.PI / 2
        const r0 = radius + 22
        return <Burst key={i} cx={cx + r0 * Math.cos(a)} cy={cy + r0 * Math.sin(a)} color={accents[b.accent % accents.length]} r0={4} r1={13} rays={8} anim={anim} delay={ringsDone + i * 0.15} />
      })}
    </g>
  )
}

/** Flow field for the cover: time runs left to right, busy months draw denser flow. */
export function Flow({ art, width = W, height = H, anim, delay = 0, unfold = 2.4 }: { art: ArtParams; width?: number; height?: number; anim?: boolean; delay?: number; unfold?: number }) {
  const rand = rng(art.seed)
  const n = noise2(art.seed ^ 0x9e3779b9)
  const { accents } = art.palette
  const forms = art.forms.length ? art.forms : [{ weight: 1, accent: 0, name: null }]
  const monthWeights = art.months.map((v) => 0.15 + v)
  const lines: { d: string; color: string; w: number; o: number; x0: number; r: number }[] = []
  const count = 520
  for (let i = 0; i < count; i++) {
    const m = weighted(rand, monthWeights)
    let x = ((m + rand()) / 12) * width
    const x0 = x
    let y = rand() * height
    const f = forms[weighted(rand, forms.map((f) => f.weight))]
    const pts = [`${x.toFixed(1)},${y.toFixed(1)}`]
    const steps = 18 + Math.floor(rand() * 30)
    for (let st = 0; st < steps; st++) {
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
      x0,
      r: rand(),
    })
  }
  const tOf = (x: number) => delay + (Math.max(0, Math.min(width, x)) / width) * unfold
  return (
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      {lines.map((l, i) => (
        <path key={i} d={l.d} stroke={l.color} strokeWidth={l.w} strokeOpacity={l.o} {...draw(anim, tOf(l.x0) + l.r * 0.3, 1.1 + l.r * 0.8)} />
      ))}
      {anim &&
        lines
          .filter((_, i) => i % 5 === 0)
          .map((l, i) => (
            <path
              key={`p${i}`}
              d={l.d}
              stroke={l.color}
              strokeWidth={l.w + 1.6}
              pathLength={1}
              className="a-flowlight"
              style={{ animationDelay: `${s(delay + unfold + 0.6)}, ${s(-l.r * 6)}`, animationDuration: `1s, ${s(3.5 + l.r * 4)}` }}
            />
          ))}
      {art.bursts.map((b, i) => {
        const cx = ((b.month + 0.5) / 12) * width
        const cy = height * (0.25 + rng(art.seed + i)() * 0.4)
        return <Burst key={`b${i}`} cx={cx} cy={cy} color={accents[b.accent % accents.length]} r0={10} r1={30} rays={12} anim={anim} delay={tOf(cx) + 0.9} />
      })}
    </g>
  )
}

/** Ring clock for the rhythm card: 24 spokes, one per hour of the day. */
export function Clock({ art, cx = W / 2, cy = 330, anim, delay = 0 }: { art: ArtParams; cx?: number; cy?: number; anim?: boolean; delay?: number }) {
  const hours = art.hours ?? []
  const { accents, ink } = art.palette
  const main = accents[art.accent % accents.length]
  const peak = hours.indexOf(Math.max(...hours))
  const sweepEnd = delay + 0.3 + 24 * 0.045 + 0.6
  return (
    <g>
      {anim && <circle cx={cx} cy={cy} r={260} fill={main} className="a-glow" style={around(cx, cy, { animationDelay: s(sweepEnd - 0.4) })} />}
      <circle cx={cx} cy={cy} r={70} fill="none" stroke={ink} strokeOpacity={0.2} {...draw(anim, delay, 0.8)} />
      {hours.map((v, h) => {
        const a = (h / 24) * Math.PI * 2 - Math.PI / 2
        const r1 = 80
        const r2 = 80 + 10 + v * 170
        const isPeak = h === peak
        return (
          <line
            key={h}
            x1={cx + r1 * Math.cos(a)}
            y1={cy + r1 * Math.sin(a)}
            x2={cx + r2 * Math.cos(a)}
            y2={cy + r2 * Math.sin(a)}
            stroke={isPeak ? main : ink}
            strokeOpacity={isPeak ? 1 : 0.25 + v * 0.6}
            strokeWidth={isPeak ? 14 : 9}
            strokeLinecap="round"
            {...draw(anim, delay + 0.3 + h * 0.045, 0.6)}
          />
        )
      })}
      {anim && peak >= 0 && (
        <g className="a-peak" style={around(cx, cy, { animationDelay: s(sweepEnd) })}>
          {(() => {
            const a = (peak / 24) * Math.PI * 2 - Math.PI / 2
            const r2 = 80 + 10 + hours[peak] * 170
            return <circle cx={cx + (r2 + 18) * Math.cos(a)} cy={cy + (r2 + 18) * Math.sin(a)} r={7} fill={main} />
          })()}
        </g>
      )}
      {anim && (
        <line x1={cx} y1={cy} x2={cx} y2={cy - 64} stroke={main} strokeWidth={3} strokeLinecap="round" className="a-hand" style={around(cx, cy, { animationDelay: s(delay + 0.3) })} />
      )}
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
      <radialGradient id={`${id}-sheen`}>
        <stop offset="0%" stopColor="#ffffff" stopOpacity="0.55" />
        <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
      </radialGradient>
    </defs>
  )
}

/** The holo surface: a gradient that slowly turns, with a light sheen gliding over it. */
export function HoloSurface({ id, anim, bleed = 30 }: { id: string; anim?: boolean; bleed?: number }) {
  const big = Math.hypot(W, H) + 2 * bleed
  return (
    <g>
      <g className={anim ? 'a-holo' : undefined} style={anim ? around(W / 2, H / 2) : undefined}>
        <rect x={W / 2 - big / 2} y={H / 2 - big / 2} width={big} height={big} fill={`url(#${id})`} />
      </g>
      <g className={anim ? 'a-drift' : undefined}>
        <rect x={-bleed - 40} y={-bleed - 40} width={W + 2 * bleed + 80} height={H + 2 * bleed + 80} fill={`url(#${id}-lines)`} />
      </g>
      {anim && <ellipse cx={W / 2} cy={H / 2} rx={260} ry={420} fill={`url(#${id}-sheen)`} className="a-sheen" />}
    </g>
  )
}
