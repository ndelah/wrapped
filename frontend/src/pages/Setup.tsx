import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  api,
  MODES,
  type Card,
  type Mode,
  type Estimate,
  type ImportBatch,
  type UploadResult,
  type Ping,
  type Providers,
  type Run,
  type Settings,
  type ShelfEntry,
  type Stats,
} from '../api'
import { CardFront } from '../cards/Card'
import { useDesign } from '../design'
import sampleCards from '../home/sample-cards.json'
import { RunDetailsPanel } from './RunDetails'

const STAGES = [
  ['model_tag', 'Reading', 'Small and cheap, good at JSON. Runs once per chunk.'],
  ['model_year', 'Thinking', 'Mid-size. Merges themes and judges each storyline.'],
  ['model_story', 'Writing', 'Your strongest model. Writes about fifteen cards.'],
] as const

type Preset = Pick<Settings, 'model_tag' | 'model_year' | 'model_story'>
const PROVIDERS: { id: string; name: string; note: string; preset: Preset }[] = [
  {
    id: 'anthropic',
    name: 'Claude',
    note: 'Haiku, Sonnet, Opus',
    preset: { model_tag: 'anthropic/claude-haiku-5-5', model_year: 'anthropic/claude-sonnet-5-5', model_story: 'anthropic/claude-opus-5-5' },
  },
  { id: 'openai', name: 'OpenAI', note: 'GPT-5 mini, GPT-5', preset: { model_tag: 'openai/gpt-5-mini', model_year: 'openai/gpt-5', model_story: 'openai/gpt-5' } },
  { id: 'ollama', name: 'Ollama', note: 'Local, free, slower', preset: { model_tag: 'ollama/qwen2.5:14b', model_year: 'ollama/qwen2.5:32b', model_story: 'ollama/qwen2.5:32b' } },
  { id: 'demo', name: 'Demo', note: 'Offline stand-in, $0', preset: { model_tag: 'demo/offline', model_year: 'demo/offline', model_story: 'demo/offline' } },
]
const KEY_NAME: Record<string, string> = { anthropic: 'ANTHROPIC_API_KEY', openai: 'OPENAI_API_KEY' }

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

const MODE_EXTRA: Record<Mode, { examples: string[]; tone: string }> = {
  goals: { examples: ['Goals board', 'Year in 12', 'Breakthroughs', 'Letter to next year'], tone: 'Reflective' },
  fun: { examples: ['Top topics', 'AI clock', 'Obsessions', 'Superlatives'], tone: 'Playful' },
}

const RUN_STEPS = [
  ['tag', 'Reading your chats', 'Tagging topics, goals and moments, a chunk at a time.'],
  ['year', 'Finding your storylines', 'Connecting the threads of your year.'],
  ['story', 'Writing your cards', 'Picking the moments and writing each card.'],
] as const

const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

const CURRENT_YEAR = new Date().getFullYear()

const usd = (v: number | null | undefined) =>
  v === null || v === undefined ? 'unknown' : v < 0.01 ? (v === 0 ? '$0' : '< $0.01') : `$${v.toFixed(2)}`

const plural = (count: number, one: string, many = `${one}s`) => `${count.toLocaleString()} ${count === 1 ? one : many}`

function batchSummary(b: ImportBatch): string {
  const parts: string[] = []
  if (b.conversations || (!b.projects && !b.memories)) parts.push(plural(b.conversations, 'conversation'))
  if (b.projects) parts.push(plural(b.projects, 'project'))
  if (b.memories) parts.push(plural(b.memories, 'memory', 'memories'))
  return parts.join(', ')
}

function providerOf(settings: Settings): string {
  const p = settings.model_story.split('/')[0]
  return PROVIDERS.some((x) => x.id === p) ? p : 'custom'
}

