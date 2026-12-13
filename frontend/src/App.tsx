import { useCallback, useEffect, useState } from 'react'
import type { Mode } from './api'
import { Reveal } from './pages/Reveal'
import { SetView } from './pages/SetView'
import { Setup } from './pages/Setup'
import { Shelf } from './pages/Shelf'

type Route =
  | { name: 'setup' }
  | { name: 'shelf' }
  | { name: 'set'; year: number; mode: Mode }
  | { name: 'reveal'; year: number; mode: Mode }

function parse(hash: string): Route {
  const [, name, year, mode] = hash.replace(/^#/, '').split('/')
  const m: Mode = mode === 'fun' ? 'fun' : 'goals'
  if ((name === 'set' || name === 'reveal') && Number(year)) return { name, year: Number(year), mode: m }
  if (name === 'shelf') return { name: 'shelf' }
  return { name: 'setup' }
}

/** `#/set/2026` for the goals set (older links keep working), `#/set/2026/fun` for the fun one. */
const setPath = (page: 'set' | 'reveal', year: number, mode: Mode) => `/${page}/${year}${mode === 'goals' ? '' : `/${mode}`}`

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
    return <Reveal key={`${route.year}-${route.mode}`} year={route.year} mode={route.mode} onExit={() => go(setPath('set', route.year, route.mode))} />

  return (
    <>
      <nav className="nav">
        <a href="#/" className="brand">
          Wrapped
        </a>
        <a href="#/" className={route.name === 'setup' ? 'active' : ''}>
          Home
        </a>
        <a href="#/shelf" className={route.name === 'shelf' || route.name === 'set' ? 'active' : ''}>
          Shelf
        </a>
      </nav>
      {route.name === 'setup' && <Setup onDone={(y, m) => go(setPath('reveal', y, m))} onOpenSet={(y, m) => go(setPath('set', y, m))} />}
      {route.name === 'shelf' && <Shelf onOpen={(y, m) => go(setPath('set', y, m))} onSetup={() => go('/')} />}
      {route.name === 'set' && (
        <SetView key={`${route.year}-${route.mode}`} year={route.year} mode={route.mode} onReveal={() => go(setPath('reveal', route.year, route.mode))} onOpen={(m) => go(setPath('set', route.year, m))} />
      )}
    </>
  )
}
