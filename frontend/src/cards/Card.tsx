// One card face as a standalone SVG (630 x 880 trim). With `bleed`, the drawing extends
// 30 units (3 mm) past the trim on every side, for the print PDF.
import type { CSSProperties, ReactNode } from 'react'
import type { Card as CardT } from '../api'
import { Clock, Flow, H, HoloDefs, HoloSurface, Rings, W } from '../art/Art'
import { getDesign, type Design } from '../design'
import { SolarisBack, SolarisFront } from './SolarisCard'
import { wrap } from './text'
import { coverTag } from '../sets'

const FONT = "Inter, 'Helvetica Neue', 'DejaVu Sans', Arial, sans-serif"
const BLEED = 30

function Lines({ lines, x, y, size, lh = 1.18, ...rest }: { lines: string[]; x: number; y: number; size: number; lh?: number } & Record<string, unknown>) {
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

function Frame({ card, bleed, children, id }: { card: CardT; bleed?: boolean; children: ReactNode; id: string }) {
  const p = card.art.palette
  const vb = bleed ? `${-BLEED} ${-BLEED} ${W + 2 * BLEED} ${H + 2 * BLEED}` : `0 0 ${W} ${H}`
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox={vb} fontFamily={FONT} data-card={id}>
      <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={p.bg} />
      {children}
    </svg>
  )
}

const STATUS_LABEL: Record<string, string> = {
  done: 'Done',
  in_motion: 'In motion',
  on_the_table: 'On the table',
  evolved: 'Evolved',
}

/** Wraps children in an entrance animation when animating; a plain group otherwise. */
function In({ anim, kind = 'a-rise', delay, cx, cy, children }: { anim?: boolean; kind?: string; delay: number; cx?: number; cy?: number; children: ReactNode }) {
  if (!anim) return <g>{children}</g>
  const style: CSSProperties = { animationDelay: `${delay.toFixed(2)}s` }
  if (cx !== undefined && cy !== undefined) Object.assign(style, { transformBox: 'view-box', transformOrigin: `${cx}px ${cy}px` })
  return (
    <g className={kind} style={style}>
      {children}
    </g>
  )
}

