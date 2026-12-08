export type Health = { status: string; version: string; conversations: number }
export type Providers = Record<string, { configured: boolean; base?: string | null }>
export type Settings = {
  model_tag: string
  model_year: string
  model_story: string
  year_window: 'calendar' | 'last_12_months'
  year: number | null
  sensitivity: Record<string, boolean>
}
export type Ping = { ok: boolean; model: string; reply?: string; error?: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`)
  return res.json() as Promise<T>
}

export const api = {
  health: () => call<Health>('/health'),
  providers: () => call<Providers>('/providers'),
  settings: () => call<Settings>('/settings'),
  updateSettings: (patch: Partial<Settings>) =>
    call<Settings>('/settings', { method: 'PATCH', body: JSON.stringify(patch) }),
  testModel: (model: string) =>
    call<Ping>('/providers/test', { method: 'POST', body: JSON.stringify({ model }) }),
}
