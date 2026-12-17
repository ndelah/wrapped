import { useCallback, useEffect, useRef, useState } from 'react'
import { api, MODES, type FunTone, type Mode, type Estimate, type ImportBatch, type UploadResult, type Ping, type Providers, type Run, type Settings, type Stats } from '../api'
import { RunDetailsPanel } from './RunDetails'

const STAGES = [
  ['model_tag', 'Chunk and tag', 'Small and cheap, good at JSON. Runs once per chunk.'],
  ['model_year', 'Year model', 'Mid-size. Merges themes and judges each storyline.'],
  ['model_story', 'Story', 'Your strongest model. Writes about fifteen cards.'],
] as const

const PRESETS: Record<string, Pick<Settings, 'model_tag' | 'model_year' | 'model_story'>> = {
  Anthropic: {
    model_tag: 'anthropic/claude-haiku-5-5',
    model_year: 'anthropic/claude-sonnet-5-5',
    model_story: 'anthropic/claude-opus-5-5',
  },
  OpenAI: { model_tag: 'openai/gpt-5-mini', model_year: 'openai/gpt-5', model_story: 'openai/gpt-5' },
  Ollama: { model_tag: 'ollama/qwen2.5:14b', model_year: 'ollama/qwen2.5:32b', model_story: 'ollama/qwen2.5:32b' },
  'Demo (offline)': { model_tag: 'demo/offline', model_year: 'demo/offline', model_story: 'demo/offline' },
}

const CATEGORIES: [string, string, string][] = [
  ['mental_health', 'Mental health', 'anxiety, therapy, burnout'],
  ['physical_health', 'Physical health', 'illness, injuries, medication'],
  ['relationships_and_sex', 'Relationships and sex', 'partner, dating, breakups'],
  ['family_conflict', 'Family conflict', 'arguments, estrangement, caregiving'],
  ['grief_and_loss', 'Grief and loss', 'deaths, endings'],
  ['money_and_debt', 'Money and debt', 'debt, salary, financial stress'],
  ['legal_issues', 'Legal issues', 'disputes, contracts, immigration'],
  ['religion_and_politics', 'Religion and politics', 'faith, political views'],
  ['identity', 'Identity', 'sexuality, gender, ethnicity'],
  ['substance_use', 'Substance use', 'alcohol, drugs, quitting'],
  ['confidential_work', 'Confidential work', 'employer, colleagues, internal projects'],
]

const TONES: [keyof FunTone, string, string][] = [
  ['spicy', 'Spicy roast', 'sharper teasing about your habits'],
  ['absurd', 'Unhinged', 'surreal comparisons and chaotic energy'],
  ['swearing', 'Swearing allowed', 'adds a swearing meter card'],
]

const CURRENT_YEAR = new Date().getFullYear()

const STAGE_NAMES: Record<string, string> = { tag: 'Chunk and tag', year: 'Year model', story: 'Cards' }

const usd = (v: number | null | undefined) =>
  v === null || v === undefined ? 'unknown' : v < 0.01 ? (v === 0 ? '$0' : '< $0.01') : `$${v.toFixed(2)}`

