// GLSL for the Solaris light renderer (WebGL2).
//
// The scene pass draws a card's field as light in linear HDR: the same grainy ramp field as
// the still posters, plus emission (sun cores, eclipse rims, band tops, liquid specular, orbs)
// that can run brighter than white. Post passes then do what a camera does with that light:
// a wide multi-scale bloom, a touch of lens chromatic aberration, and a filmic shoulder that
// burns hot cores toward white instead of clipping. Every motion is a whole-number harmonic of
// one loop phase, so the animation loops with no seam.

export const VERT = `#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`

export const SCENE = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 outColor;

uniform vec2 uRes;        // output pixels
uniform vec3 uBox;        // field w, h, bleed (card units)
uniform int uMotif;       // 0 sun 1 eclipse 2 bands 3 liquid 4 rays 5 arcs 6 void
uniform vec4 uP;          // motif parameters
uniform float uVals[12];  // bands
uniform int uNV;
uniform vec4 uOrbs[12];   // x, y, r (field units), phase
uniform int uNO;
uniform float uSeed;
uniform float uPhase;     // 0..1 around the loop
uniform float uFrame;     // film grain frame
uniform float uLive;      // 0 for stills (exports), 1 when looping
uniform float uGrain;
uniform vec3 uShade;      // from, to, amount
uniform float uScale;     // HDR store scale (1 with float targets, 0.25 with 8-bit)
uniform sampler2D uRamp;  // dark to light, sRGB

#define TAU 6.28318530718
float th;

float hash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
float vnoise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + 1.0), u.x), u.y);
}
float fbm(vec2 p, float s) {
  p += vec2(fract(s * 0.6180339) * 97.0, fract(s * 0.4142135) * 89.0);
  float v = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++) {
    v += a * vnoise(p);
    p = p * 2.02 + vec2(1.7, 9.2);
    a *= 0.5;
  }
  return v / 0.9375;
}
// A point travelling a circle k times per loop: seamless drift for any noise lookup.
vec2 orbit(float k, float r, float ph) { return r * vec2(cos(k * th + ph), sin(k * th + ph)); }
float sm(float a, float b, float v) { return smoothstep(a, b, v); }
float gauss(float x, float w) { return exp(-(x * x) / (w * w)); }
vec3 ramp(float t) { return pow(texture(uRamp, vec2(clamp(t, 0.0, 1.0), 0.5)).rgb, vec3(2.2)); }

