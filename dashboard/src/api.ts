// Typed client for the control-plane REST API (/api, proxied by Vite in dev).
import { request } from './http'

export type Mode = 'AUTO' | 'REVIEW' | 'MANUAL' | 'PRODUCER'

export interface StageInfo { id: string; label: string; description: string; redoWith: string[]; paid?: string | null }

/** Dry run of a plan file (POST /api/plans/validate): the summary the owner sees before Start, or the reason it was refused. */
export interface PlanSummary {
  ok: true; title: string; totalSec: number; width: number; height: number
  beats: { n: number; startSec: number; durationSec: number; camera: string | null; prompt: string }[]
  lines: { n: number; text: string; beat: number | null; startSec: number | null }[]
  cameraPresets: string[]; moonLayer: boolean; moonImage: string | null; music: string | null; narration: string | null
  paidStages: { id: string; note: string; leaveOut: boolean }[]
  estimate: { clips: number; minutes: number; inrLow: number; inrHigh: number; usdLow: number; usdHigh: number; where: string; note: string } | null
  estimateError?: string
}
export type PlanCheck = PlanSummary | { ok: false; error: string }

export interface VideoSummary {
  id: string
  title: string | null
  prompt: string
  status: string
  current_stage: string | null
  spent_inr: number
  created_at: string
  updated_at: string
  master_asset_id?: string | null
  thumb_asset_id?: string | null
  shots?: number
  current_summary?: string | null
}

export interface StageRun {
  stage: string
  attempt: number
  mode: Mode
  status: string
  summary: string | null
  artifact_json: string | null
  owner_notes: string | null
  started_at: string
  finished_at: string | null
  review_deadline: string | null
  /** Hold before run: the stage waits for you BEFORE it spends; estimateInr is about what it will cost. */
  heldBeforeRun?: boolean
  estimateInr?: number | string | null
  heldReason?: string | null
}

export interface CostRow {
  provider_id: string
  amount_inr: number
  units: number | null
  unit_type: string | null
  estimated: boolean
  note: string | null
  ts: string
}

export interface Finding { severity: 'FAIL' | 'WARN' | 'INFO'; code: string; message: string; ref: string | null }

/** Inspector report for one stage attempt (second-level, independent checks). */
export interface Inspection {
  stage: string
  attempt: number
  verdict: 'PASS' | 'WARN' | 'FAIL'
  findings: Finding[]
  checked: string[]
  created_at: string
}

export interface ShotCritique { shot: number; meaning: number; accuracy: number; continuity: number; literal: boolean; problem: string; fixPrompt: string }
export interface ActCritique { act: string; flow: number; keyMoment: number; continuity: number; mood: number; summary: string; problem: string; shotsToFix: number[] }
export interface VideoCritique { arc: number; hook: number; ending: number; variety: number; summary: string; problem: string }

/** Creative Director report card for one stage (SHOT_PLAN = prompts, KEYFRAMES = the real images). */
export interface CreativeReport {
  stage: 'SHOT_PLAN' | 'KEYFRAMES'
  attempt: number
  model: string | null
  review: { video: VideoCritique | null; acts: ActCritique[]; shots: ShotCritique[] }
  created_at: string
}

export interface VideoDetail extends VideoSummary {
  workflow_id: string
  plan_json: string | null
  modes_json: string
  review_minutes: number
  stageRuns: StageRun[]
  costs: CostRow[]
  budget?: { capInr: number | null; spentInr: number; remainingInr: number | null }  // this video's own spend cap
  inspections: Inspection[]
  master_asset_id: string | null
  master_package_asset_id: string | null
  master_captions_asset_id: string | null
  creativeReviews: CreativeReport[]
}

export interface Provider {
  id: string
  name: string
  kind: string
  capabilities: string
  config: string
  enabled: boolean
}

export interface StylePreset { id: string; name: string; description: string; defaults: Record<string, unknown> }

export interface Source { title: string; uri: string }
export interface Fact { text: string; sources: Source[] }

export interface AudioVersion { assetId: string; uri: string; durationSec: number; createdAt: string; check: string | null; style: string | null }

export interface ScriptLine {
  index: number; text: string; act: string | null; purpose: string | null; spoken: boolean
  audioAssetId: string | null; audioUri: string | null; durationSec: number | null
  voiceStatus: string | null; needsVoice: boolean | null; edited: boolean | null; originalText: string | null
  audioVersions: AudioVersion[] | null; check: string | null
}

