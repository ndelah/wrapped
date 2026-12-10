// Which visual design the cards are drawn in. Solaris is the main design; Generative stays
// available as an alternative. Kept in the browser (localStorage), so it can
// be switched at any time without regenerating the set: the card data is the same, only the
// renderer changes.
import { useSyncExternalStore } from 'react'

export type Design = 'generative' | 'solaris'

export const DESIGNS: { id: Design; name: string; blurb: string }[] = [
  { id: 'solaris', name: 'Solaris gradient club', blurb: 'Grainy glowing gradients: suns, eclipses, light bands.' },
  { id: 'generative', name: 'Generative', blurb: 'Flow fields and tree rings drawn from your data.' },
]

const KEY = 'wrapped.design'
const listeners = new Set<() => void>()

function read(): Design {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'generative' ? 'generative' : 'solaris'
  } catch {
    return 'solaris'
  }
}

let current: Design = typeof localStorage === 'undefined' ? 'solaris' : read()

export function getDesign(): Design {
  return current
}

export function setDesign(d: Design) {
  current = d
  try {
    localStorage.setItem(KEY, d)
  } catch {
    /* private mode: keep it for this visit only */
  }
  listeners.forEach((l) => l())
}

export function useDesign(): Design {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    getDesign,
    getDesign,
  )
}
