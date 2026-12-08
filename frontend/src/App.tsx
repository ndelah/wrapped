import { useCallback, useEffect, useState } from 'react'
import { Reveal } from './pages/Reveal'
import { SetView } from './pages/SetView'
import { Setup } from './pages/Setup'
import { Shelf } from './pages/Shelf'

type Route = { name: 'setup' } | { name: 'shelf' } | { name: 'set'; year: number } | { name: 'reveal'; year: number }

function parse(hash: string): Route {
  const [, name, year] = hash.replace(/^#/, '').split('/')
  if ((name === 'set' || name === 'reveal') && Number(year)) return { name, year: Number(year) }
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

  if (route.name === 'reveal') return <Reveal year={route.year} onExit={() => go(`/set/${route.year}`)} />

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
      {route.name === 'setup' && <Setup onDone={(y) => go(`/reveal/${y}`)} />}
      {route.name === 'shelf' && <Shelf onOpen={(y) => go(`/set/${y}`)} onSetup={() => go('/')} />}
      {route.name === 'set' && <SetView year={route.year} onReveal={() => go(`/reveal/${route.year}`)} />}
    </>
  )
}
