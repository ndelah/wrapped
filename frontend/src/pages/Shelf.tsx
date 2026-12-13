import { useEffect, useState } from 'react'
import { api, type Mode, type ShelfEntry } from '../api'
import { CardFront } from '../cards/Card'
import { useDesign } from '../design'

export function Shelf({ onOpen, onSetup }: { onOpen: (year: number, mode: Mode) => void; onSetup: () => void }) {
  const [sets, setSets] = useState<ShelfEntry[] | null>(null)
  const design = useDesign()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.shelf().then(setSets).catch((e: Error) => setError(e.message))
  }, [])

  return (
    <main className="page wide">
      <header className="pagehead">
        <p className="eyebrow">Shelf</p>
        <h1>Your sets</h1>
        <p className="lede">One goals set and one fun set per year. They collect over time.</p>
      </header>
      {error && <p className="error">{error}</p>}
      {sets && sets.length === 0 && (
        <div className="empty">
          <p>No sets yet.</p>
          <button onClick={onSetup}>Make your first set</button>
        </div>
      )}
      <div className="shelf">
        {sets?.map((s) => (
          <button key={`${s.year}-${s.mode}`} className="shelf-item" onClick={() => onOpen(s.year, s.mode)}>
            {s.cover ? <CardFront card={s.cover} live design={design} /> : <div className="placeholder">{s.year}</div>}
            <span>
              <b>{s.year}</b> · {s.mode === 'fun' ? 'Fun' : 'Goals'} · {s.cards} cards
            </span>
          </button>
        ))}
      </div>
    </main>
  )
}
