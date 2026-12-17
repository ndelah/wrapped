// "Solaris gradient club" card faces: grainy gradient fields (see art/solaris.ts) with quiet,
// technical typography, like a series of club or observatory posters. Two layouts: full bleed
// (light text over a darkened lower third) and framed (an inset panel on cream paper, spaced
// capitals below). Same card data as the generative design; only the drawing differs.
import { createContext, useContext, useEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import type { Card as CardT } from '../api'
import { H, W } from '../art/Art'
import { grainPattern, rampColor, renderField, solarisRamp, type FieldSpec, type Motif, type Ramp } from '../art/solaris'
import { coverTag } from '../sets'
import { wrap } from './text'

const FONT = "Inter, 'Helvetica Neue', 'DejaVu Sans', Arial, sans-serif"
const MONO = "'JetBrains Mono', 'IBM Plex Mono', 'DejaVu Sans Mono', Menlo, monospace"
const BLEED = 30
const PAPER = '#f2eadb'
const DARK_INK = '#17110c'
const LIGHT_INK = '#fff6ea'
const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

// The fact cards cycle through these, so a set reads as a varied series.
const CYCLE: Motif['kind'][] = ['eclipse', 'liquid', 'rays', 'arcs', 'sun', 'bands']

type Ctx = { card: CardT; ramp: Ramp; anim?: boolean; hires?: boolean; uid: string }

const fmtNum = (v: unknown) => {
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v ?? '')
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  return Number.isInteger(n) ? n.toLocaleString('en-US') : n.toFixed(1)
}
const argmax = (xs: number[]) => xs.reduce((best, v, i) => (v > xs[best] ? i : best), 0)
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0)

function Lines({ lines, x, y, size, lh = 1.16, ...rest }: { lines: string[]; x: number; y: number; size: number; lh?: number } & Record<string, unknown>) {
  return (
    <text x={x} y={y} fontSize={size} {...rest}>
      {lines.map((l, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : size * lh}>
          {l}
        </tspan>
      ))}
    </text>
  )
}

function In({ anim, delay, children, kind = 'a-rise' }: { anim?: boolean; delay: number; children: ReactNode; kind?: string }) {
  if (!anim) return <g>{children}</g>
  return (
    <g className={kind} style={{ animationDelay: `${delay.toFixed(2)}s` }}>
      {children}
    </g>
  )
}

function motifFor(kind: Motif['kind'], card: CardT): Motif {
  const { art } = card
  const rings = art.rings.length ? art.rings : art.months
  const peak = argmax(rings)
  switch (kind) {
    case 'sun':
      return { kind, x: 0.22 + (peak / 11) * 0.56, y: 0.3, r: 0.2 + mean(rings) * 0.16 }
    case 'eclipse':
      return { kind, r: 0.56 + mean(rings) * 0.08 }
    case 'bands':
      return { kind, values: rings }
    case 'liquid':
      return { kind, zoom: 1.15 + (art.seed % 5) * 0.08 }
    case 'rays':
      return { kind, count: 9 + art.bursts.length * 2 }
    case 'arcs':
      return { kind, width: 0.06 + mean(rings) * 0.05 }
  }
}

/** True inside a card that should loop its light (app views only; exports stay still). */
const LiveCtx = createContext(false)

const origin = (x: number, y: number): CSSProperties => ({ transformBox: 'view-box', transformOrigin: `${x}px ${y}px` })
const delay = (s: number): CSSProperties => ({ animationDelay: `${s.toFixed(2)}s` })

/**
 * Looping light over a gradient field, drawn from the same motif: suns pulse and send out
 * ripples, eclipse and arc rims carry a travelling highlight, light bands swell like an
 * equaliser, liquid fields flow, rays shimmer. Transforms and opacity only, so it stays cheap.
 */
