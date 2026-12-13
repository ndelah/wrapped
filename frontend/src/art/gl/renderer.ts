// One shared WebGL2 context renders every Solaris field: live cards ask it for a frame and copy
// the result into their own 2D canvas, and exports ask it for a still. Sharing one context keeps
// a full grid of cards well under the browser's limit on live GL contexts.
import type { FieldSpec, Ramp } from '../solaris'
import { COMPOSITE, DOWN, PREFILTER, SCENE, UP, VERT } from './shaders'

export type Box = { w: number; h: number; bleed: number }

const MOTIF_ID = { sun: 0, eclipse: 1, bands: 2, liquid: 3, rays: 4, arcs: 5, void: 6 } as const
const LEVELS = 6

type Prog = { p: WebGLProgram; u: Record<string, WebGLUniformLocation | null> }
type Target = { tex: WebGLTexture; fb: WebGLFramebuffer; w: number; h: number }
type Chain = { scene: Target; bright: Target; down: Target[]; up: Target[] }

class Renderer {
  canvas: HTMLCanvasElement
  gl: WebGL2RenderingContext
  progs: Record<'scene' | 'pre' | 'down' | 'up' | 'comp', Prog>
  float: boolean
  chains = new Map<string, Chain>()
  ramps = new Map<string, WebGLTexture>()
  lost = false

