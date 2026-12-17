// Solaris gradient club: grainy, glowing gradient fields (suns, eclipses, light bands,
// liquid colour, rays, arcs), drawn pixel by pixel into a canvas and embedded as an image.
//
// Rasterising keeps the look identical everywhere: on screen, in the 9:16 PNG and in the
// print PDF (cairosvg has no blur or turbulence filters, but it draws embedded images).
// Every field is a value t in [0, 1] that indexes a dark-to-light colour ramp; the grain
// is noise added to t before the lookup, which gives the dithered, riso-like texture.

import { renderStill } from './gl/renderer'

export type Ramp = { name: string; stops: string[] }

// Dark to light. One ramp per set, picked from the set's generative palette.
export const RAMPS: Record<string, Ramp> = {
  solar: { name: 'Solar', stops: ['#120403', '#5a0c06', '#c4160b', '#ff4a12', '#ff9a1f', '#ffd35a', '#fff4dc'] },
  orchid: { name: 'Orchid', stops: ['#14051f', '#4a1490', '#7b3ff2', '#d6409f', '#ff5a36', '#ffa040', '#ffe0b0'] },
  dawn: { name: 'Dawn', stops: ['#1d0b1e', '#6b1420', '#e0321c', '#ff8a2a', '#ffd36a', '#f3f0c4', '#a9dcc0'] },
  deepsea: { name: 'Deep sea', stops: ['#04100f', '#0b3036', '#1d5a5c', '#b8231a', '#ff5a1f', '#ffa24a', '#ffe2b8'] },
  ultramarine: { name: 'Ultramarine', stops: ['#050a3a', '#0f2ac2', '#2f5bff', '#9a8cff', '#ff6a3d', '#ffb48a', '#fff0e6'] },
  lilac: { name: 'Lilac', stops: ['#120f24', '#3a1838', '#c4160b', '#ff5a1f', '#ffa77a', '#f2c3d6', '#cfc8f4'] },
}

const FROM_PALETTE: Record<string, string> = {
  ember: 'solar',
  dusk: 'orchid',
  riso: 'dawn',
  tide: 'deepsea',
  night: 'ultramarine',
  fjord: 'lilac',
}

export function rampFor(paletteName: string, seed = 0): Ramp {
  const key = FROM_PALETTE[paletteName] ?? Object.keys(RAMPS)[seed % 6]
  return RAMPS[key]
}

/** The ramp a card is drawn with in the Solaris design. */
export function solarisRamp(card: { art: { palette: { name: string }; seed: number } }): Ramp {
  return rampFor(card.art.palette.name, card.art.seed)
}

export type Motif =
  | { kind: 'sun'; x: number; y: number; r: number; sky?: number }
  | { kind: 'eclipse'; r?: number }
  | { kind: 'bands'; values: number[] }
  | { kind: 'liquid'; zoom?: number }
  | { kind: 'rays'; count: number; dome?: number }
  | { kind: 'arcs'; width?: number }
  /** A dark, faintly clouded field for cards that carry orbs. */
  | { kind: 'void' }

/** A glowing orb drawn into the field (GL only), in field units: x across, y down, r radius. */
export type OrbSpec = { x: number; y: number; r: number; phase?: number }

export type FieldSpec = {
  motif: Motif
  seed: number
  ramp: Ramp
  /** Darken toward the ramp's dark end between two heights (0 = top, 1 = bottom), for text. */
  shade?: { from: number; to: number; amount: number }
  /** Flip the ramp (light end becomes dark). */
  invert?: boolean
  grain?: number
  orbs?: OrbSpec[]
}

// ---------- noise ----------

function hash(ix: number, iy: number, seed: number): number {
  let h = (ix * 374761393 + iy * 668265263 + seed * 2246822519) | 0
  h = Math.imul(h ^ (h >>> 13), 1274126177)
  h ^= h >>> 16
  return (h >>> 0) / 4294967296
}

