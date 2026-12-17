import { useEffect, useState } from 'react'
import { api, type Mode, type ShelfEntry } from '../api'
import { CardFront } from '../cards/Card'
import { useDesign } from '../design'
import { MODE_NAME, madeOn } from '../sets'

const shortModel = (m: string | null) => (m ? m.split('/').pop() : null)

export function Shelf({ onOpen, onSetup }: { onOpen: (year: number, mode: Mode, version: number) => void; onSetup: () => void }) {
  const [sets, setSets] = useState<ShelfEntry[] | null>(null)
  const design = useDesign()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.shelf().then(setSets).catch((e: Error) => setError(e.message))
  }, [])

  const years = Array.from(new Set((sets ?? []).map((s) => s.year)))

  return (
    <main className="page wide">
      <header className="pagehead">
        <p className="eyebrow">Shelf</p>
        <h1>Your sets</h1>
        <p className="lede">Every set you make is kept, Goals and Fun, each run as a new version. Open one to compare, edit or delete it.</p>
      </header>
      {error && <p className="error">{error}</p>}
      {sets && sets.length === 0 && (
        <div className="empty">
          <p>No sets yet.</p>
          <button onClick={onSetup}>Make your first set</button>
        </div>
      )}
      {years.map((year) => (
        <section key={year} className="shelf-year">
          <h2>{year}</h2>
          <div className="shelf">
            {sets!
              .filter((s) => s.year === year)
              .map((s) => (
                <button key={`${s.mode}-${s.version}`} className="shelf-item" onClick={() => onOpen(s.year, s.mode, s.version)}>
                  {s.cover ? <CardFront card={s.cover} live design={design} /> : <div className="placeholder">{s.year}</div>}
                  <span className="shelf-title">
                    <span className={`set-badge ${s.mode}`}>{MODE_NAME[s.mode]}</span>
                    <b>v{s.version}</b>
                    {s.latest && <span className="muted small">latest</span>}
                  </span>
                  <span className="muted small">
                    {[madeOn(s.created), `${s.cards} cards`, shortModel(s.model)].filter(Boolean).join(' · ')}
                  </span>
                </button>
              ))}
          </div>
        </section>
      ))}
    </main>
  )
}