  constructor() {
    this.canvas = document.createElement('canvas')
    this.canvas.width = 2
    this.canvas.height = 2
    const gl = this.canvas.getContext('webgl2', { alpha: false, antialias: false, preserveDrawingBuffer: true, premultipliedAlpha: false, powerPreference: 'high-performance' })
    if (!gl) throw new Error('no webgl2')
    this.gl = gl
    this.float = !!gl.getExtension('EXT_color_buffer_float')
    gl.getExtension('OES_texture_float_linear')
    this.canvas.addEventListener('webglcontextlost', (e) => {
      e.preventDefault()
      this.lost = true
    })
    const buf = gl.createBuffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, buf)
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
    this.progs = {
      scene: this.program(SCENE),
      pre: this.program(PREFILTER),
      down: this.program(DOWN),
      up: this.program(UP),
      comp: this.program(COMPOSITE),
    }
  }

  program(frag: string): Prog {
    const gl = this.gl
    const sh = (type: number, src: string) => {
      const s = gl.createShader(type)!
      gl.shaderSource(s, src)
      gl.compileShader(s)
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? 'shader')
      return s
    }
    const p = gl.createProgram()!
    gl.attachShader(p, sh(gl.VERTEX_SHADER, VERT))
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, frag))
    gl.bindAttribLocation(p, 0, 'aPos')
    gl.linkProgram(p)
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? 'link')
    const u: Prog['u'] = {}
    const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) as number
    for (let i = 0; i < n; i++) {
      const name = gl.getActiveUniform(p, i)!.name.replace(/\[0\]$/, '')
      u[name] = gl.getUniformLocation(p, name)
    }
    return { p, u }
  }

  target(w: number, h: number): Target {
    const gl = this.gl
    const tex = gl.createTexture()!
    gl.bindTexture(gl.TEXTURE_2D, tex)
    if (this.float) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null)
    else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
    const fb = gl.createFramebuffer()!
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0)
    return { tex, fb, w, h }
  }

  chain(w: number, h: number): Chain {
    const key = `${w}x${h}`
    const hit = this.chains.get(key)
    if (hit) {
      this.chains.delete(key)
      this.chains.set(key, hit)
      return hit
    }
    const gl = this.gl
    const bw = Math.max(1, w >> 1)
    const bh = Math.max(1, h >> 1)
    const down: Target[] = []
    const up: Target[] = []
    for (let i = 0; i < LEVELS; i++) {
      const lw = Math.max(1, bw >> (i + 1))
      const lh = Math.max(1, bh >> (i + 1))
      down.push(this.target(lw, lh))
    }
    for (let i = 0; i < LEVELS; i++) up.push(this.target(i === 0 ? bw : down[i - 1].w, i === 0 ? bh : down[i - 1].h))
    const c = { scene: this.target(w, h), bright: this.target(bw, bh), down, up }
    this.chains.set(key, c)
    while (this.chains.size > 6) {
      const [k, old] = this.chains.entries().next().value as [string, Chain]
      for (const t of [old.scene, old.bright, ...old.down, ...old.up]) {
        gl.deleteTexture(t.tex)
        gl.deleteFramebuffer(t.fb)
      }
      this.chains.delete(k)
    }
    return c
  }

  rampTex(ramp: Ramp, invert?: boolean): WebGLTexture {
    const key = ramp.name + (invert ? '-i' : '')
    const hit = this.ramps.get(key)
    if (hit) return hit
    const gl = this.gl
    const stops = (invert ? [...ramp.stops].reverse() : ramp.stops).map((h) => {
      const n = parseInt(h.slice(1), 16)
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
    })
    const N = 512
    const data = new Uint8Array(N * 4)
    for (let i = 0; i < N; i++) {
      const p = (i / (N - 1)) * (stops.length - 1)
      const j = Math.min(stops.length - 2, Math.floor(p))
      const f = p - j
      for (let c = 0; c < 3; c++) data[i * 4 + c] = stops[j][c] + (stops[j + 1][c] - stops[j][c]) * f
      data[i * 4 + 3] = 255
    }
    const tex = gl.createTexture()!
    gl.bindTexture(gl.TEXTURE_2D, tex)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, N, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, data)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
    this.ramps.set(key, tex)
    return tex
  }

  pass(prog: Prog, out: Target | null, w: number, h: number, tex: [string, WebGLTexture][], set?: (u: Prog['u']) => void) {
    const gl = this.gl
    gl.useProgram(prog.p)
    gl.bindFramebuffer(gl.FRAMEBUFFER, out ? out.fb : null)
    gl.viewport(0, 0, w, h)
    tex.forEach(([name, t], i) => {
      gl.activeTexture(gl.TEXTURE0 + i)
      gl.bindTexture(gl.TEXTURE_2D, t)
      gl.uniform1i(prog.u[name], i)
    })
    set?.(prog.u)
    gl.enableVertexAttribArray(0)
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  /** Draw one frame of a field into the GL canvas's bottom-left w x h pixels. */
  draw(spec: FieldSpec, box: Box, w: number, h: number, phase: number, live: boolean, frame: number) {
    const gl = this.gl
    if (this.canvas.width < w || this.canvas.height < h) {
      this.canvas.width = Math.max(this.canvas.width, w)
      this.canvas.height = Math.max(this.canvas.height, h)
    }
    const ch = this.chain(w, h)
    const scale = this.float ? 1 : 0.25
    const m = spec.motif
    const P = [0, 0, 0, 0]
    const vals = new Float32Array(12)
    let nv = 0
    switch (m.kind) {
      case 'sun':
        P.splice(0, 4, m.x, m.y, m.r, m.sky ?? 0.55)
        break
      case 'eclipse':
        P[0] = m.r ?? 0.6
        break
      case 'bands':
        nv = Math.min(12, m.values.length || 1)
        for (let i = 0; i < nv; i++) vals[i] = m.values[i] ?? 0.5
        if (!m.values.length) vals[0] = 0.5
        break
      case 'liquid':
        P[0] = m.zoom ?? 2.1
        break
      case 'rays':
        P[0] = m.count
        P[1] = m.dome ?? 0.42
        break
      case 'arcs':
        P[0] = m.width ?? 0.075
        break
    }
    const orbs = new Float32Array(48)
    const no = Math.min(12, spec.orbs?.length ?? 0)
    for (let i = 0; i < no; i++) {
      const o = spec.orbs![i]
      orbs.set([o.x, o.y, o.r, o.phase ?? i * 0.137], i * 4)
    }
    const sh = spec.shade ?? { from: 0, to: 1, amount: 0 }
    this.pass(this.progs.scene, ch.scene, w, h, [['uRamp', this.rampTex(spec.ramp, spec.invert)]], (u) => {
      gl.uniform2f(u.uRes, w, h)
      gl.uniform3f(u.uBox, box.w, box.h, box.bleed)
      gl.uniform1i(u.uMotif, MOTIF_ID[m.kind])
      gl.uniform4f(u.uP, P[0], P[1], P[2], P[3])
      gl.uniform1fv(u.uVals, vals)
      gl.uniform1i(u.uNV, nv)
      gl.uniform4fv(u.uOrbs, orbs)
      gl.uniform1i(u.uNO, no)
      gl.uniform1f(u.uSeed, spec.seed % 9973)
      gl.uniform1f(u.uPhase, phase)
      gl.uniform1f(u.uFrame, frame % 97)
      gl.uniform1f(u.uLive, live ? 1 : 0)
      gl.uniform1f(u.uGrain, spec.grain ?? 0.075)
      gl.uniform3f(u.uShade, sh.from, sh.to, sh.amount)
      gl.uniform1f(u.uScale, scale)
    })
    // Bloom chain.
    this.pass(this.progs.pre, ch.bright, ch.bright.w, ch.bright.h, [['uTex', ch.scene.tex]], (u) => {
      gl.uniform2f(u.uTexel, 1 / w, 1 / h)
      gl.uniform1f(u.uScale, scale)
    })
    let src = ch.bright
    for (const d of ch.down) {
      this.pass(this.progs.down, d, d.w, d.h, [['uTex', src.tex]], (u) => gl.uniform2f(u.uTexel, 1 / src.w, 1 / src.h))
      src = d
    }
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE)
    // Up: each level starts from the coarser one and adds its own detail back.
    for (let i = LEVELS - 1; i >= 0; i--) {
      const out = ch.up[i]
      const from = i === LEVELS - 1 ? ch.down[LEVELS - 1] : ch.up[i + 1]
      gl.disable(gl.BLEND)
      this.pass(this.progs.up, out, out.w, out.h, [['uTex', from.tex]], (u) => {
        gl.uniform2f(u.uTexel, 1 / from.w, 1 / from.h)
        gl.uniform1f(u.uWeight, 1)
      })
      gl.enable(gl.BLEND)
      const self = i === 0 ? ch.bright : ch.down[i - 1]
      this.pass(this.progs.up, out, out.w, out.h, [['uTex', self.tex]], (u) => {
        gl.uniform2f(u.uTexel, 1 / self.w, 1 / self.h)
        gl.uniform1f(u.uWeight, 0.6)
      })
    }
    gl.disable(gl.BLEND)
    // Where the light comes from, for volumetric rays (suns and the rising dome).
    let light: [number, number] | null = null
    const A = box.h / box.w
    const toUv = (X: number, Y: number): [number, number] => [(X * box.w + box.bleed) / (box.w + 2 * box.bleed), 1 - (Y * box.w + box.bleed) / (box.h + 2 * box.bleed)]
    if (m.kind === 'sun') light = toUv(m.x, m.y * A)
    if (m.kind === 'rays') light = toUv(0.5, A * 0.86 - (m.dome ?? 0.42) * 0.6)
    const flicker = live ? 1 + 0.12 * Math.sin(phase * Math.PI * 2 * 3) : 1
    this.pass(this.progs.comp, null, w, h, [['uScene', ch.scene.tex], ['uBloom', ch.up[0].tex], ['uBloomSrc', ch.bright.tex]], (u) => {
      gl.uniform2f(u.uLight, light ? light[0] : 0.5, light ? light[1] : 0.5)
      gl.uniform1f(u.uRays, light ? (live ? 0.9 : 0.6) * flicker : 0)
      gl.uniform1f(u.uAspect, w / h)
      gl.uniform1f(u.uBloomAmt, live ? 0.1 : 0.085) // the up chain sums ~4.6x the bright pass
      gl.uniform1f(u.uScale, scale)
      gl.uniform1f(u.uFringe, live ? 0.0035 : 0.002)
    })
  }

  /** Copy the last frame (w x h) into a 2D canvas context, scaled to fill it. */
  blit(ctx: CanvasRenderingContext2D, w: number, h: number) {
    ctx.drawImage(this.canvas, 0, this.canvas.height - h, w, h, 0, 0, ctx.canvas.width, ctx.canvas.height)
  }
}

let shared: Renderer | null | undefined

/** The shared renderer, or null where WebGL2 is not available (the CPU raster is used then). */
export function renderer(): Renderer | null {
  if (shared === undefined) {
    if (typeof document === 'undefined') return null
    try {
      shared = new Renderer()
    } catch (err) {
      console.warn('Solaris: WebGL2 unavailable, using still images.', err)
      shared = null
    }
  }
  if (shared && shared.lost) shared = null
  return shared
}

export const glOK = () => renderer() !== null

/** A still frame (the poster) of a field as a JPEG data URL, or '' without WebGL. */
export function renderStill(spec: FieldSpec, box: Box, pw: number, ph: number): string {
  const r = renderer()
  if (!r) return ''
  r.draw(spec, box, pw, ph, 0, false, 0)
  const out = document.createElement('canvas')
  out.width = pw
  out.height = ph
  r.blit(out.getContext('2d')!, pw, ph)
  return out.toDataURL('image/jpeg', 0.92)
}
