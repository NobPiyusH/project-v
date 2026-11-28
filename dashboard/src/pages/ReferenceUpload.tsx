import { useState } from 'react'
import { api } from '../api'

export function ReferenceUpload({ shotId, index, onUploaded }: {
  shotId: string; index: number; onUploaded: () => Promise<void>
}) {
  const [file, setFile] = useState<File | null>(null)
  const [note, setNote] = useState('')
  const [cleared, setCleared] = useState(false)
  const [generated, setGenerated] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <details>
    <summary>Upload a reference</summary>
    <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
      <label>Reference image (PNG, JPEG or WebP; up to 20 MB)
        <input type="file" aria-label="Reference image file" accept="image/png,image/jpeg,image/webp"
          disabled={busy} onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError('') }} />
      </label>
      <label>Clearance evidence
        <textarea aria-label="Upload clearance evidence" maxLength={2000} value={note}
          disabled={busy} onChange={(e) => setNote(e.target.value)} placeholder="Describe your ownership or permission for commercial use" />
      </label>
      <label><input type="checkbox" checked={cleared} disabled={busy} onChange={(e) => setCleared(e.target.checked)} />
        I own or have permission to use this image commercially.</label>
      <label><input type="checkbox" checked={generated} disabled={busy} onChange={(e) => setGenerated(e.target.checked)} />
        This reference was generated with AI.</label>
      <button disabled={busy || !file || !cleared || !note.trim()} onClick={async () => {
        if (!file) return
        setBusy(true); setError('')
        try {
          if (file.size > 20 * 1024 * 1024) throw new Error('Reference must be at most 20 MB')
          await api.uploadReference(shotId, index, file, note, generated)
          await onUploaded()
        } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
        finally { setBusy(false) }
      }}>{busy ? 'Uploading…' : 'Upload and attach'}</button>
      {error && <div className="error">{error}</div>}
    </div>
  </details>
}
