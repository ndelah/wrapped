import { AnimatePresence, motion } from 'motion/react'
import React, { useCallback, useEffect, useState } from 'react'
import { api, type Card, type Mode } from '../api'
import { Flow } from '../art/Art'
import { CardBack, CardFront } from '../cards/Card'
import { solarisRamp } from '../art/solaris'
import { SolarisCoverArt } from '../cards/SolarisCard'
import { useDesign } from '../design'
import { coverTag } from '../sets'

export function Reveal({ year, mode = 'goals', version, onExit }: { year: number; mode?: Mode; version?: number; onExit: () => void }) {
  const [cards, setCards] = useState<Card[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [i, setI] = useState(-1) // -1 = intro, cards.length = outro
  const [flipped, setFlipped] = useState(false)
  const design = useDesign()

  useEffect(() => {
    api
      .set(year, mode, version)
      .then((cs) => setCards(cs.filter((c) => !c.hidden)))
      .catch((e: Error) => setError(e.message))
  }, [year, mode, version])

  const n = cards?.length ?? 0
  const go = useCallback(
    (d: number) => {
      setFlipped(false)
      setI((v) => Math.max(-1, Math.min(n, v + d)))
    },
    [n],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight' || e.key === ' ') go(1)
      else if (e.key === 'ArrowLeft') go(-1)
      else if (e.key === 'ArrowUp' || e.key === 'ArrowDown' || e.key === 'f') setFlipped((f) => !f)
      else if (e.key === 'Escape') onExit()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go, onExit])

  if (error) return <main className="page"><p className="error">{error}</p></main>
  if (!cards) return <div className="reveal" />

  const cover = cards.find((c) => c.type === 'cover')
  const shown = cards[Math.max(0, Math.min(i, n - 1))]
  const bg = (shown && (design === 'solaris' ? solarisRamp(shown).stops[0] : shown.art.palette.bg)) ?? '#0d0c0b'
  const ambient = (c: Card | undefined) => (c ? (design === 'solaris' ? solarisRamp(c).stops.slice(3, 6) : c.art.palette.accents.slice(0, 3)) : [])
  const card = i >= 0 && i < n ? cards[i] : null

  return (
    <div className="reveal" style={{ background: bg }}>
      <div className="ambient" aria-hidden>
        {ambient(card ?? cover ?? cards[0]).map((c, k) => (
          <span key={`${card?.id ?? 'x'}-${k}`} style={{ background: c, animationDelay: `${-k * 7}s` }} />
        ))}
      </div>
      <div className="segments">
        {cards.map((c, k) => (
          <span key={c.id} className={k < i ? 'seen' : k === i ? 'now' : ''} />
        ))}
      </div>
      <button className="reveal-close" onClick={onExit} aria-label="Close">
        ×
      </button>

      <AnimatePresence mode="wait">
        {i === -1 && (
          <motion.div key="intro" className="reveal-intro" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, scale: 1.08 }} onClick={() => go(1)}>
            {cover && (
              <svg viewBox="0 0 630 880" className="intro-art" preserveAspectRatio="xMidYMid slice">
                {design === 'solaris' ? <SolarisCoverArt card={cover} anim live /> : <Flow art={cover.art} anim unfold={3.2} />}
              </svg>
            )}
            <div className="intro-text" style={cover ? ((design === 'solaris' ? ({ color: '#fff6ea', '--halo': 'rgba(18, 6, 28, 0.38)', textShadow: '0 4px 40px rgba(18, 6, 28, 0.45)' } as React.CSSProperties) : { color: cover.art.palette.ink, '--halo': cover.art.palette.bg }) as React.CSSProperties) : undefined}>
              <p className="eyebrow">{mode === 'fun' ? 'Your year in conversations' : 'Your year in AI conversations'}</p>
              <h1>{year}</h1>
              <p>{cover ? `${coverTag(cover)} · ` : ''}{n} cards. Tap to open the pack.</p>
            </div>
          </motion.div>
        )}

        {card && (
          <motion.div
            key={card.id}
            className="reveal-stage"
            initial={{ opacity: 0, scale: 0.7, rotate: -6, filter: 'blur(12px)' }}
            animate={{ opacity: 1, scale: 1, rotate: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, x: -120, rotate: 4, transition: { duration: 0.25 } }}
            transition={{ type: 'spring', stiffness: 140, damping: 16 }}
          >
            <div className={`flip ${flipped ? 'flipped' : ''} ${card.type === 'archetype' ? 'holo' : ''}`} onClick={() => setFlipped((f) => !f)}>
              <div className="face front">
                <CardFront card={card} anim live design={design} />
              </div>
              <div className="face back">
                <CardBack card={card} design={design} />
              </div>
            </div>
            <p className="reveal-hint">Tap the card to turn it over</p>
          </motion.div>
        )}

        {i === n && (
          <motion.div key="outro" className="reveal-intro" initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }}>
            <div className="intro-text">
              <p className="eyebrow">Saved to your shelf</p>
              <h1 className="small-h1">That was {year}.</h1>
              <p>Every card is kept. Fix or hide anything before you share or print.</p>
              <div className="row-actions center">
                <button onClick={onExit}>See the set</button>
                <button className="ghost" onClick={() => setI(-1)}>
                  Watch again
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <button className="tap left" onClick={() => go(-1)} aria-label="Previous" />
      {i < n && i >= 0 && <button className="tap right" onClick={() => go(1)} aria-label="Next" />}
    </div>
  )
}