/** A numbered step on the left rail; turns into a lit check when done. */
function Step({ n, title, sub, done, children, id }: { n: number; title: string; sub?: ReactNode; done?: boolean; children: ReactNode; id?: string }) {
  return (
    <section className={`step ${done ? 'done' : ''}`} id={id}>
      <div className="step-dot" aria-hidden>
        {done ? <Check /> : n}
      </div>
      <div className="step-body">
        <header className="step-head">
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </header>
        {children}
      </div>
    </section>
  )
}

const Check = () => (
  <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
    <path d="M3.5 8.5l3 3 6-7" />
  </svg>
)

/** Three cards fanned out, spreading a little more on hover. */
function Fan({ cards }: { cards: Card[] }) {
  const design = useDesign()
  return (
    <div className="fan" aria-hidden>
      <div className="fan-sun" />
      {cards.map((c, i) => (
        <div key={c.id} className={`fan-card fan-${i}`}>
          <CardFront card={c} live design={design} />
        </div>
      ))}
    </div>
  )
}

export function Setup({ onDone, onOpenSet }: { onDone: (year: number, mode: Mode) => void; onOpenSet: (year: number, mode: Mode) => void }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [providers, setProviders] = useState<Providers | null>(null)
  const [imports, setImports] = useState<ImportBatch[]>([])
  const [years, setYears] = useState<number[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [estimate, setEstimate] = useState<Estimate | null>(null)
  const [shelf, setShelf] = useState<ShelfEntry[]>([])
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
    const [imp, st, sh] = await Promise.all([api.imports(), api.stats().catch(() => null), api.shelf().catch(() => [])])
    setImports(imp.imports)
    setYears(imp.years)
    setStats(st)
    setShelf(sh)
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

  // The estimate is computed locally (no model call), so keep it fresh on its own.
  const hasChats = !!stats?.conversations
  useEffect(() => {
    if (!hasChats || running || estimate) return
    const t = setTimeout(() => api.estimate().then(setEstimate).catch(() => {}), 300)
    return () => clearTimeout(t)
  }, [hasChats, running, estimate])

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

  const loadDemo = async () => {
    const r = await guard('demo', () => api.demo())
    if (r) {
      setStats(r.stats)
      setSettings(await api.settings())
      setEstimate(null)
      await refreshData()
      scrollTo('step-set')
    }
  }

  const test = async (model: string) => {
    setPings((p) => ({ ...p, [model]: 'pending' }))
    const result = await api.testModel(model).catch((e: Error): Ping => ({ ok: false, model, error: e.message }))
    setPings((p) => ({ ...p, [model]: result }))
  }

  if (!settings)
    return (
      <main className="home">
        <div className="home-loading">{error ? <p className="error">{error}</p> : <span className="sun-spinner" aria-label="Loading" />}</div>
      </main>
    )

  const latest: Record<string, Run | undefined> = {}
  for (const r of [...runs].reverse()) latest[r.stage] = r
  const yearLabel = stats?.window.label ?? settings.year ?? CURRENT_YEAR
  const yearOptions = Array.from(new Set([...years, CURRENT_YEAR, settings.year ?? CURRENT_YEAR])).sort((a, b) => b - a)
  const provider = providerOf(settings)
  const providerInfo = PROVIDERS.find((p) => p.id === provider)
  const keyReady = provider === 'demo' || provider === 'custom' || !!providers?.[provider]?.configured
  const privateOn = CATEGORIES.filter(([k]) => settings.sensitivity[k]).length
  const newest = [...shelf].sort((a, b) => b.year - a.year || (a.mode === 'goals' ? -1 : 1))[0]
  const samples = sampleCards as unknown as Card[]
  const fanCards = newest?.cover ? [samples[0], samples[1], newest.cover] : samples
  const showProgress = running || RUN_STEPS.some(([s]) => latest[s]?.status === 'failed' || latest[s]?.status === 'cancelled')
  const modeName = settings.mode === 'fun' ? 'fun' : 'goals'
  const existing = shelf.find((s) => s.year === yearLabel && s.mode === settings.mode)

  return (
    <main className="home">
      {/* ---------- Hero ---------- */}
      <section className="hero">
        <div className="hero-copy">
          <p className="eyebrow">Your year with AI · {yearLabel}</p>
          <h1>
            Your year,
            <br />
            <span className="sunlit">dealt as cards.</span>
          </h1>
          <p className="lede">
            Wrapped reads a year of your Claude and ChatGPT chats and turns it into a numbered, collectible card set: the goals you chased, the
            things you got hooked on, and how far you came.
          </p>
          <div className="row-actions">
            {newest ? (
              <>
                <button className="big" onClick={() => onOpenSet(newest.year, newest.mode)}>
                  Open your {newest.year} {newest.mode === 'fun' ? 'fun' : 'goals'} set
                </button>
                <button className="ghost big" onClick={() => scrollTo('step-chats')}>
                  Make another
                </button>
              </>
            ) : (
              <>
                <button className="big" onClick={() => scrollTo('step-chats')}>
                  Get started
                </button>
                <button className="ghost big" disabled={!!busy} onClick={loadDemo}>
                  {busy === 'demo' ? 'Loading…' : 'Try it with demo data'}
                </button>
              </>
            )}
          </div>
          <ul className="promises">
            <li>
              <i /> Stays on this machine
            </li>
            <li>
              <i /> Your key, your model
            </li>
            <li>
              <i /> No questionnaires
            </li>
          </ul>
        </div>
        <Fan cards={fanCards} />
      </section>

      {error && <p className="error banner">{error}</p>}

      {/* ---------- Steps ---------- */}
      <div className="steps">
        <Step
          n={1}
          id="step-chats"
          title="Bring your chats"
          done={hasChats}
          sub={hasChats ? `${plural(stats!.conversations, 'conversation')} found in ${stats!.window.label}.` : 'Drop the export zips from Claude or ChatGPT. Nothing is uploaded anywhere.'}
        >
          <div
            className={`drop ${drag ? 'over' : ''} ${busy === 'upload' ? 'busy' : ''}`}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && fileRef.current?.click()}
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
            <div className="drop-orb" aria-hidden />
            <strong>{busy === 'upload' ? 'Reading your exports…' : hasChats ? 'Add more exports' : 'Drop your export zips here'}</strong>
            <span className="muted small">or click to choose. Select every zip at once; re-importing a newer export just updates it.</span>
            <span className="source-pills">
              <span>Claude</span>
              <span>ChatGPT</span>
            </span>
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

          {stats && stats.conversations > 0 && (
            <div className="stats">
              <div>
                <b>{stats.conversations.toLocaleString()}</b>
                <span>conversations</span>
              </div>
              <div>
                <b>{stats.active_days}</b>
                <span>active days</span>
              </div>
              <div>
                <b>{stats.longest_streak?.days ?? 0}</b>
                <span>day streak</span>
              </div>
              <div>
                <b>{stats.peak_hour !== null ? `${stats.peak_hour}:00` : '–'}</b>
                <span>peak hour</span>
              </div>
            </div>
          )}

          <details className="fold">
            <summary>How do I get my export?</summary>
            <div className="howto">
              <div>
                <h3>Claude</h3>
                <ol>
                  <li>Settings, Privacy, Export data.</li>
                  <li>Wait for the email, then download every zip.</li>
                  <li>
                    Drop all <code>conversations-*</code> parts, plus <code>projects-*</code> and <code>memories-*</code> so Wrapped knows your goals. Other
                    parts are skipped for you.
                  </li>
                </ol>
              </div>
              <div>
                <h3>ChatGPT</h3>
                <ol>
                  <li>Settings, Data controls, Export.</li>
                  <li>Download the zip from the email.</li>
                  <li>Drop it here as is.</li>
                </ol>
              </div>
            </div>
          </details>

          {imports.length > 0 && (
            <details className="fold">
              <summary>
                {plural(imports.length, 'file')} imported
              </summary>
              <table className="table">
                <tbody>
                  {imports.slice(0, 8).map((b) => (
                    <tr key={b.id}>
                      <td className="cap">{b.source}</td>
                      <td>{b.file_name}</td>
                      <td className="num">{batchSummary(b)}</td>
                      <td className="num muted">{b.conversations > 0 ? `${b.new_conversations} new` : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="row-actions">
                <button
                  className="ghost danger small-btn"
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
              </div>
            </details>
          )}
          {!hasChats && (
            <p className="muted small">
              No exports handy?{' '}
              <button className="link" disabled={!!busy} onClick={loadDemo}>
                Load synthetic demo data
              </button>{' '}
              and try the whole thing for free.
            </p>
          )}
        </Step>

        <Step n={2} id="step-set" title="Pick your set" done={hasChats} sub="Both come from the same reading of your year. Once one is made, the other only costs the card writing.">
          <div className="mode-pick" role="radiogroup" aria-label="Which set">
            {MODES.map((m) => {
              const made = shelf.some((s) => s.year === yearLabel && s.mode === m.id)
              return (
                <button
                  key={m.id}
                  role="radio"
                  aria-checked={settings.mode === m.id}
                  className={`mode-option mode-${m.id} ${settings.mode === m.id ? 'on' : ''}`}
                  disabled={running}
                  onClick={() => save({ mode: m.id })}
                >
                  <span className="mode-orb" aria-hidden />
                  <span className="mode-tag">
                    {MODE_EXTRA[m.id].tone}
                    {made ? ' · on your shelf' : ''}
                  </span>
                  <b>{m.name}</b>
                  <span className="mode-blurb">{m.blurb}</span>
                  <span className="mode-examples">
                    {MODE_EXTRA[m.id].examples.map((x) => (
                      <em key={x}>{x}</em>
                    ))}
                  </span>
                </button>
              )
            })}
          </div>
        </Step>

        <Step n={3} title="Check the details" done={hasChats && keyReady} sub="Sensible defaults are set. Open any of these to change them.">
          <div className="folds">
            <details className="fold card-fold">
              <summary>
                <span className="fold-label">Year</span>
                <span className="fold-value">{settings.year_window === 'calendar' ? `Calendar year ${settings.year ?? CURRENT_YEAR}` : 'Last 12 months'}</span>
              </summary>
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
                    <select value={settings.year ?? CURRENT_YEAR} onChange={(e) => save({ year: Number(e.target.value) })}>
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
            </details>

            <details className="fold card-fold">
              <summary>
                <span className="fold-label">Model</span>
                <span className="fold-value">
                  {providerInfo?.name ?? 'Custom'}
                  {!keyReady && <span className="warn-dot"> · key missing</span>}
                </span>
              </summary>
              <div className="provider-pick" role="radiogroup" aria-label="Model provider">
                {PROVIDERS.map((p) => {
                  const ready = p.id === 'demo' || !!providers?.[p.id]?.configured
                  return (
                    <button key={p.id} role="radio" aria-checked={provider === p.id} className={`provider ${provider === p.id ? 'on' : ''}`} onClick={() => save(p.preset)}>
                      <b>{p.name}</b>
                      <span>{p.note}</span>
                      <small className={ready ? 'ok' : 'muted'}>{ready ? (p.id === 'demo' ? 'Always ready' : p.id === 'ollama' ? 'Found' : 'Key found') : p.id === 'ollama' ? 'Not found' : 'No key yet'}</small>
                    </button>
                  )
                })}
              </div>
              {!keyReady && KEY_NAME[provider] && (
                <p className="hint">
                  Add <code>{KEY_NAME[provider]}</code> to your <code>.env</code> file and restart Wrapped, or pick Demo to try it for free.
                </p>
              )}
              <details className="fold inner">
                <summary>Fine-tune each model</summary>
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
              </details>
            </details>

            <details className="fold card-fold">
              <summary>
                <span className="fold-label">Private topics</span>
                <span className="fold-value">{privateOn === 0 ? 'All kept off cards' : `${privateOn} allowed on cards`}</span>
              </summary>
              <p className="muted small">
                Switched off, a topic is never named on a card, though it can still shape the art without a label. Crisis content is never used.
              </p>
              <div className="toggles">
                {CATEGORIES.map(([key, label, ex]) => (
                  <label key={key} className="toggle">
                    <input type="checkbox" role="switch" checked={!!settings.sensitivity[key]} onChange={(e) => save({ sensitivity: { [key]: e.target.checked } })} />
                    <span>
                      {label}
                      <small className="muted">{ex}</small>
                    </span>
                  </label>
                ))}
              </div>
            </details>
          </div>
        </Step>

        <Step n={4} title={running ? `Making your ${modeName} set…` : `Make your ${yearLabel} ${modeName} set`} done={!!existing && !running}>
          <div className={`make ${running ? 'is-running' : ''}`}>
            {!running && (
              <div className="make-row">
                <div className="make-cost">
                  <span className="fold-label">Estimated cost</span>
                  <b>{hasChats ? (estimate ? usd(estimate.total_cost) : '…') : '–'}</b>
                  {estimate && (
                    <details className="fold inner">
                      <summary>
                        {plural(estimate.conversations, 'conversation')}, {plural(estimate.chunks, 'chunk')}
                        {estimate.cached_chunks ? `, ${estimate.cached_chunks} already read` : ''}
                      </summary>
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
                        </tbody>
                      </table>
                    </details>
                  )}
                </div>
                <div className="make-actions">
                  <button
                    className="big glow"
                    disabled={!!busy || !hasChats}
                    onClick={async () => {
                      await guard('run', () => api.run('tag'))
                      await pollStatus()
                    }}
                  >
                    {existing ? `Make it again` : `Deal my cards`}
                  </button>
                  {latest.year?.status === 'done' && (
                    <button
                      className="link"
                      onClick={async () => {
                        await guard('run', () => api.run('story'))
                        await pollStatus()
                      }}
                    >
                      Only rewrite the {modeName} cards
                    </button>
                  )}
                  {existing && (
                    <button className="link" onClick={() => onOpenSet(existing.year, existing.mode)}>
                      Open the one on your shelf
                    </button>
                  )}
                </div>
              </div>
            )}
            {!hasChats && <p className="muted small">Bring your chats in step 1 first.</p>}
            {hasChats && !keyReady && !running && <p className="hint">The {providerInfo?.name} key is missing, so this run would fail. See Model in step 3.</p>}

            {showProgress && (
              <ol className="run-steps">
                {RUN_STEPS.map(([stage, title, blurb]) => {
                  const r = latest[stage]
                  const pct = r ? (r.total ? Math.round((r.done / r.total) * 100) : r.status === 'done' ? 100 : 0) : 0
                  const state = r?.status ?? 'waiting'
                  return (
                    <li key={stage} className={`run-step ${state}`}>
                      <div className="run-step-head">
                        <span className="run-step-dot" aria-hidden>
                          {state === 'done' ? <Check /> : null}
                        </span>
                        <span className="run-step-title">{title}</span>
                        <span className={`run-step-meta ${state === 'failed' ? 'error' : 'muted'}`}>
                          {state === 'running' ? `${pct}%` : state === 'waiting' ? '' : state} {r && r.cost ? `· ${usd(r.cost)}` : ''}
                        </span>
                      </div>
                      {state === 'running' && (
                        <>
                          <p className="muted small">{r?.message || blurb}</p>
                          <div className="bar">
                            <div style={{ width: `${pct}%` }} className={state} />
                          </div>
                        </>
                      )}
                      {r?.message && state === 'failed' && <small className="error">{r.message}</small>}
                      {r?.details && <RunDetailsPanel details={r.details} failed={state === 'failed'} />}
                    </li>
                  )
                })}
              </ol>
            )}
            {running && (
              <div className="row-actions">
                <button className="ghost danger" onClick={() => api.cancel().then(pollStatus)}>
                  Stop
                </button>
                <span className="muted small">You can leave this page; it keeps going.</span>
              </div>
            )}
          </div>
        </Step>
      </div>
    </main>
  )
}
