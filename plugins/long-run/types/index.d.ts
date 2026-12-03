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
 * reports it (`blocked` waits for the user), or `ended` when no session
 * of the run is listed.
 */
export type RunState = 'working' | 'blocked' | 'failed' | 'done' | 'stopped' | 'ended'

/** One long run of the project, from its plan and its session. */
export type Run = {
  /** The plan's file name without ".md", such as "fix-tests-1a2b3c4d". */
  name: string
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
  /** When the plan last changed. */
  updatedAt: number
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
  /** The runs to show: every live one, then the latest others. */
  runs: Run[]
  /** How many ended runs are left out. */
  older: number
  /** When the check ran. */
  checkedAt: number
  /** Why the check may be wrong, such as `claude agents` failing. */
  note?: string
}

/** What the pane shows: every run, or one run in full. */
export type View = { kind: 'list' } | { kind: 'run'; name: string }

declare module 'claude-code' {
  interface PluginState {
    'long-run': {
      /** The project's runs, as the last check found them. */
      snapshot: Shaped<Snapshot>
      /** What the pane shows now. */
      view: Shaped<View>
    }
  }
}
