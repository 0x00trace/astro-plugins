import type { Run, RunState, Worker } from '../types'

/** States in which a run is still going. */
export const LIVE: ReadonlySet<RunState> = new Set<RunState>(['working', 'blocked'])

const SESSION_STATES: ReadonlySet<string> = new Set(['working', 'blocked', 'failed', 'done', 'stopped'])

export const LABEL: Record<RunState, string> = {
  working: 'working',
  blocked: 'needs you',
  failed: 'failed',
  done: 'done',
  stopped: 'stopped',
  ended: 'not running',
  unknown: 'unknown',
}

export const COLOR: Record<RunState, string | undefined> = {
  working: 'success',
  blocked: 'warning',
  failed: 'error',
  done: 'success',
  stopped: undefined,
  ended: undefined,
  unknown: undefined,
}

export type Plan = { goal: string; journal: string[]; steps: number }

const STEP = /^Step\s+\d+/i

// The template's second half, which ends the run at a limit or when it needs the user.
const GOAL_TAIL = /[,.;]?\s+or\s+`?\.long-run\/[^\s`]+`?\s+records\b[\s\S]*$/i

/** The goal's condition, the journal's entries and how many of them are steps. */
export function parsePlan(text: string): Plan {
  const lines = text.split(/\r?\n/)
  const section = (heading: RegExp) => {
    const start = lines.findIndex(line => heading.test(line))
    if (start < 0) return []
    const rest = lines.slice(start + 1)
    const end = rest.findIndex(line => /^#{1,2}\s/.test(line))
    return (end < 0 ? rest : rest.slice(0, end)).map(line => line.trim()).filter(line => line !== '')
  }
  const goal = section(/^#\s+Goal\b/i).join(' ').replace(GOAL_TAIL, '').trim()
  const journal = section(/^##\s+Journal\b/i).map(line => line.replace(/^[-*]\s+/, ''))
  return { goal, journal, steps: journal.filter(line => STEP.test(line)).length }
}

/** A session as `claude agents --json` lists it. */
export type Session = {
  id?: string
  sessionId?: string
  name?: string
  kind?: string
  cwd?: string
  pid?: number
  startedAt?: number
  state?: string
  status?: string
  detail?: string
  needs?: string
  reason?: string
}

export function parseSessions(stdout: string): Session[] | undefined {
  try {
    const parsed: unknown = JSON.parse(stdout)
    return Array.isArray(parsed) ? parsed.filter((one): one is Session => typeof one === 'object' && one !== null) : undefined
  } catch {
    return undefined
  }
}

/** The run's background session: a live one first, else the latest. */
export function sessionFor(name: string, sessions: readonly Session[]): Session | undefined {
  const mine = sessions
    .filter(one => one.kind === 'background' && one.name === `long-run-${name}`)
    .sort((a, b) => (b.startedAt ?? 0) - (a.startedAt ?? 0))
  return mine.find(one => LIVE.has(stateOf(one).state)) ?? mine[0]
}

export function stateOf(session: Session | undefined): { state: RunState; detail?: string } {
  if (session === undefined) return { state: 'ended' }
  const raw = session.state ?? ''
  const state: RunState = SESSION_STATES.has(raw) ? (raw as RunState) : session.pid !== undefined ? 'working' : 'stopped'
  const detail = [session.needs, session.detail, session.reason].find(text => typeof text === 'string' && text.trim() !== '')
  return detail === undefined ? { state } : { state, detail: detail.trim() }
}

// A worker whose transcript has been still this long is taken as gone, whatever its record says.
export const STILL = 3 * 60 * 60 * 1000

function recordOf(meta: string): Record<string, unknown> | undefined {
  try {
    const parsed: unknown = JSON.parse(meta)
    return typeof parsed === 'object' && parsed !== null ? (parsed as Record<string, unknown>) : undefined
  } catch {
    return undefined
  }
}

/** Whether a worker's `.meta.json` record says it finished or was stopped, which never changes after. */
export function isDone(meta: string): boolean {
  const record = recordOf(meta)
  return record !== undefined && (record.finished === true || record.stoppedByUser === true)
}

/** A running worker from its `.meta.json` record, or undefined once it finished or was stopped. */
export function workerFrom(meta: string, metaMtime: number, logMtime: number, now: number): Worker | undefined {
  const record = recordOf(meta)
  if (record === undefined || isDone(meta)) return undefined
  const activeAt = Math.max(metaMtime, logMtime)
  if (now - activeAt > STILL) return undefined
  const text = (value: unknown) => (typeof value === 'string' && value.trim() !== '' ? value.trim() : undefined)
  const description = text(record.description) ?? text(record.agentType) ?? 'worker'
  const model = text(record.model)
  return model === undefined
    ? { description, startedAt: metaMtime, activeAt }
    : { description, model, startedAt: metaMtime, activeAt }
}

const RANK: Record<RunState, number> = { blocked: 0, working: 1, failed: 2, unknown: 3, done: 3, stopped: 3, ended: 3 }

/** Every live run, then the latest others up to `keep`; and how many others are left out. */
export function order(runs: readonly Run[], keep = 5): { shown: Run[]; older: number } {
  const sorted = [...runs].sort((a, b) => RANK[a.state] - RANK[b.state] || b.updatedAt - a.updatedAt)
  const live = sorted.filter(run => LIVE.has(run.state))
  const rest = sorted.filter(run => !LIVE.has(run.state))
  return { shown: [...live, ...rest.slice(0, keep)], older: Math.max(0, rest.length - keep) }
}

/** A span as "45s", "12m", "3h 05m" or "2d 4h". */
export function age(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000))
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 48) return `${hours}h ${String(minutes % 60).padStart(2, '0')}m`
  return `${Math.floor(hours / 24)}d ${hours % 24}h`
}

/** The folder name Claude Code keeps a project's transcripts under. */
export function projectFolder(path: string): string {
  return path.replace(/[^a-zA-Z0-9]/g, '-')
}