export interface ShotRow {
  id: string; ord: number; duration_target_sec: number; shot_type: string | null; camera_move: string | null
  description: string | null; priority: string; overlay_text: string | null; keyframe_asset_id: string | null
  keyframe_provider: string | null; scene_title: string; status: string; error: string | null
  draft_clip_asset_id: string | null; final_clip_asset_id: string | null; clip_status: string | null
  clip_error: string | null; final_wanted: boolean; footage_asset_id: string | null
  prompt_json: {
    intent?: { purpose: string; reviewCriterion: string }
    assetPlan?: {
      assets: {
        kind: 'generated' | 'licensed_footage' | 'owner_asset' | 'archive' | 'diagram' | 'reconstruction'
        role: 'final' | 'reference' | 'control' | 'reconstruction_input'
        requirement: string; rightsCheck: string
      }[]
      continuityAnchor?: string | null
    }
    productionMethod?: 'footage' | 'diagram' | 'ai_video'
    keyframePrompt?: string; motionPrompt?: string; lineIndex?: number | null; startSec?: number; editedByOwner?: boolean
    footageQuery?: string; footageCandidates?: FootageCandidate[]; footageError?: string
  }
}

export interface Production {
  research: { facts: string; queries: string[]; version: number } | null
  concept: { logline: string; bigIdea: string; clockLabel: string; acts: { title: string; purpose: string; approxSec: number }[]; emotionalArc: string } | null
  script: { version: number; lines: ScriptLine[]; voiceName: string; voiceStyle: string; musicBrief: string } | null
  music: { asset_id: string; bpm: number } | null
  shots: ShotRow[]
  animaticAssetId: string | null
  animaticOutdated: boolean
  redoingShots: number
  redoingLines: number
  linesNeedingVoice: number
  /** Version stamp of the script and shot plan: sent back with every edit and redo; a stale one gets a revision conflict. */
  revision?: number
}

/** A paid redo attempt: the same request again (double click, lost reply, refresh) reconnects to the one still running. */
export interface RedoAttempt { attemptId: string; workflowId: string; take: number; status: string; revision: number; reconnected: boolean }

/** The quote of a paid redo: built from the same revision, provider, model, references and length the run will use. */
export interface RedoQuote { revision?: number; quoteHash?: string }

/** 409 revision_conflict: the script or shot plan changed after this page loaded it. The message says what to do. */
export class RevisionConflictError extends Error {
  revision: number
  current: unknown
  constructor(body: { message?: string; revision: number; current?: unknown }) {
    super(`Not saved: this video changed after you opened it (now version ${body.revision}). The page now shows the current text; `
      + 'check it and make your change again.')
    this.name = 'RevisionConflictError'
    this.revision = body.revision
    this.current = body.current
  }
}

