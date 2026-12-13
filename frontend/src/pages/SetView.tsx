import { useEffect, useState } from 'react'
import { api, MODES, type Card, type Mode, type ShelfEntry, type Sources } from '../api'
import { CardBack, CardFront } from '../cards/Card'
import { download, exportPdf, fileName, storyPng } from '../cards/export'
import { DESIGNS, setDesign, useDesign } from '../design'

const STATUS: Record<string, string> = { done: 'done', in_motion: 'in motion', on_the_table: 'still on the table', evolved: 'evolved' }

export function SetView({ year, mode, onReveal, onOpen }: { year: number; mode: Mode; onReveal: () => void; onOpen: (mode: Mode) => void }) {
  const [cards, setCards] = useState<Card[] | null>(null)
  const [open, setOpen] = useState<Card | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [hover, setHover] = useState<number | null>(null)
  const [shelf, setShelf] = useState<ShelfEntry[]>([])
  const design = useDesign()

  useEffect(() => {
    api.set(year, mode).then(setCards).catch((e: Error) => setError(e.message))
    api.shelf().then(setShelf).catch(() => {})
  }, [year, mode])
  const sets = new Set(shelf.filter((s) => s.year === year).map((s) => s.mode))

  const replace = (c: Card) => {
    setCards((cs) => cs?.map((x) => (x.id === c.id ? c : x)) ?? null)
    setOpen(c)
  }

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  if (error && !cards) return <main className="page"><p className="error">{error}</p></main>
  if (!cards) return <main className="page"><p className="muted">Loading…</p></main>
  const visible = cards.filter((c) => !c.hidden)

  return (
    <main className="page wide">
      <header className="pagehead row">
        <div>
          <p className="eyebrow">{mode === 'fun' ? 'Your year in conversations' : 'Your goals set'}</p>
          <h1>{year}</h1>
          {sets.size > 1 && (
            <div className="segmented" role="radiogroup" aria-label="Set">
              {MODES.filter((m) => sets.has(m.id)).map((m) => (
                <button key={m.id} role="radio" aria-checked={mode === m.id} className={mode === m.id ? 'on' : ''} title={m.blurb} onClick={() => onOpen(m.id)}>
                  {m.name}
                </button>
              ))}
            </div>
          )}
          <p className="lede">
            {visible.length} of {cards.length} cards shown. Open a card to edit it, hide it, or see why it says what it says.
          </p>
        </div>
        <div className="row-actions">
          <div className="segmented" role="radiogroup" aria-label="Design">
            {DESIGNS.map((d) => (
              <button key={d.id} role="radio" aria-checked={design === d.id} className={design === d.id ? 'on' : ''} title={d.blurb} onClick={() => setDesign(d.id)}>
                {d.name}
              </button>
            ))}
          </div>
          <button onClick={onReveal}>Watch the reveal</button>
          <button
            className="ghost"
            disabled={!!busy}
            onClick={() =>
              run('png', async () => {
                for (const c of visible) download(await storyPng(c), fileName(c, 'png'))
              })
            }
          >
            {busy === 'png' ? 'Rendering…' : 'Story images (9:16)'}
          </button>
          <button className="ghost" disabled={!!busy} onClick={() => run('pdf', () => exportPdf(year, cards, mode))}>
            {busy === 'pdf' ? 'Building PDF…' : 'Print PDF'}
          </button>
        </div>
      </header>
      {error && <p className="error banner">{error}</p>}

      <div className="cardgrid">
        {cards.map((c) => (
          <button
            key={c.id}
            className={`thumb ${c.hidden ? 'is-hidden' : ''}`}
            onClick={() => setOpen(c)}
            onMouseEnter={() => setHover(c.id)}
            onMouseLeave={() => setHover((h) => (h === c.id ? null : h))}
          >
            <CardFront key={`${design}-${hover === c.id ? 'a' : 's'}`} card={c} anim={hover === c.id} live design={design} />
            {c.hidden && <span className="badge">Hidden</span>}
            {c.edited && !c.hidden && <span className="badge">Edited</span>}
          </button>
        ))}
      </div>

      {open && <Detail key={`${open.id}-${open.back.title}-${open.back.line}-${open.back.body}`} card={open} onClose={() => setOpen(null)} onChange={replace} />}
    </main>
  )
}

function Detail({ card, onClose, onChange }: { card: Card; onClose: () => void; onChange: (c: Card) => void }) {
  const [title, setTitle] = useState(card.back.title)
  const [line, setLine] = useState(card.back.line)
  const [body, setBody] = useState(card.back.body)
  const [sources, setSources] = useState<Sources | null>(null)
  const [error, setError] = useState<string | null>(null)
  const design = useDesign()
  const dirty = title !== card.back.title || line !== card.back.line || body !== card.back.body

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const act = (p: Promise<Card>) => p.then(onChange).catch((e: Error) => setError(e.message))

  return (
    <div className="drawer-bg" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <span className="eyebrow">{card.back.label} · {card.type.replace(/_/g, ' ')}</span>
          <button className="ghost" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="faces">
          <CardFront key={design} card={card} anim live design={design} />
          <CardBack card={card} design={design} />
        </div>
        {error && <p className="error">{error}</p>}
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label>
          Front line
          <input value={line} onChange={(e) => setLine(e.target.value)} maxLength={90} />
        </label>
        <label>
          Back text
          <textarea rows={5} value={body} onChange={(e) => setBody(e.target.value)} />
        </label>
        {card.back.checked && card.back.checked.length > 0 && (
          <p className="muted small">The check pass adjusted this card: {card.back.checked.join('; ')}</p>
        )}
        <div className="row-actions">
          <button disabled={!dirty} onClick={() => act(api.updateCard(card.id, { title, line, body }))}>
            Save text
          </button>
          <button className="ghost" onClick={() => act(api.updateCard(card.id, { hidden: !card.hidden }))}>
            {card.hidden ? 'Show this card' : 'Hide this card'}
          </button>
          {card.edited && (
            <button className="ghost" onClick={() => act(api.resetCard(card.id))}>
              Back to original
            </button>
          )}
          <button className="ghost" onClick={async () => download(await storyPng(card), fileName(card, 'png'))}>
            PNG
          </button>
          <button className="ghost" onClick={async () => download(await storyPng(card, 'back'), fileName(card, 'back.png'))}>
            PNG (back)
          </button>
        </div>

        <h3>Why do you think this?</h3>
        {!sources ? (
          card.sources.length ? (
            <button className="ghost" onClick={() => api.sources(card.id).then(setSources).catch((e: Error) => setError(e.message))}>
              Show the conversations behind this card
            </button>
          ) : (
            <p className="muted small">This card comes from plain stats: timestamps and counts, no model involved.</p>
          )
        ) : (
          sources.threads.map((t) => (
            <div key={t.thread.id} className="source">
              <p>
                <b>{t.thread.name}</b>{' '}
                <span className="muted small">
                  · {STATUS[t.thread.status_guess] ?? t.thread.status_guess} ({Math.round((t.thread.confidence ?? 0) * 100)}% sure) · {t.thread.active_days} active days · {t.conversation_count} conversations
                </span>
              </p>
              {t.thread.before && <p className="small">Before: {t.thread.before}</p>}
              {t.thread.after && <p className="small">After: {t.thread.after}</p>}
              <ul>
                {t.conversations.slice(0, 12).map((c) => (
                  <li key={c.id}>
                    <span className="muted small">{c.date} · {c.source}</span> {c.title}
                    {c.quotes[0] && <q>{c.quotes[0]}</q>}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </aside>
    </div>
  )
}