function vnoise(x: number, y: number, seed: number): number {
  const x0 = Math.floor(x)
  const y0 = Math.floor(y)
  const fx = x - x0
  const fy = y - y0
  const sx = fx * fx * (3 - 2 * fx)
  const sy = fy * fy * (3 - 2 * fy)
  const a = hash(x0, y0, seed)
  const b = hash(x0 + 1, y0, seed)
  const c = hash(x0, y0 + 1, seed)
  const d = hash(x0 + 1, y0 + 1, seed)
  return a + (b - a) * sx + (c - a) * sy + (a - b - c + d) * sx * sy
}

function fbm(x: number, y: number, seed: number, oct = 4): number {
  let v = 0
  let amp = 0.5
  let f = 1
  for (let i = 0; i < oct; i++) {
    v += amp * vnoise(x * f, y * f, seed + i * 101)
    f *= 2.02
    amp *= 0.5
  }
  return v / (1 - Math.pow(0.5, oct))
}

const clamp = (v: number) => (v < 0 ? 0 : v > 1 ? 1 : v)
const smooth = (a: number, b: number, v: number) => {
  const t = clamp((v - a) / (b - a))
  return t * t * (3 - 2 * t)
}

// ---------- motifs ----------
// X runs 0..1 across the trim width; Y is in the same units (so circles stay round);
// A is the height in width units (1.397 for a full card).

type Field = (X: number, Y: number, A: number) => number

function field(spec: FieldSpec): Field {
  const { motif: m, seed } = spec
  const warp = (X: number, Y: number) => (fbm(X * 2.5, Y * 2.5, seed + 7, 3) - 0.5) * 0.08
  switch (m.kind) {
    case 'sun': {
      const sky = m.sky ?? 0.55
      return (X, Y, A) => {
        const d = Math.hypot(X - m.x, Y - m.y * A) + warp(X, Y)
        const glow = Math.exp(-((d / m.r) ** 2))
        const halo = Math.exp(-((d / (m.r * 2.6)) ** 2))
        const core = Math.exp(-((d / (m.r * 0.32)) ** 2))
        const base = sky * clamp(1 - Math.abs(Y - m.y * A) / (A * 0.9))
        return clamp(base * 0.55 + halo * 0.3 + glow * 0.55 + core * 0.35)
      }
    }
    case 'eclipse': {
      const R = m.r ?? 0.6
      return (X, Y, A) => {
        const d1 = Math.hypot(X - 0.5, Y + 0.14)
        const d2 = Math.hypot(X - 0.5, Y - A - 0.14)
        const d = Math.min(d1, d2)
        const rim = Math.exp(-(((d - R) / 0.014) ** 2))
        const soft = Math.exp(-(((d - R) / 0.06) ** 2))
        if (d < R) {
          const k = d / R
          return clamp(0.04 + 0.62 * k ** 4 + 0.22 * soft + 0.3 * rim)
        }
        const out = d - R
        return clamp(0.62 + 0.3 * smooth(0, 0.3, out) + 0.25 * soft + 0.3 * rim + warp(X, Y))
      }
    }
    case 'bands': {
      const vals = m.values.length ? m.values : [0.5]
      const n = vals.length
      return (X, Y, A) => {
        const pos = clamp(X) * n
        const i = Math.min(n - 1, Math.floor(pos))
        const fx = pos - i
        const ny = Y / A
        const lift = 0.42 * vals[i]
        return clamp(1 - smooth(-0.05, 0.95, ny - lift + 0.22 * (1 - fx) + 0.08) + warp(X, Y) * 0.6)
      }
    }
    case 'liquid': {
      const z = m.zoom ?? 2.1
      return (X, Y) => {
        const px = X * z
        const py = Y * z
        const qx = fbm(px, py, seed)
        const qy = fbm(px + 5.2, py + 1.3, seed)
        const rx = fbm(px + 3.2 * qx + 1.7, py + 3.2 * qy + 9.2, seed + 3)
        const ry = fbm(px + 3.2 * qx + 8.3, py + 3.2 * qy + 2.8, seed + 3)
        const v = fbm(px + 2.6 * rx, py + 2.6 * ry, seed + 5)
        return smooth(0.28, 0.78, v)
      }
    }
    case 'rays': {
      const k = Math.max(5, m.count)
      const Rd = m.dome ?? 0.42
      return (X, Y, A) => {
        const oy = A * 0.86
        const dx = X - 0.5
        const dy = Y - oy
        const d = Math.hypot(dx, dy)
        if (d < Rd) return clamp(0.02 + 0.3 * Math.exp((d - Rd) / 0.03) + 0.04 * (1 - d / Rd))
        const a = Math.atan2(dy, dx)
        const ray = Math.pow(Math.abs(Math.cos((a * k) / 2)), 70)
        const near = Math.exp(-(d - Rd) / 0.22)
        return clamp(0.42 + 0.22 * (1 - Y / A) + 0.4 * near + 0.38 * ray * (0.4 + 0.6 * near) + warp(X, Y))
      }
    }
    case 'void':
      return (X, Y) => 0.02 + 0.09 * smooth(0.35, 0.9, fbm(X * 1.6, Y * 1.6, seed + 13))
    case 'arcs': {
      const w = m.width ?? 0.075
      return (X, Y, A) => {
        const off = warp(X, Y) * 1.5
        const d1 = Math.hypot(X - 1.55, Y - 0.3) - 0.95 + off
        const d2 = Math.hypot(X + 0.55, Y - A + 0.3) - 0.95 + off
        const e = Math.max(Math.exp(-((d1 / w) ** 2)), Math.exp(-((d2 / w) ** 2)))
        const core = Math.max(Math.exp(-((d1 / (w * 0.3)) ** 2)), Math.exp(-((d2 / (w * 0.3)) ** 2)))
        const inside = d1 < 0 || d2 < 0 ? 0.12 : 0.3
        return clamp(inside + 0.62 * e + 0.25 * core)
      }
    }
  }
}