/** One key per click, so a retried request reconnects instead of paying twice. */
export const newIdempotencyKey = () =>
  (typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`)

export interface FootageCandidate { nasaId: string; title: string; description: string; credit: string; date: string; thumbUrl: string; previewUrl: string }

export type ClipKind = 'draft' | 'final'

export interface ClipEstimate extends RedoQuote { kind: ClipKind; clips: number; gpuSeconds: number; inr: number; usd: number; wallMinutes: number; needsApproval: boolean; summary: string }

export interface ClipProgressRow { shotId: string; shotNumber?: number; kind: ClipKind; state: string; step?: number; steps?: number; etaSec?: number | null }

export interface ClipVersion { id: string; kind: ClipKind; created_at: string; model: string | null; active: boolean }

export type ImagePolicy = 'AUTO' | 'PREMIUM' | 'FREE'
export interface ShotVersion { id: string; created_at: string; provider: string; model: string; active: boolean }

export const assetUrl = (id: string) => `/api/assets/${id}/content`

const call = async <T>(method: string, path: string, body?: unknown): Promise<T> => {
  try {
    return await request<T>(method, `/api${path}`, body)
  } catch (e) {
    const text = e instanceof Error ? e.message : ''
    if (text.startsWith('409') && text.includes('"revision_conflict"')) {
      const json = text.slice(text.indexOf('{'))
      try { throw new RevisionConflictError(JSON.parse(json)) } catch (parsed) { if (parsed instanceof RevisionConflictError) throw parsed }
    }
    throw e
  }
}

/** Studio power (served by the dashboard's own dev server, so it works while the backend is down). */
export interface StudioStatus { controlPlane: boolean; worker: boolean; busy: string | null; lastOutput: string }

export const studio = {
  status: async (): Promise<StudioStatus> => {
    const r = await fetch('/studio/status')
    if (!r.ok) throw new Error(`${r.status}`)
    return r.json() as Promise<StudioStatus>
  },
  act: async (action: 'start' | 'restart') => {
    const r = await fetch(`/studio/${action}`, { method: 'POST', headers: { 'X-Studio': '1' } })
    if (!r.ok) throw new Error(((await r.json().catch(() => ({}))) as { error?: string }).error ?? `${r.status}`)
  },
}

export interface RouterProvider {
  id: string; name: string; kind: string; enabled: boolean; owner_disabled: boolean; capabilities: string
  quality: number; budget: string; fails: number | null; cooldown_until: string | null; last_error: string | null
  chosen_this_month: number
}
export interface ProducerDecision {
  id: string; stage: string; attempt: number; verdict: 'approve' | 'redo' | 'ask'; confidence: number | null
  summary: string | null; redo_notes: string | null; items: string; model: string | null; cost_inr: number | null
  owner_decision: string | null; owner_notes: string | null; agreed: boolean | null; created_at: string
}
export interface RoutingDecision {
  id: string; stage: string; capability: string; chosen_provider_id: string | null; reason_text: string
  candidates: string; overridden_by_owner: boolean; created_at: string
}

/** GPU side panel: the RunPod account's pods and one bounded read of a pod's log. */
export interface GpuPod {
  id: string; name: string; status: string; costPerHrUsd: number; createdAt: string | null
  runningMinutes: number; spentUsdEstimate: number
}
export interface GpuPods { configured: boolean; pods: GpuPod[]; error?: string }
export interface GpuLogLine { ts: string; source: string; line: string }
export interface GpuLogPage { lines: GpuLogLine[]; next: string | null; error: string | null }

/** This month's spend against the studio's caps (top bar meters). */
export interface Budget {
  geminiCapInr: number; geminiSpentInr: number; geminiRemainingInr: number; gpuCapInr: number; gpuSpentInr: number
  claudeCapInr?: number; claudeSpentInr?: number
  modal?: { meteredUsd: number; creditsUsedUsd: number; billedUsd: number; freeCreditUsd: number; creditLeftUsd: number; fxInrPerUsd: number; fetchedAt: string }
}

/** GPU broker: per-provider readiness (preflight quote, canary proof, monthly cap) and the pod leases the watchdog tracks. */
export interface GpuBrokerProvider {
  provider: string; configured: boolean; preflightOk: boolean | null; preflightAt: string | null; preflightNote: string | null
  proven: boolean; provenNote: string | null; monthlyCapUsd: number; inAutoSearch: boolean
}
export interface GpuLease { pod_id: string; provider: string; name: string; purpose: string; created_at: string; heartbeat_at: string; released_at: string | null }

export const api = {
  gpuBrokerProviders: () => call<GpuBrokerProvider[]>('GET', '/gpu/broker/providers'),
  gpuWatchdog: () => call<{ leases: GpuLease[] }>('GET', '/gpu/watchdog'),
  gpuPods: () => call<GpuPods>('GET', '/gpu/pods'),
  gpuLogs: (id: string, since: string | null) =>
    call<GpuLogPage>('GET', `/gpu/pods/${encodeURIComponent(id)}/logs${since ? `?since=${encodeURIComponent(since)}` : '?tail=150'}`),
  /** The stage list, each stage tagged with what paid service it calls (if any). */
  stages: async (): Promise<StageInfo[]> => {
    const [list, paid] = await Promise.all([call<StageInfo[]>('GET', '/stages'), call<Record<string, string>>('GET', '/stages/paid').catch(() => ({}))])
    return list.map((s) => ({ ...s, paid: (paid as Record<string, string>)[s.id] ?? null }))
  },
  styles: () => call<StylePreset[]>('GET', '/styles'),
  providers: () => call<Provider[]>('GET', '/providers'),
  videos: () => call<VideoSummary[]>('GET', '/videos'),
  video: (id: string) => call<VideoDetail>('GET', `/videos/${id}`),
  production: (id: string) => call<Production>('GET', `/videos/${id}/production`),
  budget: () => call<Budget>('GET', '/budget'),
  createVideo: (prompt: string, defaultMode: Mode, modes: Record<string, Mode>, reviewMinutes: number) =>
    call<{ id: string }>('POST', '/videos', { prompt, defaultMode, modes, reviewMinutes }),
  validatePlan: (plan: unknown) => call<PlanCheck>('POST', '/plans/validate', { plan }),
  createVideoFromPlan: (plan: unknown, defaultMode: Mode, modes: Record<string, Mode>, reviewMinutes: number) =>
    call<{ id: string }>('POST', '/videos', { plan, defaultMode, modes, reviewMinutes }),
  archiveVideo: (id: string, archived = true) => call<{ archived: boolean }>('PUT', `/videos/${id}/archive`, { archived }),
  setReviewMinutes: (id: string, minutes: number) => call<void>('PUT', `/videos/${id}/review-minutes`, { minutes }),
  approve: (id: string, stage: string, notes?: string) =>
    call<void>('POST', `/videos/${id}/stages/${stage}/approve`, { notes: notes ?? null }),
  reject: (id: string, stage: string, notes: string) =>
    call<void>('POST', `/videos/${id}/stages/${stage}/reject`, { notes }),
  setMode: (id: string, stage: string, mode: Mode) => call<void>('PUT', `/videos/${id}/modes/${stage}`, { mode }),
  setAllModes: (id: string, mode: Mode) => call<void>('PUT', `/videos/${id}/modes`, { mode }),
  clipEstimate: (id: string, kind: ClipKind, shotIds: string[]) =>
    call<ClipEstimate>('GET', `/videos/${id}/clips/estimate?kind=${kind}${shotIds.map((s) => `&shotIds=${s}`).join('')}`),
  redoClips: (id: string, shotIds: string[], kind: ClipKind, quote?: RedoQuote) =>
    call<RedoAttempt>('POST', `/videos/${id}/clips/redo`,
      { shotIds, kind, revision: quote?.revision ?? null, quoteHash: quote?.quoteHash ?? null, idempotencyKey: newIdempotencyKey() }),
  stopClips: (id: string) => call<void>('POST', `/videos/${id}/clips/stop`),
  clipProgress: (id: string) => call<{ clips: ClipProgressRow[]; finished: boolean }>('GET', `/videos/${id}/clips/progress`),
  setFinalWanted: (shotId: string, wanted: boolean) => call<void>('PUT', `/shots/${shotId}/final-wanted?wanted=${wanted}`),
  clipVersions: (shotId: string) => call<ClipVersion[]>('GET', `/shots/${shotId}/clips`),
  selectClip: (shotId: string, assetId: string) => call<void>('PUT', `/shots/${shotId}/clips/${assetId}`),
  footage: (id: string, shotId: string, body: { query?: string; nasaId?: string; startSec?: number | null }) =>
    call<{ workflowId: string }>('POST', `/videos/${id}/shots/${shotId}/footage`, body),
  clearFootage: (shotId: string) => call<void>('DELETE', `/shots/${shotId}/footage`),
  reviewImages: (id: string) => call<{ workflowId: string }>('POST', `/videos/${id}/creative-review`),
  rerun: (id: string, stage: string) => call<{ stages: string[] }>('POST', `/videos/${id}/stages/${stage}/rerun`),
  estimateShots: (id: string, shotIds: string[], policy: ImagePolicy) =>
    call<{ shots: number; estimatedInr: number; description: string; note: string } & RedoQuote>('POST', `/videos/${id}/shots/estimate`, { shotIds, policy }),
  redoShots: (id: string, shotIds: string[], notes: string, policy: ImagePolicy, quote?: RedoQuote) =>
    call<RedoAttempt>('POST', `/videos/${id}/shots/redo`, { shotIds, notes: notes || null, policy, revision: quote?.revision ?? null,
      quoteHash: quote?.quoteHash ?? null, idempotencyKey: newIdempotencyKey() }),
  editShotPrompt: (shotId: string, keyframePrompt: string, revision?: number) =>
    call<{ revision: number }>('PUT', `/shots/${shotId}/prompt`, { keyframePrompt, revision: revision ?? null }),
  sourceCandidates: (shotId: string) => call<import('./pages/SourceAssets').SourceCandidate[]>('GET', `/shots/${shotId}/source-candidates`),
  sourceStatus: (shotId: string) => call<import('./pages/SourceAssets').SourceStatus[]>('GET', `/shots/${shotId}/sources`),
  uploadReference: async (shotId: string, index: number, file: File, note: string, generated: boolean) => {
    const response = await fetch(`/api/shots/${shotId}/sources/${index}/upload`, {
      method: 'POST', body: file,
      headers: { 'Content-Type': file.type || 'application/octet-stream',
        'X-Reference-Name': encodeURIComponent(file.name),
        'X-Reference-Clearance': encodeURIComponent(note),
        'X-Reference-Cleared': 'yes', 'X-Reference-Origin': generated ? 'generated' : 'non-generated' },
    })
    if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`)
    return await response.json() as { assetId: string; sha256: string }
  },
  bindSource: (shotId: string, index: number, assetId: string, clearanceNote: string) =>
    call<void>('PUT', `/shots/${shotId}/sources/${index}`, { assetId, clearanceNote }),
  shotVersions: (shotId: string) => call<ShotVersion[]>('GET', `/shots/${shotId}/versions`),
  selectKeyframe: (shotId: string, assetId: string) => call<void>('PUT', `/shots/${shotId}/keyframe`, { assetId }),
  editLine: (id: string, index: number, text: string, spoken?: boolean, revision?: number) =>
    call<ScriptLine & { revision: number }>('PUT', `/videos/${id}/script/lines/${index}`, { text, spoken: spoken ?? null, revision: revision ?? null }),
  redoLines: (id: string, lines: number[], style: string, revision?: number) =>
    call<RedoAttempt>('POST', `/videos/${id}/script/lines/redo`,
      { lines, style: style || null, revision: revision ?? null, idempotencyKey: newIdempotencyKey() }),
  /** Spend per accepted second of finished video, and the rejected takes behind it. */
  videoCost: (id: string) => call<{ totalInr: number | string; acceptedSeconds: number | null; acceptedFrom: string | null
    costPerAcceptedSecondInr: number | string | null; rejectedTakes: number; rejectedByKind: Record<string, number> }>('GET', `/videos/${id}/cost`),
  selectLineVoice: (id: string, index: number, assetId: string) =>
    call<void>('PUT', `/videos/${id}/script/lines/${index}/voice`, { assetId }),
  pause: (id: string) => call<void>('POST', `/videos/${id}/pause`),
  routerProviders: () => call<RouterProvider[]>('GET', '/routing/providers'),
  routerBudgets: () => call<{ bucket: string; shareLeft: number; lambda: number }[]>('GET', '/routing/budgets'),
  setProviderOn: (id: string, on: boolean) => call<void>('PUT', `/routing/providers/${id}/enabled?on=${on}`),
  resetProvider: (id: string) => call<void>('POST', `/routing/providers/${id}/reset`),
  routing: (videoId: string) => call<RoutingDecision[]>('GET', `/videos/${videoId}/routing`),
  producer: (videoId: string) => call<{ decisions: ProducerDecision[]; agreement: { decided: number; agreed: number; rate: number };
    summary: { approved: number; redone: number; asked: number; spend_approved: number; review_cost: number; spentInr: number; budgetInr: number; trust: string; deciding: boolean } }>('GET', `/videos/${videoId}/producer`),
  producerSettings: () => call<{ trust: 'auto' | 'advise' | 'decide'; deciding: boolean; agreement: { decided: number; agreed: number; rate: number } }>('GET', '/producer/settings'),
  setProducerTrust: (trust: string) => call<void>('PUT', '/producer/settings', { trust }),
  producerRules: () => call<{ id: string; stage: string | null; rule_text: string; source: string; enabled: boolean; evidence: number }[]>('GET', '/producer/rules'),
  addProducerRule: (stage: string | null, text: string) => call<void>('POST', '/producer/rules', { stage, text }),
  updateProducerRule: (id: string, body: { text?: string; enabled?: boolean }) => call<void>('PUT', `/producer/rules/${id}`, body),
  deleteProducerRule: (id: string) => call<void>('DELETE', `/producer/rules/${id}`),
  resume: (id: string) => call<void>('POST', `/videos/${id}/resume`),
}