void main() {
  th = uPhase * TAU;
  float L = uLive;
  vec2 px = vec2(vUv.x, 1.0 - vUv.y);
  vec2 card = px * (uBox.xy + 2.0 * uBox.z) - uBox.z;   // card units, y down
  float X = card.x / uBox.x;
  float Y = card.y / uBox.x;
  float A = uBox.y / uBox.x;
  vec2 P = vec2(X, Y);
  float seed = uSeed;
  float warp = (fbm(P * 2.5 + orbit(1.0, 0.22 * L, 0.0), seed + 7.0) - 0.5) * 0.08;

  float t = 0.0;      // position on the ramp, as in the still posters
  float e = 0.0;      // extra light, in multiples of the ramp's brightest colour
  vec3 tint = vec3(0); // extra light with its own colour

  if (uMotif == 0) {
    // Sun: a breathing disc, a heat-hazed corona with slow streamers, rings of light.
    float r = uP.z * (1.0 + 0.035 * L * sin(th));
    vec2 c = vec2(uP.x, uP.y * A) + 0.004 * L * orbit(2.0, 1.0, 0.5);
    vec2 dv = P - c;
    float haze = (fbm(P * 3.0 + orbit(1.0, 0.5, 0.0), seed + 3.0) - 0.5) * 0.012 * L;
    float d = length(dv) + warp + haze;
    float glow = exp(-pow(d / r, 2.0));
    float halo = exp(-pow(d / (r * 2.6), 2.0));
    float core = exp(-pow(d / (r * 0.32), 2.0));
    float base = uP.w * clamp(1.0 - abs(Y - c.y) / (A * 0.9), 0.0, 1.0);
    t = clamp(base * 0.55 + halo * 0.3 + glow * 0.55 + core * 0.35, 0.0, 1.0);
    vec2 dir = dv / max(length(dv), 1e-4);
    float streak = fbm(dir * 3.2 + orbit(1.0, 0.35, 1.0) + vec2(0.0, d * 1.4), seed + 11.0);
    streak = pow(sm(0.45, 0.95, streak), 2.0) * exp(-max(d - r * 0.4, 0.0) / (r * 1.3)) * sm(r * 0.35, r * 1.0, d);
    e += core * core * 2.2 + pow(glow, 3.0) * 0.3 + streak * (0.2 + 0.45 * L);
    for (int k = 0; k < 3; k++) {
      float f = fract(uPhase * 2.0 + float(k) / 3.0 + fract(seed * 0.37));
      float rr = r * (0.55 + 2.4 * f);
      float wob = (fbm(dir * 2.0 + float(k), seed + 19.0) - 0.5) * 0.02;
      e += L * gauss(d - rr + wob, 0.006 + 0.02 * f) * pow(1.0 - f, 2.0) * 0.9;
    }
  } else if (uMotif == 1) {
    // Eclipse: two dark discs whose rims carry a travelling diamond-ring flare, with corona.
    float R = uP.x * (1.0 + 0.012 * L * sin(th));
    vec2 c1 = vec2(0.5, -0.14), c2 = vec2(0.5, A + 0.14);
    float d1 = length(P - c1), d2 = length(P - c2);
    bool first = d1 < d2;
    float d = min(d1, d2);
    vec2 c = first ? c1 : c2;
    float ang = atan(P.y - c.y, P.x - c.x);
    float rim = gauss(d - R, 0.014);
    float soft = gauss(d - R, 0.06);
    if (d < R) {
      float k = d / R;
      t = clamp(0.04 + 0.62 * pow(k, 4.0) + 0.22 * soft + 0.3 * rim, 0.0, 1.0);
    } else {
      float o = d - R;
      t = clamp(0.62 + 0.3 * sm(0.0, 0.3, o) + 0.25 * soft + 0.3 * rim + warp, 0.0, 1.0);
    }
    float dirn = first ? 1.0 : -1.0;
    float bead = pow(0.5 + 0.5 * cos(ang - dirn * th - (first ? 0.0 : 2.1)), 28.0);
    float bead2 = pow(0.5 + 0.5 * cos(2.0 * ang + dirn * th + 1.3), 10.0);
    vec2 dir = (P - c) / max(d, 1e-4);
    float corona = fbm(dir * 4.0 + orbit(1.0, 0.4, first ? 0.0 : 3.0) + vec2(d * 2.0), seed + 5.0);
    corona = pow(sm(0.4, 1.0, corona), 2.0) * exp(-max(d - R, 0.0) / 0.09) * step(R, d);
    e += rim * (0.7 + L * (3.2 * bead + 0.8 * bead2)) + soft * 0.25 + corona * 0.9;
    e += L * bead * gauss(d - R, 0.09) * 1.4; // the flare's own bloom seed
  } else if (uMotif == 2) {
    // Light bands: an equaliser of glowing columns with a slow shaft of light passing over.
    int n = max(uNV, 1);
    float pos = clamp(X, 0.0, 0.9999) * float(n);
    int i = int(floor(pos));
    float fx = pos - float(i);
    float ny = Y / A;
    float v = uVals[i];
    float fi = float(i);
    v *= 1.0 + L * (0.16 * sin(th * (1.0 + mod(fi, 3.0)) + fi * 1.7) + 0.06 * sin(th * 4.0 + fi));
    float lift = 0.42 * v;
    float g = ny - lift + 0.22 * (1.0 - fx) + 0.08;
    t = clamp(1.0 - sm(-0.05, 0.95, g) + warp * 0.6, 0.0, 1.0);
    float top = gauss(g + 0.05, 0.05) * (0.4 + 0.6 * v);
    float seam = gauss(fx - 0.02, 0.03) * 0.25;
    float sx = mix(-0.3, 1.3, fract(uPhase + fract(seed * 0.21)));
    float shaft = L * gauss(X - sx, 0.07) * (0.35 + 0.65 * (1.0 - ny));
    e += pow(t, 6.0) * 0.4 + top * (0.35 + 0.5 * L) + seam * t + shaft * 0.6;
  } else if (uMotif == 3) {
    // Liquid: a slowly morphing domain-warped field, lit like poured enamel.
    float z = uP.x;
    vec2 p = P * z;
    vec2 q = vec2(fbm(p + orbit(1.0, 0.25 * L, 0.0), seed), fbm(p + vec2(5.2, 1.3) + orbit(1.0, 0.25 * L, 2.0), seed));
    vec2 r = vec2(fbm(p + 3.2 * q + vec2(1.7, 9.2) + orbit(2.0, 0.15 * L, 1.0), seed + 3.0),
                  fbm(p + 3.2 * q + vec2(8.3, 2.8) + orbit(1.0, 0.2 * L, 4.0), seed + 3.0));
    vec2 pw = p + 2.6 * r;
    float v = fbm(pw, seed + 5.0);
    t = sm(0.28, 0.78, v);
    // Surface normal from the outer layer's slope (smooth, unlike screen-space derivatives).
    float eps = 0.02;
    vec2 grad = vec2(fbm(pw + vec2(eps, 0.0), seed + 5.0) - v, fbm(pw + vec2(0.0, eps), seed + 5.0) - v) / eps;
    vec3 n = normalize(vec3(-grad * 0.22, 1.0));
    vec3 l = normalize(vec3(orbit(1.0, 0.7, 0.6) + vec2(0.0, -0.4), 0.9));
    float spec = pow(max(dot(reflect(-l, n), vec3(0, 0, 1)), 0.0), 36.0);
    float sheen = pow(max(dot(n, l), 0.0), 3.0);
    e += spec * (0.4 + 1.2 * t) + pow(t, 6.0) * 0.35;
    t = clamp(t + (sheen - 0.5) * 0.06, 0.0, 1.0);
  } else if (uMotif == 4) {
    // Rays: a rising dome throwing slowly turning, shimmering rays.
    float k = max(5.0, uP.x);
    float Rd = uP.y * (1.0 + 0.02 * L * sin(th));
    vec2 c = vec2(0.5, A * 0.86);
    vec2 dv = P - c;
    float d = length(dv);
    if (d < Rd) {
      t = clamp(0.02 + 0.3 * exp((d - Rd) / 0.03) + 0.04 * (1.0 - d / Rd), 0.0, 1.0);
      e += exp((d - Rd) / 0.012) * (1.2 + 0.4 * L * sin(th * 2.0));
    } else {
      float a = atan(dv.y, dv.x) + 0.035 * L * sin(th);
      float ray = pow(abs(cos(a * k / 2.0)), 70.0);
      float near = exp(-(d - Rd) / 0.22);
      float shimmer = mix(1.0, 0.55 + 0.9 * fbm(vec2(a * 6.0, d * 3.0) + orbit(1.0, 0.8, 0.0), seed + 9.0), L);
      t = clamp(0.42 + 0.22 * (1.0 - Y / A) + 0.4 * near + 0.38 * ray * (0.4 + 0.6 * near) * shimmer + warp, 0.0, 1.0);
      e += ray * near * shimmer * 1.1 + exp(-(d - Rd) / 0.02) * 1.6;
      for (int j = 0; j < 2; j++) {
        float f = fract(uPhase * 2.0 + float(j) * 0.5);
        e += L * gauss(d - Rd * (1.02 + 1.3 * f), 0.008 + 0.02 * f) * pow(1.0 - f, 2.0) * 0.8;
      }
    }
  } else if (uMotif == 5) {
    // Arcs: two great arcs of light, with highlights running along them.
    float w = uP.x * (1.0 + 0.1 * L * sin(th));
    float off = warp * 1.5;
    vec2 c1 = vec2(1.55, 0.3), c2 = vec2(-0.55, A - 0.3);
    float d1 = length(P - c1) - 0.95 + off;
    float d2 = length(P - c2) - 0.95 + off;
    float e1 = gauss(d1, w), e2 = gauss(d2, w);
    float k1 = gauss(d1, w * 0.3), k2 = gauss(d2, w * 0.3);
    float inside = (d1 < 0.0 || d2 < 0.0) ? 0.12 : 0.3;
    t = clamp(inside + 0.62 * max(e1, e2) + 0.25 * max(k1, k2), 0.0, 1.0);
    float a1 = atan(P.y - c1.y, P.x - c1.x), a2 = atan(P.y - c2.y, P.x - c2.x);
    float b1 = pow(0.5 + 0.5 * cos(a1 * 5.0 - th), 14.0);
    float b2 = pow(0.5 + 0.5 * cos(a2 * 5.0 + th + 1.0), 14.0);
    e += k1 * (0.9 + L * 3.0 * b1) + k2 * (0.9 + L * 3.0 * b2) + max(e1, e2) * 0.3;
  } else {
    // Void: a dark, faintly moving nebula, for cards that carry orbs.
    float n = fbm(P * 1.6 + orbit(1.0, 0.18 * L, 0.0), seed + 13.0);
    t = 0.02 + 0.09 * sm(0.35, 0.9, n);
  }

  // Darken toward the bottom for text, exactly like the stills.
  float sh = 1.0 - uShade.z * sm(uShade.x, uShade.y, Y / A);
  t *= sh;
  e *= sh;

  // Orbs (list cards): glowing spheres with a moving plasma skin and a hot core.
  vec3 col;
  float orbA = 0.0, orbT = 0.0, orbE = 0.0;
  for (int i = 0; i < 12; i++) {
    if (i >= uNO) break;
    vec4 ob = uOrbs[i];
    float ph = ob.w * TAU;
    float r = ob.z * (1.0 + 0.06 * L * sin(th * 2.0 + ph));
    vec2 c = ob.xy + vec2(0.0, 0.1 * r);
    vec2 lp = (P - c) / r;
    float d = length(lp);
    if (d > 2.4) continue;
    float skin = fbm(lp * 2.2 + orbit(1.0, 0.5 * L, ph), seed + float(i) * 7.0) - 0.5;
    float dd = clamp(d + skin * 0.12 * (1.0 - d), 0.0, 2.0);
    float tt = 1.0 - 0.85 * pow(min(dd, 1.0), 1.3);
    float a = 1.0 - sm(0.8, 1.02, dd) + 0.15 * sm(1.02, 0.8, dd);
    a = clamp(a, 0.0, 1.0);
    if (a > orbA) { orbA = a; orbT = tt; }
    orbE += gauss(dd, 0.28) * 1.3 + gauss(dd - 0.97, 0.05) * 0.35 * (0.6 + 0.4 * sin(atan(lp.y, lp.x) * 2.0 - th + ph));
  }
  t = mix(t, orbT, orbA);
  e += orbE;


  // Film grain on the ramp position (the riso texture), re-rolled 24 times a second.
  vec2 gp = floor(card * 1.25) + vec2(uFrame * 37.0, uFrame * 91.0);
  t += (hash(gp) + hash(gp + 0.5) - 1.0) * uGrain;
  col = ramp(t);
  vec3 hot = ramp(0.97);
  col += hot * e * 0.55;

  // A foil shine sweeping across the card once per loop, faintly iridescent.
  if (L > 0.0) {
    float s = X * 0.95 + Y * 0.31;
    float sc = mix(-0.6, 2.2, fract(uPhase + fract(seed * 0.13)));
    float band = gauss(s - sc, 0.07) + 0.35 * gauss(s - sc + 0.12, 0.025);
    vec3 iris = 0.5 + 0.5 * cos(TAU * (s * 2.0 + Y * 0.7 + vec3(0.0, 0.33, 0.67)));
    tint += band * (vec3(0.16) + 0.12 * iris) * L;
  }
  col += tint;
  float lum = (hash(gp + 3.1) - 0.5) * (14.0 / 255.0);
  col = max(col + lum * 0.25, 0.0);
  outColor = vec4(col * uScale, 1.0);
}`

// Bloom: a bright-pass, then a dual-filter blur chain (down, then up adding each level).
export const PREFILTER = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform float uScale;
void main() {
  vec3 c = vec3(0);
  c += texture(uTex, vUv + uTexel * vec2(-1, -1)).rgb;
  c += texture(uTex, vUv + uTexel * vec2(1, -1)).rgb;
  c += texture(uTex, vUv + uTexel * vec2(-1, 1)).rgb;
  c += texture(uTex, vUv + uTexel * vec2(1, 1)).rgb;
  c = c * 0.25 / uScale;
  float m = max(c.r, max(c.g, c.b));
  float knee = 0.4, thr = 0.95;
  float soft = clamp(m - thr + knee, 0.0, 2.0 * knee);
  soft = soft * soft / (4.0 * knee + 1e-4);
  float w = max(soft, m - thr) / max(m, 1e-4);
  o = vec4(c * w * uScale, 1.0);
}`