function Live({ spec, href, x, y, w, h, bleed, uid }: { spec: FieldSpec; href: string; x: number; y: number; w: number; h: number; bleed: number; uid: string }) {
  const s = spec.ramp.stops
  const m = spec.motif
  const phase = (spec.seed % 97) / 97 // so a grid of cards does not pulse in step
  const P = (u: number, v: number) => [x + u * w, y + v * w] as const // field units: v is in widths
  const A = h / w
  const img = (cls: string, o: CSSProperties, opacity: number) => (
    <image className={cls} href={href} x={x - bleed} y={y - bleed} width={w + 2 * bleed} height={h + 2 * bleed} preserveAspectRatio="none" opacity={opacity} style={{ ...o, mixBlendMode: 'screen', ...delay(-phase * 10) }} />
  )
  const glow = (cx: number, cy: number, r: number, k = 0) => (
    <g key={`g${k}`}>
      <defs>
        <radialGradient id={`${uid}-lg${k}`}>
          <stop offset="0%" stopColor={s[6]} stopOpacity={0.9} />
          <stop offset="35%" stopColor={s[5]} stopOpacity={0.45} />
          <stop offset="100%" stopColor={s[4]} stopOpacity={0} />
        </radialGradient>
      </defs>
      <circle className="l-glow" cx={cx} cy={cy} r={r} fill={`url(#${uid}-lg${k})`} style={{ ...origin(cx, cy), ...delay(-phase * 4.5 - k * 1.3), mixBlendMode: 'screen' }} />
    </g>
  )
  const ring = (cx: number, cy: number, r: number, k: number, dir = 1) => {
    const c = 2 * Math.PI * r
    return (
      <g key={`r${k}`} className={dir > 0 ? 'l-ring' : 'l-ring rev'} style={{ ...origin(cx, cy), ...delay(-phase * 16 - k * 3) }}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={s[5]} strokeOpacity={0.3} strokeWidth={30} strokeDasharray={`${c * 0.16} ${c * 0.84}`} strokeLinecap="round" style={{ mixBlendMode: 'screen' }} />
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={s[6]} strokeOpacity={1} strokeWidth={7} strokeDasharray={`${c * 0.1} ${c * 0.9}`} strokeLinecap="round" style={{ mixBlendMode: 'screen' }} />
      </g>
    )
  }
  const ripples = (cx: number, cy: number, r: number) =>
    [0, 1, 2].map((k) => (
      <circle key={`w${k}`} className="l-ripple" cx={cx} cy={cy} r={r} fill="none" stroke={s[6]} strokeWidth={3} style={{ ...origin(cx, cy), ...delay(-phase * 6 - k * 2), mixBlendMode: 'screen' }} />
    ))
  switch (m.kind) {
    case 'sun': {
      const [cx, cy] = P(m.x, m.y)
      const r = m.r * w
      return <>{glow(cx, cy, r * 1.9)}{ripples(cx, cy, r * 0.9)}</>
    }
    case 'eclipse': {
      const R = (m.r ?? 0.6) * w
      const [ax, ay] = P(0.5, -0.14)
      const [bx, by] = P(0.5, A + 0.14)
      return <>{ring(ax, ay, R, 0)}{ring(bx, by, R, 1, -1)}{glow(x + w / 2, y + h / 2, w * 0.45)}</>
    }
    case 'arcs': {
      const [ax, ay] = P(1.55, 0.3)
      const [bx, by] = P(-0.55, A - 0.3)
      return <>{ring(ax, ay, 0.95 * w, 0, -1)}{ring(bx, by, 0.95 * w, 1)}</>
    }
    case 'bands':
      return (
        <>
          {img('l-bandsglow', origin(x + w / 2, y + h), 0.35)}
          <defs>
            <linearGradient id={`${uid}-shaft`} x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor={s[6]} stopOpacity={0} />
              <stop offset="50%" stopColor={s[6]} stopOpacity={0.5} />
              <stop offset="100%" stopColor={s[6]} stopOpacity={0} />
            </linearGradient>
          </defs>
          <rect className="l-shaft" x={x - w * 0.12} y={y} width={w * 0.12} height={h} fill={`url(#${uid}-shaft)`} style={{ mixBlendMode: 'screen', ...delay(-phase * 9) }} />
        </>
      )
    case 'liquid':
      return img('l-liquid2', origin(x + w / 2, y + h / 2), 0.45)
    case 'rays': {
      const [cx, cy] = P(0.5, A * 0.86)
      const rd = (m.dome ?? 0.42) * w
      return <>{img('l-rays', origin(cx, cy), 0.55)}{glow(cx, cy - rd, rd * 0.9)}{ripples(cx, cy, rd * 1.02)}</>
    }
  }
}

const FIELD_MOTION: Record<Motif['kind'], string> = { sun: 'l-breathe', eclipse: 'l-breathe', arcs: 'l-breathe', bands: 'l-bands', liquid: 'l-liquid', rays: 'l-breathe' }

/** The gradient field as an embedded image, `w` x `h` units at (x, y), plus bleed. */
function Field({ spec, x = 0, y = 0, w = W, h = H, bleed = BLEED, hires, anim, clip }: { spec: FieldSpec; x?: number; y?: number; w?: number; h?: number; bleed?: number; hires?: boolean; anim?: boolean; clip?: string }) {
  const live = useContext(LiveCtx)
  const href = renderField(spec, w, h, bleed, hires ? 1.45 : 1)
  const motion = live ? FIELD_MOTION[spec.motif.kind] : anim ? 'a-sol' : undefined
  const center = spec.motif.kind === 'bands' ? origin(x + w / 2, y + h) : origin(x + w / 2, y + h / 2)
  const uid = `lv-${spec.seed}-${Math.round(x)}-${Math.round(w)}-${spec.motif.kind}`
  return (
    <g clipPath={clip ? `url(#${clip})` : undefined}>
      <g className={motion} style={motion ? { ...center, ...(live ? delay(-((spec.seed % 89) / 89) * 12) : {}) } : undefined}>
        <image href={href} x={x - bleed} y={y - bleed} width={w + 2 * bleed} height={h + 2 * bleed} preserveAspectRatio="none" />
      </g>
      {live && <Live spec={spec} href={href} x={x} y={y} w={w} h={h} bleed={bleed} uid={uid} />}
    </g>
  )
}

