/** A worker subagent a run has going now. */
export type Worker = {
  /** The description the run gave it, such as "Step 68: verify the menu". */
  description: string
  /** The model alias it runs on, such as "sonnet", when the run named one. */
  model?: string
  /** When it started, in milliseconds since the epoch. */
  startedAt: number
  /** When its transcript last changed. */
  activeAt: number
}

/**
 * Where a run stands: its background session's state as `claude agents`
 * reports it (`blocked` waits for the user), `ended` when no session of
 * the run is listed, or `unknown` while `claude agents` has never answered.
 */
export type RunState = 'working' | 'blocked' | 'failed' | 'done' | 'stopped' | 'ended' | 'unknown'

/** One long run of the project, from its plan and its session. */
export type Run = {
  /** The plan's file name without ".md", such as "fix-tests-1a2b3c4d". */
  name: string
  /** The folder the run works in, which holds its plan in `.long-run/`. */
  project: string
  runtime: 'claude' | 'antigravity'
  state: RunState
  /** What the session says beyond its state: what it needs, or why it stopped. */
  detail?: string
  /** The background session's short id, for `claude attach`. */
  id?: string
  /** The Antigravity run's process id. */
  pid?: number
  /** When the session started. */
  startedAt?: number
  /** When the plan last changed, or the session started when the plan is missing. */
  updatedAt: number
  /** Set when the run's folder holds no plan for it. */
  isPlanMissing?: true
  /** The plan's absolute path. */
  plan: string
  /** The goal's condition, without the part that ends the run at a limit. */
  goal: string
  /** How many journal entries start with "Step". */
  steps: number
  /** The journal's last entries, oldest first. */
  journal: string[]
  workers: Worker[]
}

/** What the last check of the project's runs found. */
export type Snapshot = {
  /** The runs to show: every live one, from any folder, then the latest others. */
  runs: Run[]
  /** How many ended runs each scope leaves out. */
  older: { all: number; here: number }
  /** When the check ran. */
  checkedAt: number
  /** Why the check may be wrong, such as `claude agents` failing. */
  note?: string
}

/** Which runs the pane lists: those of every folder, or of the session's folder only. */
export type Scope = 'all' | 'here'

/** What the pane shows: every run, or one run in full, by its plan's path. */
export type View = { kind: 'list' } | { kind: 'run'; plan: string }

declare module 'claude-code' {
  interface PluginState {
    'long-run': {
      /** The project's runs, as the last check found them. */
      snapshot: Shaped<Snapshot>
      /** What the pane shows now. */
      view: Shaped<View>
      /** Which runs the pane lists; kept across sessions in the store. */
      scope: Shaped<Scope>
    }
  }
}
