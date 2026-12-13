// Live Solaris fields: each card's field is a small canvas that the shared GL renderer paints
// every frame. One requestAnimationFrame loop drives them all, skips cards that are off screen,
// lowers resolution (then frame rate) if frames run long, and stops when nothing is visible.
import { useEffect, useRef } from 'react'
import type { FieldSpec } from '../solaris'
import { renderer, type Box } from './renderer'

/** Seconds for one full loop of every card's light. */
export const LOOP = 12

type Live = { canvas: HTMLCanvasElement; spec: FieldSpec; box: Box; visible: boolean; last: number; offset: number; drawn: boolean }

const items = new Set<Live>()
let raf = 0
let quality = 1
let slow = 0
const reduced = () => typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches

// A hook for recorded previews: `?render` freezes the clock so frames can be stepped exactly.
type Manual = { time: number }
let manual: Manual | null = null
if (typeof location !== 'undefined' && /[?&]render\b/.test(location.search)) {
  manual = { time: 0 }
  ;(window as unknown as { __solarisStep: (t: number) => number }).__solarisStep = (t: number) => {
    manual!.time = t
    let n = 0
    for (const it of items) {
      if (paint(it, t)) n++
    }
    return n
  }
}

function paint(it: Live, time: number): boolean {
  const r = renderer()
  if (!r) return false
  const rect = it.canvas.getBoundingClientRect()
  if (rect.width < 2 || rect.height < 2) return false
  const dpr = Math.min(window.devicePixelRatio || 1, 2) * (manual ? 1 : quality)
  let pw = Math.round(rect.width * dpr)
  let ph = Math.round(rect.height * dpr)
  const cap = 1600
  if (Math.max(pw, ph) > cap) {
    const k = cap / Math.max(pw, ph)
    pw = Math.round(pw * k)
    ph = Math.round(ph * k)
  }
  if (it.canvas.width !== pw || it.canvas.height !== ph) {
    it.canvas.width = pw
    it.canvas.height = ph
  }
  const phase = (((time / LOOP + it.offset) % 1) + 1) % 1
  r.draw(it.spec, it.box, pw, ph, phase, !reduced(), Math.floor(time * 24))
  r.blit(it.canvas.getContext('2d')!, pw, ph)
  it.drawn = true
  return true
}

function tick(now: number) {
  raf = 0
  if (manual) return
  const vis = [...items].filter((i) => i.visible)
  if (!vis.length) return
  const still = reduced()
  const t0 = performance.now()
  // With many cards in view, alternate them at half rate rather than drop the whole page.
  const interval = vis.length > 6 || slow > 2 ? 1000 / 30 : 0
  for (const it of vis) {
    if (still && it.drawn) continue
    if (now - it.last < interval - 4) continue
    it.last = now
    paint(it, now / 1000)
  }
  const dt = performance.now() - t0
  if (dt > 14) {
    quality = Math.max(0.5, quality - 0.08)
    if (quality <= 0.5) slow++
  } else if (dt < 6 && quality < 1) quality = Math.min(1, quality + 0.02)
  if (!still || vis.some((i) => !i.drawn)) raf = requestAnimationFrame(tick)
}

function wake() {
  if (!raf && !manual) raf = requestAnimationFrame(tick)
}

/** A canvas (inside an SVG foreignObject) that loops the field's light. */
export function LiveField({ spec, box, x, y, w, h }: { spec: FieldSpec; box: Box; x: number; y: number; w: number; h: number }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const key = JSON.stringify([spec, box])
  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const it: Live = { canvas, spec, box, visible: true, last: 0, offset: ((spec.seed * 0.6180339) % 1) || 0, drawn: false }
    items.add(it)
    let io: IntersectionObserver | undefined
    if (typeof IntersectionObserver !== 'undefined') {
      io = new IntersectionObserver(([e]) => {
        it.visible = e.isIntersecting
        if (it.visible) wake()
      })
      io.observe(canvas)
    }
    if (manual) paint(it, manual.time)
    wake()
    return () => {
      io?.disconnect()
      items.delete(it)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return (
    <foreignObject x={x} y={y} width={w} height={h} pointerEvents="none">
      <canvas ref={ref} style={{ width: '100%', height: '100%', display: 'block' }} />
    </foreignObject>
  )
}