export const DOWN = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uTex;
uniform vec2 uTexel;
void main() {
  vec3 c = texture(uTex, vUv).rgb * 4.0;
  c += texture(uTex, vUv - uTexel).rgb;
  c += texture(uTex, vUv + uTexel).rgb;
  c += texture(uTex, vUv + vec2(uTexel.x, -uTexel.y)).rgb;
  c += texture(uTex, vUv - vec2(uTexel.x, -uTexel.y)).rgb;
  o = vec4(c / 8.0, 1.0);
}`

export const UP = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uTex;
uniform vec2 uTexel;
uniform float uWeight;
void main() {
  vec2 h = uTexel * 0.5;
  vec3 c = texture(uTex, vUv + vec2(-h.x * 2.0, 0)).rgb;
  c += texture(uTex, vUv + vec2(-h.x, h.y)).rgb * 2.0;
  c += texture(uTex, vUv + vec2(0, h.y * 2.0)).rgb;
  c += texture(uTex, vUv + vec2(h.x, h.y)).rgb * 2.0;
  c += texture(uTex, vUv + vec2(h.x * 2.0, 0)).rgb;
  c += texture(uTex, vUv + vec2(h.x, -h.y)).rgb * 2.0;
  c += texture(uTex, vUv + vec2(0, -h.y * 2.0)).rgb;
  c += texture(uTex, vUv + vec2(-h.x, -h.y)).rgb * 2.0;
  o = vec4(c / 12.0 * uWeight, 1.0);
}`

