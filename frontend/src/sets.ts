// How a set is named across the app: its year, its kind (Goals or Fun) and its version.
import type { Card, Mode } from './api'

export const MODE_NAME: Record<Mode, string> = { goals: 'Goals', fun: 'Fun' }
export const MODE_TAG: Record<Mode, string> = { goals: 'Goals set', fun: 'Year in conversations' }

/** `#/set/2026` is the latest goals set; `#/set/2026/fun/3` is version 3 of the fun set. */
export function setPath(page: 'set' | 'reveal', year: number, mode: Mode, version?: number) {
  const tail = mode !== 'goals' || version ? `/${mode}${version ? `/${version}` : ''}` : ''
  return `/${page}/${year}${tail}`
}

/** The small line printed on a cover, e.g. "YEAR IN CONVERSATIONS · V2". */
export function coverTag(card: Card): string {
  const mode = (card.mode ?? 'goals') as Mode
  return `${MODE_TAG[mode]}${card.version ? ` · v${card.version}` : ''}`.toUpperCase()
}

export function madeOn(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`)
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}
