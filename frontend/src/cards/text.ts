/** Greedy word wrap for SVG text; the last kept line gets an ellipsis if text is cut. */
export function wrap(text: string, maxChars: number, maxLines = 99): string[] {
  const words = (text || '').split(/\s+/).filter(Boolean)
  const lines: string[] = []
  let cur = ''
  for (const w of words) {
    if ((cur + ' ' + w).trim().length > maxChars && cur) {
      lines.push(cur)
      cur = w
    } else cur = (cur + ' ' + w).trim()
  }
  if (cur) lines.push(cur)
  if (lines.length > maxLines) {
    const kept = lines.slice(0, maxLines)
    const last = kept[maxLines - 1]
    kept[maxLines - 1] =
      last.length + 1 <= maxChars ? last.replace(/[,.;:]$/, '') + '…' : last.replace(/\s*\S*$/, '') + '…'
    return kept
  }
  return lines
}