function FrontBody({ card, uid, anim }: { card: CardT; uid: string; anim?: boolean }) {
  const { art, back } = card
  const p = art.palette
  const accent = p.accents[art.accent % p.accents.length]
  const items = back.items as Record<string, unknown>[]
  const titleEl = (y: number, delay = 1.2) => (
    <In anim={anim} delay={delay}>
      <text x={44} y={y} fontSize={20} letterSpacing={3} fill={accent} fontWeight={700}>
        {(back.title || '').toUpperCase()}
      </text>
    </In>
  )
  const lineEl = (y: number, size = 44, chars = 24, lines = 4, delay = 1.4) => (
    <In anim={anim} delay={delay}>
      <Lines lines={wrap(back.line, chars, lines)} x={44} y={y} size={size} fill={p.ink} fontWeight={800} letterSpacing={-0.5} />
    </In>
  )

  switch (card.type) {
    case 'cover':
      return (
        <>
          <Flow art={art} anim={anim} />
          <In anim={anim} kind="a-fade" delay={2.2}>
            <rect x={-BLEED} y={560} width={W + 2 * BLEED} height={320 + BLEED} fill={p.bg} fillOpacity={0.82} />
          </In>
          <In anim={anim} delay={2.4}>
            <text x={44} y={64} fontSize={18} letterSpacing={4} fill={p.ink} fillOpacity={0.85} fontWeight={700}>
              {coverTag(card)}
            </text>
          </In>
          <In anim={anim} delay={2.5}>
            <text x={40} y={700} fontSize={170} fontWeight={900} fill={p.ink} letterSpacing={-8}>
              {card.year}
            </text>
          </In>
          <In anim={anim} delay={2.8}>
            <Lines lines={wrap(back.line, 34, 3)} x={44} y={760} size={28} fill={p.ink} fontWeight={600} />
          </In>
        </>
      )
    case 'archetype': {
      const name = String(back.facts.archetype ?? back.line)
      return (
        <>
          <HoloDefs art={art} id={uid} />
          <HoloSurface id={uid} anim={anim} bleed={BLEED} />
          <g opacity={0.55}>
            <Rings art={{ ...art, palette: { ...p, accents: [p.bg], ink: p.bg }, bursts: [] }} anim={anim} />
          </g>
          <In anim={anim} delay={1.1}>
            <rect x={30} y={600} width={W - 60} height={230} rx={18} fill={p.bg} fillOpacity={0.88} />
          </In>
          {titleEl(650, 1.3)}
          <In anim={anim} kind="a-pop" delay={1.5} cx={200} cy={720}>
            <Lines lines={wrap(name, 16, 2)} x={44} y={720} size={58} fill={p.ink} fontWeight={900} />
          </In>
        </>
      )
    }
    case 'rhythm':
    case 'clock':
      return (
        <>
          <Clock art={art} anim={anim} />
          {titleEl(650, 1.6)}
          {lineEl(710, 44, 24, 4, 1.8)}
        </>
      )
    case 'top5':
    case 'top_topics':
      return (
        <>
          {titleEl(80, 0.1)}
          {lineEl(140, 40, 26, 2, 0.25)}
          {items.slice(0, 5).map((it, i) => {
            const y = 270 + i * 120
            const months = (it.months as number[]) ?? art.months
            const top = Math.max(...months, 1)
            const d = 0.5 + i * 0.22
            return (
              <g key={i}>
                <In anim={anim} kind="a-pop" delay={d} cx={60} cy={y}>
                  <text x={44} y={y + 12} fontSize={56} fontWeight={900} fill={p.accents[i % p.accents.length]}>
                    {i + 1}
                  </text>
                </In>
                <Rings art={{ ...art, accent: i, rings: months.map((v) => v / top), bursts: [], seed: art.seed + i }} cx={150} cy={y - 6} radius={46} anim={anim} delay={d - 0.2} />
                <In anim={anim} delay={d + 0.15}>
                  <text x={220} y={y + 8} fontSize={32} fontWeight={700} fill={p.ink}>
                    {wrap(String(it.name), 20, 1)[0]}
                  </text>
                  <text x={220} y={y + 40} fontSize={18} fill={p.ink} fillOpacity={0.6}>
                    {String(it.days)} active days
                  </text>
                </In>
              </g>
            )
          })}
        </>
      )
    case 'goals_board': {
      const groups = ['done', 'in_motion', 'on_the_table', 'evolved']
        .map((st) => ({ st, rows: items.filter((it) => it.status === st) }))
        .filter((g) => g.rows.length)
      let y = 240
      let k = 0
      return (
        <>
          {titleEl(80, 0.1)}
          {lineEl(140, 40, 26, 2, 0.25)}
          {groups.map((g, gi) => {
            const head = y
            y += 44 + g.rows.length * 46 + 26
            const hd = 0.5 + k++ * 0.14
            return (
              <g key={g.st}>
                <In anim={anim} kind="a-pop" delay={hd} cx={56} cy={head - 8}>
                  <circle cx={56} cy={head - 8} r={10} fill={p.accents[gi % p.accents.length]} />
                </In>
                <In anim={anim} delay={hd}>
                  <text x={78} y={head} fontSize={20} letterSpacing={2} fontWeight={700} fill={p.ink} fillOpacity={0.7}>
                    {STATUS_LABEL[g.st].toUpperCase()}
                  </text>
                </In>
                {g.rows.slice(0, 4).map((r, i) => (
                  <In key={i} anim={anim} delay={0.5 + k++ * 0.14}>
                    <text x={78} y={head + 46 + i * 46} fontSize={30} fontWeight={600} fill={p.ink}>
                      {wrap(String(r.name), 26, 1)[0]}
                    </text>
                  </In>
                ))}
              </g>
            )
          })}
        </>
      )
    }
    case 'year_in_12':
      return (
        <>
          {titleEl(80, 0.1)}
          {lineEl(140, 40, 26, 2, 0.25)}
          {items.slice(0, 12).map((it, m) => {
            const col = m % 3
            const row = Math.floor(m / 3)
            const cx = 120 + col * 195
            const cy = 270 + row * 150
            const v = art.months[m] ?? 0
            const d = 0.45 + m * 0.12
            return (
              <g key={m}>
                <g className={anim ? 'a-breathe' : undefined} style={anim ? { transformBox: 'view-box', transformOrigin: `${cx}px ${cy}px`, animationDuration: `${3 + v * 3}s`, animationDelay: `${-m * 0.4}s` } : undefined}>
                  <circle cx={cx} cy={cy} r={14 + v * 34} fill="none" stroke={p.accents[m % p.accents.length]} strokeWidth={3 + v * 6} strokeOpacity={0.35 + v * 0.65} strokeLinecap="round" {...(anim ? { className: 'a-draw', pathLength: 1, style: { animationDelay: `${d}s`, animationDuration: '0.9s' } } : {})} />
                </g>
                <In anim={anim} kind="a-pop" delay={d + 0.3} cx={cx} cy={cy}>
                  <text x={cx} y={cy + 7} textAnchor="middle" fontSize={18} fontWeight={700} fill={p.ink}>
                    {String(it.month)}
                  </text>
                </In>
                <In anim={anim} kind="a-fade" delay={d + 0.45}>
                  <text x={cx} y={cy + 76} textAnchor="middle" fontSize={16} fill={p.ink} fillOpacity={0.7}>
                    {it.name ? wrap(String(it.name), 19, 1)[0] : '·'}
                  </text>
                </In>
              </g>
            )
          })}
        </>
      )
    case 'letter': {
      const carried = (items as { name: string }[]).map((i) => i.name)
      return (
        <>
          <Rings art={art} cx={W - 160} cy={170} radius={105} anim={anim} />
          {titleEl(330, 0.9)}
          {lineEl(390, 46, 20, 2, 1.1)}
          {carried.slice(0, 4).map((c, i) => (
            <g key={i}>
              <rect x={44} y={520 + i * 70} width={30} height={30} rx={6} fill="none" stroke={p.ink} strokeOpacity={0.6} strokeWidth={2} {...(anim ? { className: 'a-draw', pathLength: 1, style: { animationDelay: `${1.5 + i * 0.25}s`, animationDuration: '0.6s' } } : {})} />
              <In anim={anim} delay={1.6 + i * 0.25}>
                <text x={92} y={545 + i * 70} fontSize={30} fill={p.ink} fontWeight={600}>
                  {wrap(c, 26, 1)[0]}
                </text>
              </In>
            </g>
          ))}
        </>
      )
    }
    default:
      return (
        <>
          <Rings art={art} anim={anim} />
          {titleEl(650)}
          {lineEl(710)}
        </>
      )
  }
}

