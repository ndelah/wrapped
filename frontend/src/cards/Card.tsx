// One card face as a standalone SVG (630 x 880 trim). With `bleed`, the drawing extends
// 30 units (3 mm) past the trim on every side, for the print PDF.
import type { ReactNode } from 'react'
import type { Card as CardT } from '../api'
import { Clock, Flow, H, HoloDefs, Rings, W } from '../art/Art'
import { wrap } from './text'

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

function FrontBody({ card, uid }: { card: CardT; uid: string }) {
  const { art, back } = card
  const p = art.palette
  const accent = p.accents[art.accent % p.accents.length]
  const items = back.items as Record<string, unknown>[]
  const titleEl = (y: number) => (
    <text x={44} y={y} fontSize={20} letterSpacing={3} fill={accent} fontWeight={700}>
      {(back.title || '').toUpperCase()}
    </text>
  )
  const lineEl = (y: number, size = 44, chars = 24, lines = 4) => (
    <Lines lines={wrap(back.line, chars, lines)} x={44} y={y} size={size} fill={p.ink} fontWeight={800} letterSpacing={-0.5} />
  )

  switch (card.type) {
    case 'cover':
      return (
        <>
          <Flow art={art} />
          <rect x={0} y={560} width={W} height={320} fill={p.bg} fillOpacity={0.82} />
          <text x={40} y={700} fontSize={170} fontWeight={900} fill={p.ink} letterSpacing={-8}>
            {card.year}
          </text>
          <Lines lines={wrap(back.line, 34, 3)} x={44} y={760} size={28} fill={p.ink} fontWeight={600} />
        </>
      )
    case 'archetype': {
      const name = String(back.facts.archetype ?? back.line)
      return (
        <>
          <HoloDefs art={art} id={uid} />
          <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={`url(#${uid})`} />
          <rect x={-BLEED} y={-BLEED} width={W + 2 * BLEED} height={H + 2 * BLEED} fill={`url(#${uid}-lines)`} />
          <g opacity={0.55}>
            <Rings art={{ ...art, palette: { ...p, accents: [p.bg], ink: p.bg } }} />
          </g>
          <rect x={30} y={600} width={W - 60} height={230} rx={18} fill={p.bg} fillOpacity={0.88} />
          {titleEl(650)}
          <Lines lines={wrap(name, 16, 2)} x={44} y={720} size={58} fill={p.ink} fontWeight={900} />
        </>
      )
    }
    case 'rhythm':
      return (
        <>
          <Clock art={art} />
          {titleEl(650)}
          {lineEl(710)}
        </>
      )
    case 'top5':
      return (
        <>
          {titleEl(80)}
          {lineEl(140, 40, 26, 2)}
          {items.slice(0, 5).map((it, i) => {
            const y = 270 + i * 120
            const months = (it.months as number[]) ?? art.months
            const top = Math.max(...months, 1)
            return (
              <g key={i}>
                <text x={44} y={y + 12} fontSize={56} fontWeight={900} fill={p.accents[i % p.accents.length]}>
                  {i + 1}
                </text>
                <Rings art={{ ...art, accent: i, rings: months.map((v) => v / top), bursts: [], seed: art.seed + i }} cx={150} cy={y - 6} radius={46} />
                <text x={220} y={y + 8} fontSize={32} fontWeight={700} fill={p.ink}>
                  {wrap(String(it.name), 20, 1)[0]}
                </text>
                <text x={220} y={y + 40} fontSize={18} fill={p.ink} fillOpacity={0.6}>
                  {String(it.days)} active days
                </text>
              </g>
            )
          })}
        </>
      )
    case 'goals_board': {
      const groups = ['done', 'in_motion', 'on_the_table', 'evolved']
        .map((s) => ({ s, rows: items.filter((it) => it.status === s) }))
        .filter((g) => g.rows.length)
      let y = 240
      return (
        <>
          {titleEl(80)}
          {lineEl(140, 40, 26, 2)}
          {groups.map((g, gi) => {
            const head = y
            y += 44 + g.rows.length * 46 + 26
            return (
              <g key={g.s}>
                <circle cx={56} cy={head - 8} r={10} fill={p.accents[gi % p.accents.length]} />
                <text x={78} y={head} fontSize={20} letterSpacing={2} fontWeight={700} fill={p.ink} fillOpacity={0.7}>
                  {STATUS_LABEL[g.s].toUpperCase()}
                </text>
                {g.rows.slice(0, 4).map((r, i) => (
                  <text key={i} x={78} y={head + 46 + i * 46} fontSize={30} fontWeight={600} fill={p.ink}>
                    {wrap(String(r.name), 26, 1)[0]}
                  </text>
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
          {titleEl(80)}
          {lineEl(140, 40, 26, 2)}
          {items.slice(0, 12).map((it, m) => {
            const col = m % 3
            const row = Math.floor(m / 3)
            const cx = 120 + col * 195
            const cy = 270 + row * 150
            const v = art.months[m] ?? 0
            return (
              <g key={m}>
                <circle cx={cx} cy={cy} r={14 + v * 34} fill="none" stroke={p.accents[m % p.accents.length]} strokeWidth={3 + v * 6} strokeOpacity={0.35 + v * 0.65} />
                <text x={cx} y={cy + 7} textAnchor="middle" fontSize={18} fontWeight={700} fill={p.ink}>
                  {String(it.month)}
                </text>
                <text x={cx} y={cy + 76} textAnchor="middle" fontSize={16} fill={p.ink} fillOpacity={0.7}>
                  {it.name ? wrap(String(it.name), 16, 1)[0] : '·'}
                </text>
              </g>
            )
          })}
        </>
      )
    case 'letter': {
      const carried = (items as { name: string }[]).map((i) => i.name)
      return (
        <>
          <Rings art={art} cx={W - 160} cy={170} radius={105} />
          {titleEl(330)}
          {lineEl(390, 46, 20, 2)}
          {carried.slice(0, 4).map((c, i) => (
            <g key={i}>
              <rect x={44} y={520 + i * 70} width={30} height={30} rx={6} fill="none" stroke={p.ink} strokeOpacity={0.6} strokeWidth={2} />
              <text x={92} y={545 + i * 70} fontSize={30} fill={p.ink} fontWeight={600}>
                {wrap(c, 26, 1)[0]}
              </text>
            </g>
          ))}
        </>
      )
    }
    default:
      return (
        <>
          <Rings art={art} />
          {titleEl(650)}
          {lineEl(710)}
        </>
      )
  }
}

export function CardFront({ card, bleed }: { card: CardT; bleed?: boolean }) {
  const p = card.art.palette
  const uid = `holo-${card.id}`
  return (
    <Frame card={card} bleed={bleed} id={`front-${card.id}`}>
      <FrontBody card={card} uid={uid} />
      <text x={44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55}>
        {card.back.label}
      </text>
      <text x={W - 44} y={H - 34} fontSize={16} letterSpacing={2} fill={p.ink} fillOpacity={0.55} textAnchor="end">
        WRAPPED
      </text>
    </Frame>
  )
}

export function CardBack({ card, bleed }: { card: CardT; bleed?: boolean }) {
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
