import { useCallback, useEffect, useState } from 'react'
import type { Mode } from './api'
import { Reveal } from './pages/Reveal'
import { SetView } from './pages/SetView'
import { Setup } from './pages/Setup'
import { Shelf } from './pages/Shelf'
import { setPath } from './sets'

type SetRef = { year: number; mode: Mode; version?: number }
type Route = { name: 'setup' } | { name: 'shelf' } | ({ name: 'set' } & SetRef) | ({ name: 'reveal' } & SetRef)

function parse(hash: string): Route {
  const [, name, year, mode, version] = hash.replace(/^#/, '').split('/')
  const m: Mode = mode === 'fun' ? 'fun' : 'goals'
  const v = Number(version) || undefined
  if ((name === 'set' || name === 'reveal') && Number(year)) return { name, year: Number(year), mode: m, version: v }
  if (name === 'shelf') return { name: 'shelf' }
  return { name: 'setup' }
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash))

  useEffect(() => {
    const onHash = () => setRoute(parse(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const go = useCallback((path: string) => {
    window.location.hash = path
  }, [])

  if (route.name === 'reveal')
    return (
      <Reveal
        key={`${route.year}-${route.mode}-${route.version ?? 'latest'}`}
        year={route.year}
        mode={route.mode}
        version={route.version}
        onExit={() => go(setPath('set', route.year, route.mode, route.version))}
      />
    )

  return (
    <>
      <nav className="nav">
        <a href="#/" className="brand">
          Wrapped
        </a>
        <a href="#/" className={route.name === 'setup' ? 'active' : ''}>
          Make
        </a>
        <a href="#/shelf" className={route.name === 'shelf' || route.name === 'set' ? 'active' : ''}>
          Shelf
        </a>
      </nav>
      {route.name === 'setup' && <Setup onDone={(y, m) => go(setPath('reveal', y, m))} />}
      {route.name === 'shelf' && <Shelf onOpen={(y, m, v) => go(setPath('set', y, m, v))} onSetup={() => go('/')} />}
      {route.name === 'set' && (
        <SetView
          key={`${route.year}-${route.mode}-${route.version ?? 'latest'}`}
          year={route.year}
          mode={route.mode}
          version={route.version}
          onReveal={(v) => go(setPath('reveal', route.year, route.mode, v))}
          onOpen={(m, v) => go(setPath('set', route.year, m, v))}
          onGone={() => go('/shelf')}
        />
      )}
    </>
  )
}