// ---------- colour ----------

function hexRgb(h: string): [number, number, number] {
  const n = parseInt(h.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

const LUT_N = 1024
const luts = new Map<string, Uint8ClampedArray>()

function lut(ramp: Ramp, invert?: boolean): Uint8ClampedArray {
  const key = ramp.name + (invert ? '-i' : '')
  const hit = luts.get(key)
  if (hit) return hit
  const stops = (invert ? [...ramp.stops].reverse() : ramp.stops).map(hexRgb)
  const out = new Uint8ClampedArray(LUT_N * 3)
  for (let i = 0; i < LUT_N; i++) {
    const p = (i / (LUT_N - 1)) * (stops.length - 1)
    const j = Math.min(stops.length - 2, Math.floor(p))
    const f = p - j
    for (let c = 0; c < 3; c++) out[i * 3 + c] = stops[j][c] + (stops[j + 1][c] - stops[j][c]) * f
  }
  luts.set(key, out)
  return out
}

export function rampColor(ramp: Ramp, t: number): string {
  const l = lut(ramp)
  const i = Math.round(clamp(t) * (LUT_N - 1)) * 3
  return `rgb(${l[i]},${l[i + 1]},${l[i + 2]})`
}

// ---------- rendering ----------

const cache = new Map<string, string>()

/**
 * Render a field covering a w x h box (card units) plus `bleed` on every side, at `scale`
 * pixels per unit, and return it as a JPEG data URL. Results are cached.
 */
export function renderField(spec: FieldSpec, w: number, h: number, bleed = 0, scale = 1.25): string {
  const key = JSON.stringify([spec, w, h, bleed, scale])
  const hit = cache.get(key)
  if (hit) return hit
  if (typeof document === 'undefined') return ''

  // The GPU renderer draws the poster as the first frame of the live loop, with real bloom.
  const still = renderStill(spec, { w, h, bleed }, Math.round((w + 2 * bleed) * scale), Math.round((h + 2 * bleed) * scale))
  if (still) {
    if (cache.size > 60) cache.delete(cache.keys().next().value as string)
    cache.set(key, still)
    return still
  }

  const PW = Math.round((w + 2 * bleed) * scale)
  const PH = Math.round((h + 2 * bleed) * scale)
  const f = field(spec)
  const A = h / w
  const toX = (px: number) => (px / scale - bleed) / w
  const toY = (py: number) => (py / scale - bleed) / w

  // Fields are smooth: evaluate on a coarse grid and interpolate, then add grain per pixel.
  const STEP = 3
  const GW = Math.ceil(PW / STEP) + 2
  const GH = Math.ceil(PH / STEP) + 2
  const grid = new Float32Array(GW * GH)
  for (let gy = 0; gy < GH; gy++) {
    for (let gx = 0; gx < GW; gx++) grid[gy * GW + gx] = f(toX(gx * STEP), toY(gy * STEP), A)
  }

  const canvas = document.createElement('canvas')
  canvas.width = PW
  canvas.height = PH
  const ctx = canvas.getContext('2d')!
  const img = ctx.createImageData(PW, PH)
  const data = img.data
  const L = lut(spec.ramp, spec.invert)
  const grain = spec.grain ?? 0.075
  const shade = spec.shade
  let r = (spec.seed ^ 0x5bd1e995) >>> 0
  const rand = () => {
    r ^= r << 13
    r ^= r >>> 17
    r ^= r << 5
    return (r >>> 0) / 4294967296
  }
  for (let py = 0; py < PH; py++) {
    const gyf = py / STEP
    const gy = Math.floor(gyf)
    const fy = gyf - gy
    const sh = shade ? 1 - shade.amount * smooth(shade.from, shade.to, toY(py) / A) : 1
    for (let px = 0; px < PW; px++) {
      const gxf = px / STEP
      const gx = Math.floor(gxf)
      const fx = gxf - gx
      const i0 = gy * GW + gx
      const top = grid[i0] + (grid[i0 + 1] - grid[i0]) * fx
      const bot = grid[i0 + GW] + (grid[i0 + GW + 1] - grid[i0 + GW]) * fx
      let t = (top + (bot - top) * fy) * sh
      // Two noise samples summed: a soft triangular grain rather than harsh salt and pepper.
      t += (rand() + rand() - 1) * grain
      const li = Math.round(clamp(t) * (LUT_N - 1)) * 3
      const lum = (rand() - 0.5) * 14
      const o = (py * PW + px) * 4
      data[o] = L[li] + lum
      data[o + 1] = L[li + 1] + lum
      data[o + 2] = L[li + 2] + lum
      data[o + 3] = 255
    }
  }
  ctx.putImageData(img, 0, 0)
  const url = canvas.toDataURL('image/jpeg', 0.9)
  if (cache.size > 60) cache.delete(cache.keys().next().value as string)
  cache.set(key, url)
  return url
}

let grainTile: string | null = null

/** A small transparent tile of light and dark specks, to give vector shapes the same grain. */
export function grainPattern(): string {
  if (grainTile !== null) return grainTile
  if (typeof document === 'undefined') return ''
  const N = 180
  const canvas = document.createElement('canvas')
  canvas.width = N
  canvas.height = N
  const ctx = canvas.getContext('2d')!
  const img = ctx.createImageData(N, N)
  let s = 0x9e3779b9
  for (let i = 0; i < N * N; i++) {
    s ^= s << 13
    s ^= s >>> 17
    s ^= s << 5
    const v = (s >>> 0) / 4294967296
    const light = v > 0.5
    img.data[i * 4] = img.data[i * 4 + 1] = img.data[i * 4 + 2] = light ? 255 : 0
    img.data[i * 4 + 3] = Math.abs(v - 0.5) * 2 * 46
  }
  ctx.putImageData(img, 0, 0)
  grainTile = canvas.toDataURL('image/png')
  return grainTile
}