function batchSummary(b: ImportBatch): string {
  const n = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`
  const parts: string[] = []
  if (b.conversations || (!b.projects && !b.memories)) parts.push(n(b.conversations, 'conversation', 'conversations'))
  if (b.projects) parts.push(n(b.projects, 'project', 'projects'))
  if (b.memories) parts.push(n(b.memories, 'memory', 'memories'))
  return parts.join(', ')
}

export function Setup({ onDone }: { onDone: (year: number, mode: Mode) => void }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [providers, setProviders] = useState<Providers | null>(null)
  const [imports, setImports] = useState<ImportBatch[]>([])
  const [years, setYears] = useState<number[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [estimate, setEstimate] = useState<Estimate | null>(null)
  const [runs, setRuns] = useState<Run[]>([])
  const [running, setRunning] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pings, setPings] = useState<Record<string, Ping | 'pending'>>({})
  const [drag, setDrag] = useState(false)
  const [notes, setNotes] = useState<Pick<UploadResult, 'skipped' | 'errors'> | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const wasRunning = useRef(false)

  const guard = useCallback(async <T,>(label: string, fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(label)
    setError(null)
    try {
      return await fn()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }, [])

  const refreshData = useCallback(async () => {
    const [imp, st] = await Promise.all([api.imports(), api.stats().catch(() => null)])
    setImports(imp.imports)
    setYears(imp.years)
    setStats(st)
  }, [])

  const pollStatus = useCallback(async () => {
    const s = await api.status()
    setRuns(s.runs)
    setRunning(s.running)
    return s
  }, [])

  useEffect(() => {
    ;(async () => {
      let s = await api.settings()
      if (!s.timezone) s = await api.updateSettings({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone })
      setSettings(s)
      setProviders(await api.providers())
      await refreshData()
      await pollStatus()
    })().catch((e: Error) => setError(e.message))
  }, [refreshData, pollStatus])

  useEffect(() => {
    if (!running) return
    wasRunning.current = true
    const t = setInterval(() => pollStatus().catch(() => {}), 1000)
    return () => clearInterval(t)
  }, [running, pollStatus])

  useEffect(() => {
    if (running || !wasRunning.current) return
    wasRunning.current = false
    const story = runs.find((r) => r.stage === 'story')
    if (story?.status === 'done' && stats) onDone(stats.window.label, story.mode ?? 'goals')
  }, [running, runs, stats, onDone])

  const save = async (patch: Partial<Settings>) => {
    const s = await guard('settings', () => api.updateSettings(patch))
    if (s) {
      setSettings(s)
      setEstimate(null)
      if ('year' in patch || 'year_window' in patch) setStats(await api.stats().catch(() => null))
    }
  }

  const upload = async (files: File[]) => {
    setNotes(null)
    const zips = files.filter((f) => f.name.toLowerCase().endsWith('.zip'))
    const notZip = files
      .filter((f) => !f.name.toLowerCase().endsWith('.zip'))
      .map((f) => ({ file: f.name, error: 'Not a zip file. Drop the zips exactly as Claude or ChatGPT sent them.' }))
    if (!zips.length) {
      setNotes({ skipped: [], errors: notZip })
      return
    }
    const r = await guard('upload', () => api.upload(zips))
    setNotes({ skipped: r?.skipped ?? [], errors: [...notZip, ...(r?.errors ?? [])] })
    if (r) {
      setStats(r.stats)
      setEstimate(null)
      await refreshData()
    }
  }

  const test = async (model: string) => {
    setPings((p) => ({ ...p, [model]: 'pending' }))
    const result = await api.testModel(model).catch((e: Error): Ping => ({ ok: false, model, error: e.message }))
    setPings((p) => ({ ...p, [model]: result }))
  }

  if (!settings) return <main className="page">{error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}</main>

  const latest: Record<string, Run | undefined> = {}
  for (const r of [...runs].reverse()) latest[r.stage] = r
  const currentYear = CURRENT_YEAR
  const yearOptions = Array.from(new Set([...years, currentYear, settings.year ?? currentYear])).sort((a, b) => b - a)

  return (
    <main className="page">
      <header className="pagehead">
        <p className="eyebrow">Set up</p>
        <h1>Make your {stats?.window.label ?? settings.year ?? currentYear} set</h1>
        <p className="lede">Drop in your exports, choose models, check the cost, and run. Everything stays on this machine except calls to the model provider you pick.</p>
      </header>

      {error && <p className="error banner">{error}</p>}

      <section className="panel">
        <h2>1 · Import</h2>
        <div
          className={`drop ${drag ? 'over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setDrag(true)
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDrag(false)
            upload(Array.from(e.dataTransfer.files))
          }}
          onClick={() => fileRef.current?.click()}
        >
          <strong>{busy === 'upload' ? 'Importing…' : 'Drop your Claude or ChatGPT export zips here'}</strong>
          <span className="muted small">or click to choose files. Re-importing a newer export updates what is already here.</span>
          <input ref={fileRef} type="file" accept=".zip" multiple hidden onChange={(e) => upload(Array.from(e.target.files ?? []))} />
        </div>
        {notes && (notes.errors.length > 0 || notes.skipped.length > 0) && (
          <ul className="upload-notes">
            {notes.errors.map((e) => (
              <li key={`e-${e.file}`} className="error">
                <b>{e.file}</b> was not imported. {e.error}
              </li>
            ))}
            {notes.skipped.map((s) => (
              <li key={`s-${s.file}`} className="muted small">
                <b>{s.file}</b> skipped. {s.reason}
              </li>
            ))}
          </ul>
        )}
        <p className="muted small">
          Claude: Settings, Privacy, Export data. It now sends several zips: drop every conversations-*.zip part,
          plus projects-*.zip and memories-*.zip so the year model knows your goals. You can select all of them at once;
          parts Wrapped does not use are skipped. Older single-zip Claude exports still work. ChatGPT: Settings, Data
          controls, Export.
        </p>
        <div className="row-actions">
          <button
            className="ghost"
            disabled={!!busy}
            onClick={async () => {
              const r = await guard('demo', () => api.demo())
              if (r) {
                setStats(r.stats)
                setSettings(await api.settings())
                await refreshData()
              }
            }}
          >
            {busy === 'demo' ? 'Loading…' : 'Try it with synthetic demo data'}
          </button>
          {imports.length > 0 && (
            <button
              className="ghost danger"
              disabled={!!busy || running}
              onClick={async () => {
                if (!window.confirm('Delete all imported conversations and card sets? Settings are kept.')) return
                await guard('wipe', () => api.wipe())
                setEstimate(null)
                await refreshData()
              }}
            >
              Delete all data
            </button>
          )}
        </div>
        {imports.length > 0 && (
          <table className="table">
            <tbody>
              {imports.map((b) => (
                <tr key={b.id}>
                  <td className="cap">{b.source}</td>
                  <td>
                    {b.file_name}
                    {b.duplicate && <span className="muted"> · imported more than once</span>}
                  </td>
                  <td className="num">{batchSummary(b)}</td>
                  <td className="num muted">{b.conversations > 0 ? `${b.new_conversations} new` : ''}</td>
                  <td className="num">
                    <button
                      className="ghost danger"
                      disabled={!!busy || running}
                      title="Remove this import"
                      onClick={async () => {
                        const held = b.held ? b.held.conversations + b.held.notes : 0
                        const msg = b.duplicate
                          ? `Remove this copy of ${b.file_name}? Your conversations stay, kept by the other copy.`
                          : `Remove ${b.file_name}? This deletes the ${held} conversations and notes it brought in. Card sets already made are kept.`
                        if (!window.confirm(msg)) return
                        const r = await guard(`remove-${b.id}`, () => api.removeImport(b.id))
                        if (r) {
                          setEstimate(null)
                          await refreshData()
                        }
                      }}
                    >
                      {busy === `remove-${b.id}` ? 'Removing…' : 'Remove'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {stats && stats.conversations > 0 && (
          <div className="stats">
            <div>
              <b>{stats.conversations}</b>
              <span>conversations in {stats.window.label}</span>
            </div>
            <div>
              <b>{stats.active_days}</b>
              <span>active days</span>
            </div>
            <div>
              <b>{stats.longest_streak?.days ?? 0}</b>
              <span>day longest streak</span>
            </div>
            <div>
              <b>{stats.peak_hour !== null ? `${stats.peak_hour}:00` : '–'}</b>
              <span>peak hour</span>
            </div>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>2 · Year</h2>
        <div className="grid2">
          <label>
            Window
            <select value={settings.year_window} onChange={(e) => save({ year_window: e.target.value as Settings['year_window'] })}>
              <option value="calendar">Calendar year</option>
              <option value="last_12_months">Last 12 months</option>
            </select>
          </label>
          {settings.year_window === 'calendar' && (
            <label>
              Year
              <select value={settings.year ?? currentYear} onChange={(e) => save({ year: Number(e.target.value) })}>
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        <p className="muted small">Times are shown in {settings.timezone}.</p>
      </section>

      <section className="panel">
        <h2>3 · Models</h2>
        <div className="row-actions">
          {Object.entries(PRESETS).map(([name, preset]) => (
            <button key={name} className="chip" onClick={() => save(preset)}>
              {name}
            </button>
          ))}
        </div>
        {providers && (
          <p className="muted small">
            Keys found:{' '}
            {Object.entries(providers)
              .filter(([, p]) => p.configured)
              .map(([n]) => n)
              .join(', ') || 'none yet. Add them to .env and restart, or use the demo models.'}
          </p>
        )}
        {STAGES.map(([key, label, hint]) => {
          const model = settings[key]
          const ping = pings[model]
          return (
            <label key={key}>
              <span>
                {label} <span className="muted small">· {hint}</span>
              </span>
              <span className="inline">
                <input key={model} defaultValue={model} onBlur={(e) => e.target.value !== model && save({ [key]: e.target.value.trim() })} />
                <button className="ghost" type="button" onClick={() => test(model)} disabled={ping === 'pending'}>
                  {ping === 'pending' ? 'Testing…' : 'Test'}
                </button>
              </span>
              {ping && ping !== 'pending' && <small className={ping.ok ? 'ok' : 'error'}>{ping.ok ? `Replied: ${ping.reply}` : ping.error}</small>}
            </label>
          )
        })}
      </section>

      <section className="panel">
        <h2>4 · Private topics</h2>
        <p className="muted small">
          Off means a topic is never named on a card, but it still shapes the art without a label. Crisis content is never used.
        </p>
        <div className="toggles">
          {CATEGORIES.map(([key, label, ex]) => (
            <label key={key} className="toggle">
              <input type="checkbox" checked={!!settings.sensitivity[key]} onChange={(e) => save({ sensitivity: { [key]: e.target.checked } })} />
              <span>
                {label}
                <small className="muted"> {ex}</small>
              </span>
            </label>
          ))}
        </div>
      </section>

      <section className="panel">
        <h2>5 · Run</h2>
        <div className="mode-pick" role="radiogroup" aria-label="Which set">
          {MODES.map((m) => (
            <button key={m.id} role="radio" aria-checked={settings.mode === m.id} className={`mode-option ${settings.mode === m.id ? 'on' : ''}`} disabled={running} onClick={() => save({ mode: m.id })}>
              <b>{m.name}</b>
              <span>{m.blurb}</span>
            </button>
          ))}
        </div>
        {settings.mode === 'fun' && (
          <div className="toggles tone-toggles">
            {TONES.map(([key, label, hint]) => (
              <label key={key} className="toggle">
                <input type="checkbox" checked={!!settings.fun_tone?.[key]} disabled={running} onChange={(e) => save({ fun_tone: { [key]: e.target.checked } })} />
                <span>
                  {label}
                  <small className="muted"> {hint}</small>
                </span>
              </label>
            ))}
          </div>
        )}
        <p className="muted small">Both sets share the same analysis, so once one is made the other only costs the card writing. Each is kept on your shelf.</p>
        <div className="row-actions">
          <button className="ghost" disabled={!!busy || running || !stats?.conversations} onClick={async () => setEstimate((await guard('estimate', () => api.estimate())) ?? null)}>
            {busy === 'estimate' ? 'Estimating…' : 'Estimate cost'}
          </button>
          {!running ? (
            <button
              disabled={!!busy || !stats?.conversations}
              onClick={async () => {
                await guard('run', () => api.run('tag'))
                await pollStatus()
              }}
            >
              Make my {settings.mode === 'fun' ? 'fun' : 'goals'} set
            </button>
          ) : (
            <button className="danger" onClick={() => api.cancel().then(pollStatus)}>
              Stop
            </button>
          )}
          {!running && latest.year?.status === 'done' && (
            <button className="ghost" onClick={async () => { await guard('run', () => api.run('story')); await pollStatus() }}>
              {settings.mode === 'fun' ? 'Write the fun set only' : 'Write the goals set only'}
            </button>
          )}
        </div>
        {estimate && (
          <table className="table">
            <thead>
              <tr>
                <th>Stage</th>
                <th>Model</th>
                <th className="num">Tokens in / out</th>
                <th className="num">Cost</th>
              </tr>
            </thead>
            <tbody>
              {estimate.stages.map((s) => (
                <tr key={s.stage}>
                  <td className="cap">{s.stage}</td>
                  <td className="mono">{s.model}</td>
                  <td className="num">
                    {Math.round(s.tokens_in / 1000)}k / {Math.round(s.tokens_out / 1000)}k
                  </td>
                  <td className="num">{usd(s.cost)}</td>
                </tr>
              ))}
              <tr>
                <td colSpan={3}>
                  <b>Estimated total</b>{' '}
                  <span className="muted small">
                    {estimate.conversations} conversations, {estimate.chunks} chunks
                    {estimate.cached_chunks ? `, ${estimate.cached_chunks} already tagged` : ''}
                  </span>
                </td>
                <td className="num">
                  <b>{usd(estimate.total_cost)}</b>
                </td>
              </tr>
            </tbody>
          </table>
        )}
        {(['tag', 'year', 'story'] as const).map((stage) => {
          const r = latest[stage]
          if (!r) return null
          const pct = r.total ? Math.round((r.done / r.total) * 100) : r.status === 'done' ? 100 : 0
          return (
            <div key={stage} className="progress">
              <div className="progress-head">
                <span>{STAGE_NAMES[stage]}{stage === 'story' && r.mode ? ` · ${r.mode === 'fun' ? 'fun set' : 'goals set'}` : ''}</span>
                <span className={r.status === 'failed' ? 'error' : 'muted'}>
                  {r.status === 'running' ? `${r.done}/${r.total}` : r.status} · {usd(r.cost)}
                </span>
              </div>
              <div className="bar">
                <div style={{ width: `${pct}%` }} className={r.status} />
              </div>
              {r.message && <small className={r.status === 'failed' ? 'error' : 'muted'}>{r.message}</small>}
              {r.details && <RunDetailsPanel details={r.details} failed={r.status === 'failed'} />}
            </div>
          )
        })}
      </section>
    </main>
  )
}