/** `live` loops the art's light (Solaris) in the app; leave it off for anything exported. */
export function CardFront({ card, bleed, anim, hires, live, design = getDesign() }: { card: CardT; bleed?: boolean; anim?: boolean; hires?: boolean; live?: boolean; design?: Design }) {
  if (design === 'solaris') return <SolarisFront card={card} bleed={bleed} anim={anim} hires={hires} live={live} />
  const p = card.art.palette
  const uid = `holo-${card.id}${anim ? '-a' : ''}`
  return (
    <Frame card={card} bleed={bleed} id={`front-${card.id}`}>
      <FrontBody card={card} uid={uid} anim={anim} />
      <In anim={anim} kind="a-fade" delay={0.2}>
        <text x={44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55}>
          {card.back.label}
        </text>
        <text x={W - 44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55} textAnchor="end">
          WRAPPED
        </text>
      </In>
    </Frame>
  )
}

export function CardBack({ card, bleed, design = getDesign() }: { card: CardT; bleed?: boolean; design?: Design }) {
  if (design === 'solaris') return <SolarisBack card={card} bleed={bleed} />
  const { art, back } = card
  const p = art.palette
  const accent = p.accents[art.accent % p.accents.length]
  const body = wrap(back.body, 40, 17)
  return (
    <Frame card={card} bleed={bleed} id={`back-${card.id}`}>
      <g opacity={0.9}>
        {art.rings.map((v, m) => (
          <rect key={m} x={44 + m * 45.2} y={44} width={36} height={8 + v * 40} rx={4} fill={accent} fillOpacity={0.25 + v * 0.75} />
        ))}
      </g>
      <text x={44} y={150} fontSize={20} letterSpacing={3} fill={accent} fontWeight={700}>
        {(back.title || '').toUpperCase()}
      </text>
      <Lines lines={wrap(back.line, 30, 3)} x={44} y={200} size={34} fill={p.ink} fontWeight={800} />
      <Lines lines={body} x={44} y={340} size={25} lh={1.4} fill={p.ink} fillOpacity={0.88} />
      {card.type === 'cover' && (
        <Lines
          lines={wrap('Made only from your AI conversations, so it shows what you talked through with AI, not your whole life.', 52, 3)}
          x={44}
          y={770}
          size={17}
          fill={p.ink}
          fillOpacity={0.55}
        />
      )}
      <text x={44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55}>
        {back.label}
      </text>
      <text x={W - 44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55} textAnchor="end">
        {card.edited ? 'EDITED · ' : ''}WRAPPED
      </text>
    </Frame>
  )
}