/** A slow foil sweep across the whole card, plus a flicker in the film grain. */
function Shine({ uid, seed }: { uid: string; seed: number }) {
  return (
    <g pointerEvents="none">
      <defs>
        <linearGradient id={`${uid}-shine`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#fff6ea" stopOpacity={0} />
          <stop offset="45%" stopColor="#fff6ea" stopOpacity={0.05} />
          <stop offset="50%" stopColor="#fff6ea" stopOpacity={0.22} />
          <stop offset="55%" stopColor="#fff6ea" stopOpacity={0.05} />
          <stop offset="100%" stopColor="#fff6ea" stopOpacity={0} />
        </linearGradient>
      </defs>
      <g transform={`rotate(18 ${W / 2} ${H / 2})`}>
        <rect className="l-shine" x={-W * 0.6} y={-H * 0.4} width={W * 0.6} height={H * 1.8} fill={`url(#${uid}-shine)`} style={{ mixBlendMode: 'screen', ...delay(-((seed % 53) / 53) * 9) }} />
      </g>
    </g>
  )
}

function Grain({ uid, opacity = 1 }: { uid: string; opacity?: number }) {
  const live = useContext(LiveCtx)
  const tile = grainPattern()
  if (!tile) return null
  return (
    <>
      <defs>
        <pattern id={`${uid}-grain`} width={120} height={120} patternUnits="userSpaceOnUse">
          <image href={tile} width={120} height={120} />
        </pattern>
      </defs>
      <g className={live ? 'l-grain' : undefined}>
        <rect x={-BLEED - 60} y={-BLEED - 60} width={W + 2 * BLEED + 120} height={H + 2 * BLEED + 120} fill={`url(#${uid}-grain)`} opacity={opacity} />
      </g>
    </>
  )
}

/** Top strip of small mono labels: number, series name, year. */
function Meta({ card, ink, anim, y = 52, x0 = 44, x1 = W - 44 }: { card: CardT; ink: string; anim?: boolean; y?: number; x0?: number; x1?: number }) {
  const n = card.number ? String(card.number).padStart(2, '0') : '00'
  return (
    <In anim={anim} kind="a-fade" delay={0.3}>
      <g fontFamily={MONO} fontSize={13} letterSpacing={1.5} fill={ink}>
        <text x={x0} y={y} fontSize={22} fontFamily={FONT} fontWeight={500}>
          {n}
        </text>
        <text x={(x0 + x1) / 2} y={y - 4} textAnchor="middle" fillOpacity={0.85}>
          SOLARIS GRADIENT CLUB
        </text>
        <text x={x1} y={y} fontSize={22} fontFamily={FONT} fontWeight={500} textAnchor="end">
          {card.year}
        </text>
      </g>
    </In>
  )
}

/** A coordinate readout built from the card's own data: busiest month and average intensity. */
function Readout({ card, ink, x, y, anchor = 'start' }: { card: CardT; ink: string; x: number; y: number; anchor?: 'start' | 'end' }) {
  const rings = card.art.rings.length ? card.art.rings : card.art.months
  const peak = argmax(rings)
  return (
    <g fontFamily={MONO} fontSize={11.5} letterSpacing={1} fill={ink} fillOpacity={0.75} textAnchor={anchor}>
      <text x={x} y={y}>{`( ${MONTHS[peak]} , ${(rings[peak] ?? 0).toFixed(2)} )`}</text>
      <text x={x} y={y + 16}>↓</text>
      <text x={x} y={y + 32}>{`( AVG , ${mean(rings).toFixed(2)} )`}</text>
    </g>
  )
}

function Footer({ card, ink }: { card: CardT; ink: string }) {
  return (
    <g fontFamily={MONO} fontSize={13} letterSpacing={2} fill={ink} fillOpacity={0.7}>
      <text x={44} y={H - 34}>{card.back.label}</text>
      <text x={W - 44} y={H - 34} textAnchor="end">
        WRAPPED
      </text>
    </g>
  )
}

/** Light text over a darkened lower third. */
function FullBleed({ ctx, motif, nameLine }: { ctx: Ctx; motif: Motif; nameLine?: string }) {
  const { card, ramp, anim, hires } = ctx
  const spec: FieldSpec = { motif, seed: card.art.seed, ramp, shade: { from: 0.55, to: 0.86, amount: 0.82 } }
  const line = nameLine ?? card.back.line
  return (
    <>
      <Field spec={spec} hires={hires} anim={anim} />
      <Meta card={card} ink={LIGHT_INK} anim={anim} />
      <Readout card={card} ink={LIGHT_INK} x={W - 44} y={100} anchor="end" />
      <In anim={anim} delay={0.9}>
        <text x={44} y={620} fontFamily={MONO} fontSize={15} letterSpacing={4} fill={LIGHT_INK} fillOpacity={0.8}>
          {(card.back.title || '').toUpperCase()}
        </text>
      </In>
      <In anim={anim} delay={1.1}>
        <Lines lines={wrap(line, nameLine ? 16 : 24, nameLine ? 2 : 4)} x={44} y={nameLine ? 690 : 674} size={nameLine ? 60 : 42} fill={LIGHT_INK} fontWeight={nameLine ? 900 : 800} letterSpacing={-0.8} />
      </In>
      <Footer card={card} ink={LIGHT_INK} />
    </>
  )
}

const spaced = (s: string, n = 26) => s.toUpperCase().slice(0, n).replace(/ /g, '\u2003')

/** An inset gradient panel on cream paper, with spaced capitals and hex swatches below. */
function Framed({ ctx, motif, children }: { ctx: Ctx; motif: Motif; children?: ReactNode }) {
  const { card, ramp, anim, hires, uid } = ctx
  const px = 34
  const py = 34
  const pw = W - 68
  const ph = 520
  const spec: FieldSpec = { motif, seed: card.art.seed, ramp }
  return (
    <>
      <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={PAPER} />
      <defs>
        <clipPath id={`${uid}-panel`}>
          <rect x={px} y={py} width={pw} height={ph} />
        </clipPath>
      </defs>
      <Field spec={spec} x={px} y={py} w={pw} h={ph} bleed={0} hires={hires} anim={anim} clip={`${uid}-panel`} />
      <Meta card={card} ink={LIGHT_INK} anim={anim} y={py + 36} x0={px + 20} x1={px + pw - 20} />
      <In anim={anim} kind="a-fade" delay={0.8}>
        <text x={W / 2} y={py + ph + 34} textAnchor="middle" fontFamily={FONT} fontSize={14} letterSpacing={7} fill={DARK_INK} fontWeight={600}>
          {spaced(card.back.title || 'Solaris')}
        </text>
        <line x1={44} x2={W - 44} y1={py + ph + 48} y2={py + ph + 48} stroke={DARK_INK} strokeOpacity={0.25} />
      </In>
      {children ?? (
        <In anim={anim} delay={1}>
          <Lines lines={wrap(card.back.line, 26, 3)} x={44} y={py + ph + 98} size={36} fill={DARK_INK} fontWeight={800} letterSpacing={-0.6} />
        </In>
      )}
      <g fontFamily={MONO} fontSize={10.5} letterSpacing={0.8} fill={DARK_INK} fillOpacity={0.6} textAnchor="end">
        {ramp.stops
          .slice(1, 6)
          .reverse()
          .map((c, i) => (
            <text key={c} x={W - 44} y={py + ph + 82 + i * 14}>
              {c.slice(1).toUpperCase()}
            </text>
          ))}
      </g>
      <Footer card={card} ink={DARK_INK} />
      <Grain uid={uid} opacity={0.6} />
    </>
  )
}

/** A soft glowing orb in vector form (for the list cards), with the ramp running out to dark. */
function Orb({ id, cx, cy, r, ramp, anim, delay = 0 }: { id: string; cx: number; cy: number; r: number; ramp: Ramp; anim?: boolean; delay?: number }) {
  const live = useContext(LiveCtx)
  const s = ramp.stops
  return (
    <g className={anim || live ? 'a-orb' : undefined} style={anim || live ? { transformBox: 'view-box', transformOrigin: `${cx}px ${cy}px`, animationDelay: `${delay.toFixed(2)}s` } : undefined}>
      <defs>
        <radialGradient id={id} cx="50%" cy="58%" r="50%" fx="50%" fy="70%">
          <stop offset="0%" stopColor={s[6]} />
          <stop offset="28%" stopColor={s[5]} />
          <stop offset="55%" stopColor={s[4]} />
          <stop offset="80%" stopColor={s[2]} stopOpacity={0.85} />
          <stop offset="100%" stopColor={s[1]} stopOpacity={0} />
        </radialGradient>
      </defs>
      <circle cx={cx} cy={cy} r={r} fill={`url(#${id})`} />
    </g>
  )
}

function ListTitle({ card, anim }: { card: CardT; anim?: boolean }) {
  return (
    <>
      <In anim={anim} delay={0.15}>
        <text x={44} y={112} fontFamily={MONO} fontSize={15} letterSpacing={4} fill={LIGHT_INK} fillOpacity={0.8}>
          {(card.back.title || '').toUpperCase()}
        </text>
      </In>
      <In anim={anim} delay={0.3}>
        <Lines lines={wrap(card.back.line, 26, 2)} x={44} y={160} size={36} fill={LIGHT_INK} fontWeight={800} letterSpacing={-0.6} />
      </In>
    </>
  )
}

const STATUS_LABEL: Record<string, string> = { done: 'DONE', in_motion: 'IN MOTION', on_the_table: 'ON THE TABLE', evolved: 'EVOLVED' }

/** A list card: label, value and note per row (fun collections). */
function Rows({ ctx }: { ctx: Ctx }) {
  const { card, ramp, anim, uid } = ctx
  const rows = (card.back.items as Record<string, unknown>[]).slice(0, 6)
  const gap = rows.length > 4 ? 92 : 124
  const quote = (v: string) => (v.includes('?') && !v.startsWith('“') ? `“${v}”` : v)
  const side = card.number % 2
  return (
    <>
      <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={ramp.stops[0]} />
      <Orb id={`${uid}-rows`} cx={side ? W - 40 : 60} cy={side ? 70 : H - 60} r={200} ramp={ramp} anim={anim} />
      <Meta card={card} ink={LIGHT_INK} anim={anim} />
      <ListTitle card={card} anim={anim} />
      {rows.map((r, i) => {
        const y = 272 + i * gap
        const value = quote(String(r.value ?? ''))
        const long = value.length > 30
        return (
          <In key={i} anim={anim} delay={0.5 + i * 0.16}>
            <text x={44} y={y} fontFamily={MONO} fontSize={12} letterSpacing={3} fill={rampColor(ramp, 0.85)}>
              {`${String(i + 1).padStart(2, '0')} — ${String(r.label ?? '').toUpperCase()}${r.note ? ` · ${String(r.note).toUpperCase()}` : ''}`.slice(0, 60)}
            </text>
            <Lines lines={wrap(value, long ? 40 : 26, long ? 2 : 1)} x={44} y={y + (long ? 32 : 40)} size={long ? 22 : 32} fill={LIGHT_INK} fontWeight={long ? 600 : 800} />
          </In>
        )
      })}
      <Footer card={card} ink={LIGHT_INK} />
      <Grain uid={uid} opacity={0.8} />
    </>
  )
}

/** Topic river: each topic's months as a flowing stacked stream. */
function River({ ctx }: { ctx: Ctx }) {
  const { card, ramp, anim, uid } = ctx
  const streams = (card.art.streams ?? []).slice(0, 8)
  const n = streams.length
  const x0 = 44
  const x1 = W - 44
  const top = 250
  const bottom = 770
  const totals = Array.from({ length: 12 }, (_, m) => streams.reduce((a, st) => a + (st.months[m] ?? 0), 0))
  const peak = Math.max(1, ...totals)
  const scale = (bottom - top) / peak
  const mid = (top + bottom) / 2
  const xs = (m: number) => x0 + (m / 11) * (x1 - x0)
  // Centre the stack (a "silhouette" streamgraph) and smooth it with cubic curves.
  const layers: { lo: number[]; hi: number[] }[] = []
  const base = totals.map((t) => mid - (t * scale) / 2)
  const acc = [...base]
  for (const st of streams) {
    const lo = [...acc]
    const hi = acc.map((v, m) => v + (st.months[m] ?? 0) * scale)
    layers.push({ lo, hi })
    hi.forEach((v, m) => (acc[m] = v))
  }
  const curve = (ys: number[], rev = false) => {
    const pts = ys.map((y, m) => [xs(m), y] as const)
    const seq = rev ? [...pts].reverse() : pts
    let d = ''
    seq.forEach(([x, y], i) => {
      if (i === 0) d += rev ? ` L${x},${y}` : `M${x},${y}`
      else {
        const [px, py] = seq[i - 1]
        const cx = (px + x) / 2
        d += ` C${cx},${py} ${cx},${y} ${x},${y}`
      }
    })
    return d
  }
  return (
    <>
      <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={ramp.stops[0]} />
      <Meta card={card} ink={LIGHT_INK} anim={anim} />
      <ListTitle card={card} anim={anim} />
      {layers.map((l, k) => (
        <In key={k} anim={anim} kind="a-fade" delay={0.4 + k * 0.12}>
          <path d={`${curve(l.hi)}${curve(l.lo, true)} Z`} fill={rampColor(ramp, 0.95 - (0.6 * k) / Math.max(1, n - 1))} fillOpacity={0.92} stroke={ramp.stops[0]} strokeWidth={1.5} />
        </In>
      ))}
      {layers.slice(0, 4).map((l, k) => {
        const m = streams[k].months.indexOf(Math.max(...streams[k].months))
        const thick = l.hi[m] - l.lo[m]
        if (thick < 22) return null
        return (
          <text key={`t${k}`} x={Math.min(x1 - 10, Math.max(x0 + 10, xs(m)))} y={(l.hi[m] + l.lo[m]) / 2 + 6} textAnchor={m < 3 ? 'start' : m > 8 ? 'end' : 'middle'} fontSize={17} fontWeight={800} fill={ramp.stops[0]}>
            {wrap(streams[k].name, 20, 1)[0]}
          </text>
        )
      })}
      <g fontFamily={MONO} fontSize={10} letterSpacing={1} fill={LIGHT_INK} fillOpacity={0.55}>
        {MONTHS.map((mo, m) => (
          <text key={mo} x={xs(m)} y={800} textAnchor="middle">
            {mo}
          </text>
        ))}
      </g>
      <Footer card={card} ink={LIGHT_INK} />
      <Grain uid={uid} opacity={0.7} />
    </>
  )
}

function Body({ ctx }: { ctx: Ctx }) {
  const live = useContext(LiveCtx)
  const { card, ramp, anim, hires, uid } = ctx
  const { art, back } = card
  const items = back.items as Record<string, unknown>[]
  const dark = ramp.stops[0]
  switch (card.type) {
    case 'cover': {
      const peak = argmax(art.months)
      const spec: FieldSpec = {
        motif: { kind: 'sun', x: 0.25 + (peak / 11) * 0.5, y: 0.3, r: 0.3, sky: 0.7 },
        seed: art.seed,
        ramp,
        shade: { from: 0.58, to: 0.9, amount: 0.85 },
      }
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          {anim && !live && <circle cx={W * (0.25 + (peak / 11) * 0.5)} cy={W * 0.3 * (H / W)} r={170} fill={ramp.stops[6]} className="a-solglow" style={{ transformBox: 'view-box', transformOrigin: `${W * (0.25 + (peak / 11) * 0.5)}px ${H * 0.3}px` }} />}
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <Readout card={card} ink={LIGHT_INK} x={44} y={100} />
          <In anim={anim} delay={1.0}>
            <text x={44} y={566} fontFamily={MONO} fontSize={16} letterSpacing={4} fill={LIGHT_INK} fillOpacity={0.9}>
              {coverTag(card)}
            </text>
          </In>
          <In anim={anim} delay={1.2}>
            <text x={36} y={738} fontSize={190} fontWeight={900} fill={LIGHT_INK} letterSpacing={-9}>
              {card.year}
            </text>
          </In>
          <In anim={anim} delay={1.5}>
            <Lines lines={wrap(back.line, 40, 2)} x={44} y={788} size={22} fill={LIGHT_INK} fillOpacity={0.9} fontWeight={600} />
          </In>
          <Footer card={card} ink={LIGHT_INK} />
        </>
      )
    }
    case 'archetype':
      return <FullBleed ctx={ctx} motif={{ kind: 'liquid', zoom: 1.35 }} nameLine={String(back.facts.archetype ?? back.line)} />
    case 'rhythm':
    case 'clock': {
      const hours = art.hours ?? []
      const two = Array.from({ length: 12 }, (_, i) => Math.max(hours[2 * i] ?? 0, hours[2 * i + 1] ?? 0))
      return <FullBleed ctx={ctx} motif={{ kind: 'bands', values: two }} />
    }
    case 'top5':
    case 'top_topics': {
      const spec: FieldSpec = { motif: { kind: 'sun', x: 0.92, y: -0.02, r: 0.3, sky: 0.2 }, seed: art.seed, ramp, shade: { from: 0.12, to: 0.4, amount: 0.9 } }
      const rows = items.slice(0, 5)
      const size = (r: Record<string, unknown>) => Number(r.share ?? r.days) || 0
      const top = Math.max(1, ...rows.map(size))
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {rows.map((it, i) => {
            const y = 300 + i * 112
            const v = size(it) / top
            return (
              <In key={i} anim={anim} delay={0.5 + i * 0.18}>
                <Orb id={`${uid}-o${i}`} cx={96} cy={y - 10} r={24 + v * 30} ramp={ramp} anim={anim} delay={i * 0.6} />
                <text x={168} y={y - 14} fontFamily={MONO} fontSize={12} letterSpacing={2} fill={LIGHT_INK} fillOpacity={0.6}>
                  {it.share !== undefined ? `N°${i + 1} · ${String(it.share)}% OF CHATS` : `N°${i + 1} · ${String(it.days)} DAYS`}
                </text>
                <text x={168} y={y + 18} fontSize={30} fontWeight={700} fill={LIGHT_INK}>
                  {wrap(String(it.name), 24, 1)[0]}
                </text>
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.7} />
        </>
      )
    }
    case 'goals_board': {
      const spec: FieldSpec = { motif: { kind: 'sun', x: 0.5, y: 1.1, r: 0.34, sky: 0.15 }, seed: art.seed, ramp, shade: { from: 0.0, to: 0.55, amount: 0.0 } }
      const groups = ['done', 'in_motion', 'on_the_table', 'evolved']
        .map((st) => ({ st, rows: items.filter((it) => it.status === st) }))
        .filter((g) => g.rows.length)
      let y = 260
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {groups.map((g, gi) => {
            const head = y
            y += 34 + Math.min(4, g.rows.length) * 40 + 22
            return (
              <In key={g.st} anim={anim} delay={0.5 + gi * 0.2}>
                <text x={44} y={head} fontFamily={MONO} fontSize={13} letterSpacing={3} fill={rampColor(ramp, 0.82)}>
                  {`${String(gi + 1).padStart(2, '0')} — ${STATUS_LABEL[g.st]}`}
                </text>
                {g.rows.slice(0, 4).map((r, i) => (
                  <text key={i} x={44} y={head + 38 + i * 40} fontSize={27} fontWeight={600} fill={LIGHT_INK}>
                    {wrap(String(r.name), 30, 1)[0]}
                  </text>
                ))}
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
        </>
      )
    }
    case 'year_in_12':
      return (
        <>
          <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={dark} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {items.slice(0, 12).map((it, m) => {
            const col = m % 4
            const row = Math.floor(m / 4)
            const cx = 102 + col * 142
            const cy = 300 + row * 168
            const v = art.months[m] ?? 0
            return (
              <In key={m} anim={anim} kind="a-fade" delay={0.4 + m * 0.08}>
                <Orb id={`${uid}-m${m}`} cx={cx} cy={cy} r={20 + v * 46} ramp={ramp} anim={anim} delay={m * 0.4} />
                <text x={cx} y={cy + 82} textAnchor="middle" fontFamily={MONO} fontSize={12} letterSpacing={2} fill={LIGHT_INK} fillOpacity={0.75}>
                  {String(it.month).toUpperCase().slice(0, 3)}
                </text>
                <text x={cx} y={cy + 100} textAnchor="middle" fontSize={13} fill={LIGHT_INK} fillOpacity={0.55}>
                  {it.name ? wrap(String(it.name), 16, 1)[0] : '·'}
                </text>
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.8} />
        </>
      )
    case 'letter': {
      const carried = (items as { name: string }[]).map((i) => i.name)
      return (
        <Framed ctx={ctx} motif={{ kind: 'sun', x: 0.5, y: 0.8, r: 0.2, sky: 0.9 }}>
          <In anim={anim} delay={1}>
            <Lines lines={wrap(back.line, 28, 2)} x={44} y={640} size={30} fill={DARK_INK} fontWeight={800} letterSpacing={-0.5} />
          </In>
          {carried.slice(0, 3).map((c, i) => (
            <In key={i} anim={anim} delay={1.3 + i * 0.2}>
              <rect x={44} y={712 + i * 36} width={18} height={18} fill="none" stroke={DARK_INK} strokeOpacity={0.6} strokeWidth={1.5} />
              <text x={74} y={727 + i * 36} fontSize={19} fontWeight={600} fill={DARK_INK}>
                {wrap(c, 36, 1)[0]}
              </text>
            </In>
          ))}
        </Framed>
      )
    }
    case 'big_numbers': {
      const spec: FieldSpec = { motif: { kind: 'eclipse', r: 0.5 }, seed: art.seed, ramp, shade: { from: 0.0, to: 0.6, amount: 0.75 } }
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {items.slice(0, 4).map((it, i) => (
            <In key={i} anim={anim} delay={0.5 + i * 0.22}>
              <text x={44} y={322 + i * 128} fontSize={76} fontWeight={900} letterSpacing={-2.5} fill={LIGHT_INK}>
                {fmtNum(it.value)}
              </text>
              <text x={48} y={352 + i * 128} fontFamily={MONO} fontSize={13} letterSpacing={3} fill={rampColor(ramp, 0.85)}>
                {String(it.label).toUpperCase()}
              </text>
            </In>
          ))}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.6} />
        </>
      )
    }
    case 'question_style': {
      const spec: FieldSpec = { motif: { kind: 'sun', x: 0.08, y: 1.05, r: 0.35, sky: 0.15 }, seed: art.seed, ramp, shade: { from: 0.0, to: 0.5, amount: 0.0 } }
      const rows = items.slice(0, 5)
      const top = Math.max(1, ...rows.map((r) => Number(r.share) || 0))
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          <defs>
            <linearGradient id={`${uid}-qs`} x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor={ramp.stops[3]} />
              <stop offset="60%" stopColor={ramp.stops[5]} />
              <stop offset="100%" stopColor={ramp.stops[6]} />
            </linearGradient>
          </defs>
          {rows.map((r, i) => {
            const y = 290 + i * 104
            const w = 20 + ((Number(r.share) || 0) / top) * (W - 88 - 20)
            return (
              <In key={i} anim={anim} delay={0.5 + i * 0.16}>
                <text x={44} y={y} fontSize={28} fontWeight={700} fill={LIGHT_INK}>
                  {`“${String(r.label)}…”`}
                </text>
                <text x={W - 44} y={y} textAnchor="end" fontFamily={MONO} fontSize={15} letterSpacing={2} fill={LIGHT_INK} fillOpacity={0.8}>
                  {`${String(r.share)}%`}
                </text>
                <rect x={44} y={y + 16} width={w} height={14} rx={7} fill={`url(#${uid}-qs)`} opacity={i === 0 ? 1 : 0.75} />
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.7} />
        </>
      )
    }
    case 'superlatives': {
      const rows = items.slice(0, 4)
      return (
        <>
          <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={dark} />
          <Orb id={`${uid}-sup`} cx={W - 60} cy={60} r={190} ramp={ramp} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {rows.map((r, i) => {
            const y = 278 + i * 132
            const big = r.label === 'Most used word'
            return (
              <In key={i} anim={anim} delay={0.5 + i * 0.2}>
                <text x={44} y={y} fontFamily={MONO} fontSize={12.5} letterSpacing={3} fill={rampColor(ramp, 0.85)}>
                  {`${String(i + 1).padStart(2, '0')} — ${String(r.label).toUpperCase()}${r.note ? ` · ${String(r.note).toUpperCase()}` : ''}`}
                </text>
                <Lines lines={big ? [String(r.value)] : wrap(`“${String(r.value)}”`, 38, 2)} x={44} y={y + (big ? 46 : 38)} size={big ? 44 : 25} fill={LIGHT_INK} fontWeight={big ? 900 : 600} />
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.8} />
        </>
      )
    }
    case 'micro_genres': {
      const spec: FieldSpec = { motif: { kind: 'sun', x: 0.88, y: 1.08, r: 0.36, sky: 0.15 }, seed: art.seed, ramp, shade: { from: 0.0, to: 0.5, amount: 0.0 } }
      return (
        <>
          <Field spec={spec} hires={hires} anim={anim} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {items.slice(0, 3).map((g, i) => {
            const y = 300 + i * 160
            return (
              <In key={i} anim={anim} delay={0.5 + i * 0.25}>
                <Orb id={`${uid}-g${i}`} cx={82} cy={y + 6} r={34} ramp={ramp} anim={anim} delay={i * 0.7} />
                <Lines lines={wrap(String(g.name), 22, 2)} x={140} y={y} size={30} fill={LIGHT_INK} fontWeight={800} letterSpacing={-0.4} />
                <Lines lines={wrap(String(g.blurb ?? ''), 44, 2)} x={140} y={y + (String(g.name).length > 22 ? 74 : 38)} size={15} fill={LIGHT_INK} fillOpacity={0.7} />
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
        </>
      )
    }
    case 'model_split': {
      const rows = items.slice(0, 2)
      return (
        <>
          <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={dark} />
          <Meta card={card} ink={LIGHT_INK} anim={anim} />
          <ListTitle card={card} anim={anim} />
          {rows.map((r, i) => {
            const share = Number(r.share) || 50
            const cx = i === 0 ? 190 : 450
            const cy = 440
            return (
              <In key={i} anim={anim} kind="a-fade" delay={0.5 + i * 0.3}>
                <Orb id={`${uid}-s${i}`} cx={cx} cy={cy} r={60 + share * 1.6} ramp={ramp} anim={anim} delay={i * 0.8} />
                <text x={cx} y={cy + 18} textAnchor="middle" fontSize={54} fontWeight={900} fill={LIGHT_INK} letterSpacing={-1.5}>
                  {`${share}%`}
                </text>
                <text x={i === 0 ? 44 : W - 44} y={650} textAnchor={i === 0 ? 'start' : 'end'} fontSize={30} fontWeight={800} fill={LIGHT_INK}>
                  {String(r.source)}
                </text>
                <text x={i === 0 ? 44 : W - 44} y={680} textAnchor={i === 0 ? 'start' : 'end'} fontFamily={MONO} fontSize={12} letterSpacing={2} fill={LIGHT_INK} fillOpacity={0.65}>
                  {r.top_topic ? 'MOSTLY FOR' : `${String(r.conversations)} CHATS`}
                </text>
                {r.top_topic ? (
                  <text x={i === 0 ? 44 : W - 44} y={708} textAnchor={i === 0 ? 'start' : 'end'} fontSize={19} fontWeight={600} fill={LIGHT_INK} fillOpacity={0.9}>
                    {wrap(String(r.top_topic), 24, 1)[0]}
                  </text>
                ) : null}
              </In>
            )
          })}
          <Footer card={card} ink={LIGHT_INK} />
          <Grain uid={uid} opacity={0.8} />
        </>
      )
    }
    case 'prediction':
      return <Framed ctx={ctx} motif={{ kind: 'sun', x: 0.5, y: 0.85, r: 0.22, sky: 0.9 }} />
    default: {
      if (art.layout === 'rows' && items.length) return <Rows ctx={ctx} />
      if (art.layout === 'river' && art.streams?.length) return <River ctx={ctx} />
      const kind = CYCLE[card.number % CYCLE.length]
      const motif = motifFor(kind, card)
      return card.number % 2 ? <Framed ctx={ctx} motif={motif} /> : <FullBleed ctx={ctx} motif={motif} />
    }
  }
}

function Frame({ bleed, id, live, children }: { bleed?: boolean; id: string; live?: boolean; children: ReactNode }) {
  const vb = bleed ? `${-BLEED} ${-BLEED} ${W + 2 * BLEED} ${H + 2 * BLEED}` : `0 0 ${W} ${H}`
  const ref = useRef<SVGSVGElement>(null)
  // Looping cards pause while scrolled out of view, so a full grid stays light.
  useEffect(() => {
    const el = ref.current
    if (!live || !el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(([e]) => el.classList.toggle('offscreen', !e.isIntersecting))
    io.observe(el)
    return () => io.disconnect()
  }, [live])
  return (
    <svg ref={ref} xmlns="http://www.w3.org/2000/svg" xmlnsXlink="http://www.w3.org/1999/xlink" viewBox={vb} fontFamily={FONT} data-card={id} data-design="solaris" className={live ? 'live' : undefined}>
      {children}
    </svg>
  )
}

export function SolarisFront({ card, bleed, anim, hires, live }: { card: CardT; bleed?: boolean; anim?: boolean; hires?: boolean; live?: boolean }) {
  const ramp = solarisRamp(card)
  const uid = `sol-${card.id}${anim ? '-a' : ''}${bleed ? '-b' : ''}${live ? '-l' : ''}`
  return (
    <LiveCtx.Provider value={!!live}>
      <Frame bleed={bleed} id={`front-${card.id}`} live={live}>
        <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={ramp.stops[0]} />
        <Body ctx={{ card, ramp, anim, hires, uid }} />
        {live && <Shine uid={uid} seed={card.art.seed} />}
      </Frame>
    </LiveCtx.Provider>
  )
}

export function SolarisBack({ card, bleed }: { card: CardT; bleed?: boolean }) {
  const { art, back } = card
  const ramp = solarisRamp(card)
  const s = ramp.stops
  const uid = `solb-${card.id}${bleed ? '-b' : ''}`
  const body = wrap(back.body, 40, 16)
  return (
    <Frame bleed={bleed} id={`back-${card.id}`}>
      <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={s[0]} />
      <defs>
        <linearGradient id={`${uid}-bar`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={s[6]} />
          <stop offset="35%" stopColor={s[4]} />
          <stop offset="100%" stopColor={s[1]} />
        </linearGradient>
      </defs>
      {art.rings.map((v, m) => {
        const h = 14 + v * 86
        return <rect key={m} x={44 + m * 45.2} y={150 - h} width={40} height={h} fill={`url(#${uid}-bar)`} />
      })}
      <g fontFamily={MONO} fontSize={9} letterSpacing={0.5} fill={LIGHT_INK} fillOpacity={0.5}>
        {MONTHS.map((m, i) => (
          <text key={m} x={64 + i * 45.2} y={168} textAnchor="middle">
            {m}
          </text>
        ))}
      </g>
      <text x={44} y={232} fontFamily={MONO} fontSize={15} letterSpacing={4} fill={s[5]}>
        {(back.title || '').toUpperCase()}
      </text>
      <Lines lines={wrap(back.line, 30, 3)} x={44} y={278} size={32} fill={LIGHT_INK} fontWeight={800} />
      <Lines lines={body} x={44} y={410} size={22} lh={1.45} fill={LIGHT_INK} fillOpacity={0.85} />
      {card.type === 'cover' && (
        <Lines
          lines={wrap('Made only from your AI conversations, so it shows what you talked through with AI, not your whole life.', 56, 3)}
          x={44}
          y={770}
          size={15}
          fill={LIGHT_INK}
          fillOpacity={0.55}
        />
      )}
      <g fontFamily={MONO} fontSize={13} letterSpacing={2} fill={LIGHT_INK} fillOpacity={0.6}>
        <text x={44} y={H - 34}>{back.label}</text>
        <text x={W - 44} y={H - 34} textAnchor="end">
          {card.edited ? 'EDITED · ' : ''}SOLARIS · WRAPPED
        </text>
      </g>
      <Grain uid={uid} opacity={0.7} />
    </Frame>
  )
}

/** The cover's sun field alone, without text (the reveal intro draws it full screen). */
export function SolarisCoverArt({ card, anim, live }: { card: CardT; anim?: boolean; live?: boolean }) {
  const ramp = solarisRamp(card)
  const peak = argmax(card.art.months)
  const spec: FieldSpec = { motif: { kind: 'sun', x: 0.25 + (peak / 11) * 0.5, y: 0.34, r: 0.3, sky: 0.7 }, seed: card.art.seed, ramp }
  return (
    <LiveCtx.Provider value={!!live}>
      <Field spec={spec} anim={anim} />
    </LiveCtx.Provider>
  )
}
