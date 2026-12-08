import { useEffect, useState } from 'react'
import { api, type Health, type Ping, type Providers, type Settings } from './api'
import { Rings } from './art/Rings'

const CURRENT_YEAR = new Date().getFullYear()

const STAGES = [
  ['model_tag', 'Chunk and tag (small)'],
  ['model_year', 'Year model (mid)'],
  ['model_story', 'Story (strong)'],
] as const

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [providers, setProviders] = useState<Providers | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [pings, setPings] = useState<Record<string, Ping | 'pending'>>({})
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([api.health(), api.providers(), api.settings()])
      .then(([h, p, s]) => {
        setHealth(h)
        setProviders(p)
        setSettings(s)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const save = async (patch: Partial<Settings>) => {
    try {
      setSettings(await api.updateSettings(patch))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const test = async (model: string) => {
    setPings((p) => ({ ...p, [model]: 'pending' }))
    const result = await api
      .testModel(model)
      .catch((e: Error): Ping => ({ ok: false, model, error: e.message }))
    setPings((p) => ({ ...p, [model]: result }))
  }

  const year = settings?.year ?? CURRENT_YEAR

  return (
    <main>
      <header>
        <p className="eyebrow">Wrapped · v{health?.version ?? '…'}</p>
        <h1>{year}</h1>
        <p className="lede">
          Your year of AI conversations, as a card set. Phase 1: the skeleton is up.
        </p>
      </header>

      <section className="hero">
        <Rings seed={`wrapped-${year}`} />
      </section>

      {error && <p className="error">{error}</p>}

      <section className="panel">
        <h2>Status</h2>
        <dl>
          <dt>API</dt>
          <dd>{health ? health.status : '…'}</dd>
          <dt>Conversations imported</dt>
          <dd>{health?.conversations ?? '…'}</dd>
          {providers &&
            Object.entries(providers).map(([name, p]) => (
              <div key={name} className="row">
                <dt>{name}</dt>
                <dd className={p.configured ? 'ok' : 'muted'}>
                  {p.configured ? 'key found' : 'not configured'}
                </dd>
              </div>
            ))}
        </dl>
      </section>

      {settings && (
        <section className="panel">
          <h2>Settings</h2>
          <label>
            Year window
            <select
              value={settings.year_window}
              onChange={(e) => save({ year_window: e.target.value as Settings['year_window'] })}
            >
              <option value="calendar">Calendar year</option>
              <option value="last_12_months">Last 12 months</option>
            </select>
          </label>
          {STAGES.map(([key, label]) => {
            const model = settings[key]
            const ping = pings[model]
            return (
              <label key={key}>
                {label}
                <span className="inline">
                  <input
                    defaultValue={model}
                    onBlur={(e) => {
                      if (e.target.value !== model) save({ [key]: e.target.value })
                    }}
                  />
                  <button type="button" onClick={() => test(model)} disabled={ping === 'pending'}>
                    {ping === 'pending' ? 'Testing…' : 'Test'}
                  </button>
                </span>
                {ping && ping !== 'pending' && (
                  <small className={ping.ok ? 'ok' : 'error'}>
                    {ping.ok ? `Replied: ${ping.reply}` : ping.error}
                  </small>
                )}
              </label>
            )
          })}
          <p className="muted small">
            Model names are LiteLLM strings, such as anthropic/…, openai/… or ollama/…. API keys
            are read from environment variables only.
          </p>
        </section>
      )}
    </main>
  )
}
