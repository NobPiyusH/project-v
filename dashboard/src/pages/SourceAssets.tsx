import { useState } from 'react'
import { api, assetUrl } from '../api'
import { usePoll } from '../hooks'
import { ReferenceUpload } from './ReferenceUpload'

export interface SourceStatus {
  index: number; requirement: string; role: string; ready: boolean; problems: string[]
  binding: { assetId?: string; clearanceNote?: string }
}

export interface SourceCandidate {
  id: string; name: string; kind: string; provider: string | null; generated: boolean | null
  licence: string | null; commercial: boolean | null
}

export function SourceAssets({ shotId }: { shotId: string }) {
  const { data, refresh, error } = usePoll<SourceStatus[]>(() => api.sourceStatus(shotId), 5000, [shotId])
  const { data: candidates, error: candidateError, refresh: refreshCandidates } = usePoll<SourceCandidate[]>(() => api.sourceCandidates(shotId), 10000, [shotId])
  return <div>
    {(error || candidateError) && <div className="error">{error || candidateError}</div>}
    {data?.map((item) => <SourceRow key={`${item.index}-${item.binding.assetId ?? ''}-${item.binding.clearanceNote ?? ''}`}
      shotId={shotId} item={item} candidates={candidates ?? []} onChange={() => void refresh()} onUploaded={async () => { await refreshCandidates(); await refresh() }} />)}
  </div>
}

function SourceRow({ shotId, item, candidates, onChange, onUploaded }: {
  shotId: string; item: SourceStatus; candidates: SourceCandidate[]; onChange: () => void; onUploaded: () => Promise<void>
}) {
  const [assetId, setAssetId] = useState(item.binding.assetId ?? '')
  const [note, setNote] = useState(item.binding.clearanceNote ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const chosen = candidates.find((asset) => asset.id === assetId)
  return <div className="small" style={{ display: 'grid', gap: 8, marginBlock: 12 }}>
    <strong>{item.ready ? 'Source recorded' : 'Source needs attention'}: {item.requirement}</strong>
    {item.problems.map((problem) => <div key={problem}>{problem}</div>)}
    {item.role === 'reference' && <ReferenceUpload shotId={shotId} index={item.index} onUploaded={onUploaded} />}
    <label>Source from this video
      <select aria-label="Source asset" value={assetId} disabled={busy || item.role === 'final'}
        onChange={(e) => { setAssetId(e.target.value); setNote('') }} style={{ width: '100%' }}>
        <option value="">Choose an asset…</option>
        {assetId && !chosen && <option value={assetId}>Previously attached asset (unavailable)</option>}
        {candidates.map((asset) => <option key={asset.id} value={asset.id}>
          {asset.name} · {asset.kind} · {asset.id.slice(0, 8)}
        </option>)}
      </select>
    </label>
    {item.role === 'final' && <div className="muted">Final footage is chosen with the footage controls below.</div>}
    {!candidates.length && <div className="muted">No assets recorded in this video yet.</div>}
    {chosen && <div>
      {chosen.kind === 'image' && <img src={assetUrl(chosen.id)} alt={chosen.name}
        style={{ width: '100%', maxHeight: 160, objectFit: 'contain' }} />}
      <div>{chosen.provider ?? 'Origin not recorded'} · {chosen.generated ? 'Generated' : chosen.generated === false ? 'Not AI generated' : 'Origin unknown'}</div>
      <div>{chosen.licence ?? 'Licence missing'} · {chosen.commercial === true ? 'Commercial use recorded' : 'Commercial use unverified or disallowed'}</div>
    </div>}
    <label>Clearance evidence
      <input aria-label="Clearance evidence" placeholder="Release or public domain evidence" value={note}
        disabled={busy} onChange={(e) => setNote(e.target.value)} style={{ width: '100%' }} />
    </label>
    <button disabled={busy || !chosen} onClick={async () => {
      setBusy(true); setError('')
      try { await api.bindSource(shotId, item.index, assetId, note); onChange() }
      catch (e) { setError(e instanceof Error ? e.message : String(e)) }
      finally { setBusy(false) }
    }}>{busy ? 'Recording…' : 'Record source'}</button>
    {error && <div className="error">{error}</div>}
  </div>
}