// Composite: scene + bloom, lens fringe, then a filmic shoulder that leaves the ramp's colours
// untouched below it and burns very hot light toward white, like overexposed film.
export const COMPOSITE = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 o;
uniform sampler2D uScene;
uniform sampler2D uBloom;
uniform sampler2D uBloomSrc;
uniform float uBloomAmt;
uniform float uScale;
uniform float uFringe;
uniform vec2 uLight;     // light source for volumetric rays (uv), if any
uniform float uRays;     // their strength (0 = none)
uniform float uAspect;
vec3 shoulder(vec3 c) {
  float m = max(c.r, max(c.g, c.b));
  float k = 0.78;
  if (m > k) {
    float f = k + (1.0 - k) * (1.0 - exp(-(m - k) / (1.0 - k)));
    c *= f / m;
    c = mix(c, vec3(f), smoothstep(1.0, 3.5, m) * 0.65);
  }
  return c;
}
void main() {
  vec2 d = (vUv - 0.5) * uFringe;
  vec3 s;
  s.r = texture(uScene, vUv + d).r;
  s.g = texture(uScene, vUv).g;
  s.b = texture(uScene, vUv - d).b;
  vec3 b = texture(uBloom, vUv).rgb;
  vec3 c = (s + b * uBloomAmt) / uScale;
  // Volumetric light: march from the pixel toward the light through the bright pass, so hot
  // light leaks along rays past whatever sits in front of it (crepuscular rays).
  if (uRays > 0.0) {
    vec2 step = (uLight - vUv) / 40.0;
    vec2 uv = vUv;
    float decay = 1.0;
    vec3 acc = vec3(0);
    for (int i = 0; i < 40; i++) {
      uv += step;
      acc += texture(uBloomSrc, uv).rgb * decay;
      decay *= 0.955;
    }
    float fall = 1.0 / (1.0 + 2.5 * length((vUv - uLight) * vec2(uAspect, 1.0)));
    c += acc / 40.0 * uRays * fall / uScale;
  }
  c = shoulder(c);
  c = pow(max(c, 0.0), vec3(1.0 / 2.2));
  o = vec4(c, 1.0);
}`
