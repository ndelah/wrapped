import { renderToStaticMarkup } from 'react-dom/server'
import { api, type Card, type Mode } from '../api'
import { getDesign } from '../design'
import { CardBack, CardFront } from './Card'
import { solarisRamp } from '../art/solaris'

function storyColors(card: Card) {
  if (getDesign() === 'solaris') return { bg: solarisRamp(card).stops[0], ink: '#fff6ea' }
  return card.art.palette
}

export function svgMarkup(card: Card, face: 'front' | 'back', bleed = false): string {
  const el = face === 'front' ? <CardFront card={card} bleed={bleed} hires /> : <CardBack card={card} bleed={bleed} />
  return renderToStaticMarkup(el)
}

function loadImage(svg: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('Could not render the card image.'))
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
  })
}

/** A 9:16 story image (1080 x 1920) with the card centred on its palette. */
export async function storyPng(card: Card, face: 'front' | 'back' = 'front'): Promise<Blob> {
  const W = 1080
  const H = 1920
  const canvas = document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')!
  const p = storyColors(card)
  ctx.fillStyle = p.bg
  ctx.fillRect(0, 0, W, H)
  const cardW = 900
  const cardH = (cardW * 880) / 630
  const x = (W - cardW) / 2
  const y = (H - cardH) / 2 - 40
  const img = await loadImage(svgMarkup(card, face).replace('<svg ', `<svg width="${cardW}" height="${cardH}" `))
  ctx.save()
  ctx.shadowColor = 'rgba(0,0,0,0.35)'
  ctx.shadowBlur = 60
  ctx.shadowOffsetY = 20
  ctx.beginPath()
  ctx.roundRect(x, y, cardW, cardH, 36)
  ctx.fillStyle = p.bg
  ctx.fill()
  ctx.restore()
  ctx.save()
  ctx.beginPath()
  ctx.roundRect(x, y, cardW, cardH, 36)
  ctx.clip()
  ctx.drawImage(img, x, y, cardW, cardH)
  ctx.restore()
  ctx.fillStyle = p.ink
  ctx.globalAlpha = 0.6
  ctx.font = "600 30px Inter, 'Helvetica Neue', Arial, sans-serif"
  ctx.textAlign = 'center'
  ctx.fillText(`WRAPPED ${card.year}`, W / 2, H - 110)
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('PNG export failed.'))), 'image/png'),
  )
}

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

export function fileName(card: Card, ext: string) {
  const n = card.number ? String(card.number).padStart(2, '0') : 'cover'
  const set = `${card.mode && card.mode !== 'goals' ? `-${card.mode}` : ''}${card.version ? `-v${card.version}` : ''}`
  return `wrapped-${card.year}${set}-${n}-${card.type}.${ext}`
}

export async function exportPdf(year: number, cards: Card[], mode: Mode = 'goals') {
  const version = cards[0]?.version
  const visible = cards.filter((c) => !c.hidden)
  const payload = visible.map((c) => ({
    number: c.number,
    front: svgMarkup(c, 'front', true),
    back: svgMarkup(c, 'back', true),
    large: c.type === 'cover',
  }))
  download(await api.pdf(year, mode, version, payload), `wrapped-${year}${mode === 'goals' ? '' : `-${mode}`}${version ? `-v${version}` : ''}-print.pdf`)
}
