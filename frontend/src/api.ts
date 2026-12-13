export type Health = { status: string; version: string; conversations: number }
export type Providers = Record<string, { configured: boolean; base?: string | null }>
export type Settings = {
  model_tag: string
  model_year: string
  model_story: string
  year_window: 'calendar' | 'last_12_months'
  year: number | null
  timezone: string | null
  sensitivity: Record<string, boolean>
  mode: Mode
  fun_tone?: FunTone | null
}

export type FunTone = { spicy?: boolean; absurd?: boolean; swearing?: boolean }

/** Which set a run writes: the goals recap, or the fun year-in-conversations set. */
export type Mode = 'goals' | 'fun'
export const MODES: { id: Mode; name: string; blurb: string }[] = [
  { id: 'goals', name: 'Goals', blurb: 'Where you were vs. where you wanted to go: goals, progress, breakthroughs.' },
  { id: 'fun', name: 'Fun', blurb: 'Your year in conversations: top topics, AI clock, obsessions, superlatives.' },
]
export type Ping = { ok: boolean; model: string; reply?: string; error?: string }

export type Stats = {
  window: { start: string; end: string; label: number; kind: string; timezone: string }
  conversations: number
  user_messages: number
  active_days: number
  hours: number[]
  months: number[]
  peak_hour: number | null
  chronotype: string | null
  longest_streak: { days: number; start: string; end: string } | null
  first_question: { text: string; date: string } | null
  sources: Record<string, number>
  context?: Record<string, number>
}

export type ImportBatch = {
  id: number
  source: string
  file_name: string
  imported_at: string
  conversations: number
  new_conversations: number
  projects?: number
  memories?: number
  held?: { conversations: number; notes: number }
  duplicate?: boolean
}

export type RemoveResult = {
  kept: number
  deleted_conversations: number
  deleted_notes: number
  stats: Stats
}

export type UploadResult = {
  imports: ImportBatch[]
  skipped: { file: string; reason: string }[]
  errors: { file: string; error: string }[]
  stats: Stats
}

export type Estimate = {
  window: Stats['window']
  conversations: number
  chunks: number
  cached_chunks: number
  tokens: number
  stages: { stage: string; model: string; tokens_in: number; tokens_out: number; cost: number | null }[]
  total_cost: number | null
}

export type Run = {
  id: number
  stage: string
  model: string | null
  mode?: Mode | null
  started: string
  finished: string | null
  status: 'running' | 'done' | 'failed' | 'cancelled'
  done: number
  total: number
  tokens_in: number
  tokens_out: number
  cost: number | null
  message: string | null
  details: RunDetails | null
}

export type Attempt = {
  attempt: number
  error: string
  finish_reason?: string | null
  max_tokens?: number
  tokens_out?: number | null
  reply_chars?: number
}

/** What went wrong in a stage: one model call's attempts, or a list of failed excerpts. */
export type RunDetails = {
  error_type?: string
  error?: string
  warning?: string
  task?: string
  model?: string
  attempts?: Attempt[]
  last_reply?: string
  failed_chunks?: number
  total_chunks?: number
  failures?: (RunDetails & { conversation?: string; date?: string | null; messages?: string })[]
}

export type Palette = { name: string; tone: string; bg: string; ink: string; accents: string[] }
export type Art = {
  style: 'rings' | 'flow' | 'holo'
  seed: number
  palette: Palette
  accent: number
  rings: number[]
  months: number[]
  forms: { weight: number; accent: number; name: string | null }[]
  bursts: { month: number; accent: number }[]
  hours?: number[]
  layout?: 'rows' | 'river'
  streams?: { name: string; months: number[] }[]
}
export type CardBack = {
  title: string
  line: string
  body: string
  label: string
  facts: Record<string, unknown>
  items: Record<string, unknown>[]
  checked?: string[]
}
export type Card = {
  id: number
  year: number
  mode: Mode
  version: number
  number: number
  position: number
  type: string
  art: Art
  back: CardBack
  hidden: boolean
  edited: boolean
  sources: number[]
}
export type ShelfEntry = { year: number; mode: Mode; version: number; latest: boolean; model: string | null; cards: number; created: string; cover: Card | null }
export type Sources = {
  card: number
  threads: {
    thread: {
      id: number
      name: string
      status_guess: string
      confidence: number
      summary: string
      before: string
      after: string
      active_days: number
      sensitivity: string
    }
    conversations: { id: number; source: string; title: string; date: string; quotes: string[] }[]
    conversation_count: number
  }[]
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = await res.text()
    try {
      detail = JSON.parse(detail).detail ?? detail
    } catch {
      /* keep text */
    }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return res.json() as Promise<T>
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
})

export const api = {
  health: () => call<Health>('/health'),
  providers: () => call<Providers>('/providers'),
  settings: () => call<Settings>('/settings'),
  updateSettings: (patch: Partial<Settings>) => call<Settings>('/settings', json('PATCH', patch)),
  testModel: (model: string) => call<Ping>('/providers/test', json('POST', { model })),
  imports: () => call<{ imports: ImportBatch[]; years: number[] }>('/imports'),
  upload: (files: File[]) => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    return call<UploadResult>('/imports', { method: 'POST', body: fd })
  },
  removeImport: (id: number) => call<RemoveResult>(`/imports/${id}`, json('DELETE')),
  demo: () => call<{ stats: Stats }>('/demo', json('POST')),
  wipe: () => call<{ ok: boolean }>('/data', json('DELETE')),
  stats: () => call<Stats>('/stats'),
  estimate: () => call<Estimate>('/pipeline/estimate', json('POST')),
  run: (from_stage = 'tag') => call<{ started: boolean }>('/pipeline/run', json('POST', { from_stage })),
  cancel: () => call<{ cancelled: boolean }>('/pipeline/cancel', json('POST')),
  status: () => call<{ running: boolean; runs: Run[] }>('/pipeline/status'),
  shelf: () => call<ShelfEntry[]>('/sets'),
  set: (year: number, mode: Mode = 'goals', version?: number) => call<Card[]>(`/sets/${year}?mode=${mode}${version ? `&version=${version}` : ''}`),
  deleteSet: (year: number, mode: Mode, version: number) => call<{ deleted: number }>(`/sets/${year}?mode=${mode}&version=${version}`, { method: 'DELETE' }),
  updateCard: (id: number, patch: Partial<Pick<Card, 'hidden'>> & Partial<CardBack>) =>
    call<Card>(`/cards/${id}`, json('PATCH', patch)),
  resetCard: (id: number) => call<Card>(`/cards/${id}/reset`, json('POST')),
  sources: (id: number) => call<Sources>(`/cards/${id}/sources`),
  pdf: async (year: number, mode: Mode, version: number | undefined, cards: { number: number; front: string; back: string; large: boolean }[]) => {
    const res = await fetch('/api/export/pdf', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ year, mode, version, cards }),
    })
    if (!res.ok) throw new Error(await res.text())
    return res.blob()
  },
}
