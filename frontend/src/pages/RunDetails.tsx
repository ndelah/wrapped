import { useState } from 'react'
import type { Attempt, RunDetails } from '../api'

function Attempts({ attempts }: { attempts: Attempt[] }) {
  return (
    <table className="run-attempts">
      <thead>
        <tr>
          <th>Try</th>
          <th>Stopped because</th>
          <th className="num">Tokens out</th>
          <th>Problem</th>
        </tr>
      </thead>
      <tbody>
        {attempts.map((a) => (
          <tr key={a.attempt}>
            <td className="num">{a.attempt}</td>
            <td className="mono">{a.finish_reason ?? '—'}</td>
            <td className="num">
              {a.tokens_out ?? '—'}
              {a.max_tokens ? ` / ${a.max_tokens}` : ''}
            </td>
            <td>{a.error}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function Call({ d }: { d: RunDetails }) {
  return (
    <>
      {d.attempts && d.attempts.length > 0 && <Attempts attempts={d.attempts} />}
      {d.last_reply !== undefined && (
        <>
          <div className="small muted">Last reply from the model{d.last_reply ? '' : ' (empty)'}:</div>
          {d.last_reply && <pre className="run-reply">{d.last_reply}</pre>}
        </>
      )}
    </>
  )
}

/** Full detail of a failed (or partly skipped) stage, so it is clear exactly what went wrong. */
export function RunDetailsPanel({ details, failed }: { details: RunDetails; failed: boolean }) {
  const [copied, setCopied] = useState(false)
  const copy = () =>
    navigator.clipboard.writeText(JSON.stringify(details, null, 2)).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    })
  const failures = details.failures ?? []
  return (
    <details className={`run-details ${failed ? 'failed' : 'warn'}`} open={failed}>
      <summary>{failed ? 'What went wrong' : details.warning ?? 'Details'}</summary>
      <dl className="run-facts">
        {details.error_type && (
          <>
            <dt>Error</dt>
            <dd className="mono">{details.error_type}</dd>
          </>
        )}
        {details.model && (
          <>
            <dt>Model</dt>
            <dd className="mono">{details.model}</dd>
          </>
        )}
        {details.task && (
          <>
            <dt>Step</dt>
            <dd className="mono">{details.task}</dd>
          </>
        )}
        {details.failed_chunks !== undefined && (
          <>
            <dt>Excerpts</dt>
            <dd>
              {details.failed_chunks} of {details.total_chunks} failed
            </dd>
          </>
        )}
      </dl>
      {details.error && !failures.length && <p className="small">{details.error}</p>}
      <Call d={details} />
      {failures.length > 0 && (
        <div className="run-failures">
          {failures.map((f, i) => (
            <details key={i}>
              <summary>
                <b>{f.conversation ?? 'Excerpt'}</b>
                {f.date ? ` · ${f.date}` : ''}
                {f.messages ? ` · messages ${f.messages}` : ''}
                <span className="small muted"> — {f.error}</span>
              </summary>
              <Call d={f} />
            </details>
          ))}
          {(details.failed_chunks ?? failures.length) > failures.length && (
            <p className="small muted">Showing the first {failures.length}.</p>
          )}
        </div>
      )}
      <p className="small muted">
        {details.task === 'tag' && 'Excerpts that were tagged are saved, so running again only redoes the ones that failed. '}
        <button type="button" className="link" onClick={copy}>
          {copied ? 'Copied' : 'Copy details'}
        </button>
      </p>
    </details>
  )
}
