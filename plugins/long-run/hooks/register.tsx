import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'
import type { Run, Snapshot, View, Worker } from '../types'
import { COLOR, LABEL, LIVE, age, order, parsePlan, parseSessions, projectFolder, sessionFor, stateOf, workerFrom } from './runs'
import type { Plan, Session } from './runs'

const PANE = 'long-run'
const COMMAND = 'long-run'
const TITLE = 'Long runs'
const EVERY_MS = 5_000
// A snapshot whose runs haven't changed is still written this often, so the ages shown move on.
const REWRITE_MS = 30_000
const JOURNAL_KEPT = 12

const LIST: View = { kind: 'list' }
const EMPTY: Snapshot = { runs: [], older: 0, checkedAt: 0 }

// Change a tag when its type changes: a value an earlier version stored outlives a reload.
const snapshot = atom({ plugin: 'long-run', key: 'snapshot' } as const, EMPTY, { shape: 'snapshot-1' })
const view = atom({ plugin: 'long-run', key: 'view' } as const, LIST, { shape: 'view-1' })

// The session's folder and Claude Code's configuration folder, as session.start found them.
let cwd = ''
let configDir = ''
let ownSession = ''
// Plans read so far, kept until the file changes.
const plans = new Map<string, { mtimeMs: number; size: number; plan: Plan }>()
// Each run's state at the last check, to tell the person when it changes.
const seen = new Map<string, Run['state']>()
let isPrimed = false
let scanning: Promise<void> | undefined
let isRunSession = false
let timer: { cancel: () => void } | undefined
let written = { key: '', at: 0 }

async function sessions($: EngineInterface): Promise<Session[] | undefined> {
  const ran = await $.process
    .run(['claude', 'agents', '--json', '--all', '--cwd', cwd], { timeoutMs: 15_000 })
    .catch(() => undefined)
  return ran !== undefined && ran.exitCode === 0 ? parseSessions(ran.stdout) : undefined
}

async function planOf($: EngineInterface, path: string, mtimeMs: number, size: number): Promise<Plan> {
  const kept = plans.get(path)
  if (kept !== undefined && kept.mtimeMs === mtimeMs && kept.size === size) return kept.plan
  const text = await $.fs.read(path).catch(() => '')
  const plan = parsePlan(text)
  plans.set(path, { mtimeMs, size, plan })
  return plan
}

// The workers a Claude Code run has going: its subagents whose record doesn't say they finished.
async function workersOf($: EngineInterface, session: Session, now: number): Promise<Worker[]> {
  if (session.sessionId === undefined || configDir === '') return []
  const dir = `${configDir}/projects/${projectFolder(session.cwd ?? cwd)}/${session.sessionId}/subagents`
  const entries = await $.fs.list(dir).catch(() => [])
  const records = entries
    .filter(entry => entry.kind === 'file' && entry.name.endsWith('.meta.json'))
    .sort((a, b) => b.mtimeMs - a.mtimeMs)
    .slice(0, 8)
  const found = await Promise.all(
    records.map(async record => {
      const meta = await $.fs.read(`${dir}/${record.name}`).catch(() => '')
      const log = entries.find(entry => entry.name === record.name.replace(/\.meta\.json$/, '.jsonl'))
      return workerFrom(meta, record.mtimeMs, log?.mtimeMs ?? 0, now)
    }),
  )
  return found.filter((worker): worker is Worker => worker !== undefined)
}

async function isAlive($: EngineInterface, pid: number): Promise<boolean> {
  if (await $.fs.exists('/proc/self').catch(() => false)) return $.fs.exists(`/proc/${pid}`).catch(() => false)
  const ran = await $.process.run(['kill', '-0', String(pid)]).catch(() => undefined)
  return ran?.exitCode === 0
}

async function scan($: EngineInterface): Promise<Snapshot> {
  const now = await $.clock.now()
  const dir = `${cwd}/.long-run`
  const files = (await $.fs.list(dir).catch(() => [])).filter(file => file.kind === 'file')
  const planFiles = files.filter(file => file.name.endsWith('.md'))
  if (planFiles.length === 0) return { ...EMPTY, checkedAt: now }
  const listed = await sessions($)
  if (listed !== undefined && ownSession !== '') {
    const own = listed.find(one => one.sessionId === ownSession)
    isRunSession = own?.kind === 'background' && (own.name ?? '').startsWith('long-run-')
  }
  const names = new Set(files.map(file => file.name))
  const runs = await Promise.all(
    planFiles.map(async (file): Promise<Run> => {
      const name = file.name.slice(0, -3)
      const path = `${dir}/${file.name}`
      const plan = await planOf($, path, file.mtimeMs, file.size)
      const run: Run = {
        name,
        runtime: 'claude',
        state: 'ended',
        updatedAt: file.mtimeMs,
        plan: path,
        goal: plan.goal,
        steps: plan.steps,
        journal: plan.journal.slice(-JOURNAL_KEPT),
        workers: [],
      }
      const session = sessionFor(name, listed ?? [])
      if (session !== undefined) {
        const { state, detail } = stateOf(session)
        const workers = LIVE.has(state) ? await workersOf($, session, now) : []
        return {
          ...run,
          state,
          workers,
          ...(detail === undefined ? {} : { detail }),
          ...(session.id === undefined ? {} : { id: session.id }),
          ...(session.startedAt === undefined ? {} : { startedAt: session.startedAt }),
        }
      }
      if (names.has(`${name}.pid`)) {
        const pid = Number.parseInt((await $.fs.read(`${dir}/${name}.pid`).catch(() => '')).trim(), 10)
        if (Number.isInteger(pid) && pid > 0) {
          const alive = await isAlive($, pid)
          return { ...run, runtime: 'antigravity', pid, state: alive ? 'working' : 'ended' }
        }
        return { ...run, runtime: 'antigravity' }
      }
      return run
    }),
  )
  const { shown, older } = order(runs)
  const checked: Snapshot = { runs: shown, older, checkedAt: now }
  return listed === undefined
    ? { ...checked, note: `\`claude agents --json\` failed, so Claude Code runs may show as not running.` }
    : checked
}

async function openPane($: EngineInterface) {
  return $.ui.open({ id: PANE, title: TITLE })
}

function lastEntry(run: Run) {
  return run.journal[run.journal.length - 1]
}

// Tells the person when a run starts, needs them or stops. The first check after a start or a
// reload only records what it finds, and opens the pane when a run is going.
function announce($: EngineInterface, runs: readonly Run[]) {
  if (!isPrimed) {
    for (const run of runs) seen.set(run.name, run.state)
    isPrimed = true
    if (!isRunSession && runs.some(run => LIVE.has(run.state))) void openPane($).catch(() => undefined)
    return
  }
  for (const run of runs) {
    const before = seen.get(run.name)
    seen.set(run.name, run.state)
    if (before === run.state || isRunSession) continue
    const wasLive = before !== undefined && LIVE.has(before)
    if (run.state === 'working' && !wasLive) {
      void openPane($).catch(() => undefined)
      $.ui.toast(`${run.name} started.`)
    } else if (run.state === 'blocked') {
      const how = run.id === undefined ? '' : ` Open it with claude attach ${run.id}.`
      const text = `${run.name} needs you${run.detail === undefined ? '' : `: ${run.detail}`}.${how}`
      $.ui.toast(text, { timeoutMs: 15_000 })
      void $.ui.notify(text, { title: 'long-run' }).catch(() => undefined)
    } else if (wasLive && !LIVE.has(run.state)) {
      const last = lastEntry(run)
      const text = `${run.name} ${run.state === 'ended' ? 'ended' : LABEL[run.state]}${last === undefined ? '.' : `: ${last}`}`
      $.ui.toast(text, { timeoutMs: 15_000 })
      void $.ui.notify(text, { title: 'long-run' }).catch(() => undefined)
    }
  }
}

// One check at a time: a caller that comes while one runs waits for it.
function refresh($: EngineInterface): Promise<void> {
  scanning ??= check($).finally(() => {
    scanning = undefined
  })
  return scanning
}

async function check($: EngineInterface) {
  const found = await scan($)
  announce($, found.runs)
  if (isRunSession) {
    // This session is a run itself: the session that started it watches it.
    timer?.cancel()
    timer = undefined
  }
  const key = JSON.stringify({ runs: found.runs, older: found.older, note: found.note })
  if (key !== written.key || found.checkedAt - written.at >= REWRITE_MS) {
    written = { key, at: found.checkedAt }
    await update($, snapshot, () => found)
  }
}

function since(snap: Snapshot, at: number | undefined) {
  return at === undefined ? undefined : age(snap.checkedAt - at)
}

function facts(snap: Snapshot, run: Run) {
  const running = LIVE.has(run.state) ? since(snap, run.startedAt) : undefined
  return [
    running === undefined ? undefined : `for ${running}`,
    run.steps === 1 ? '1 step' : `${run.steps} steps`,
    `plan updated ${since(snap, run.updatedAt)} ago`,
  ]
    .filter(Boolean)
    .join(' · ')
}

function workerLine(snap: Snapshot, worker: Worker) {
  return [worker.model, since(snap, worker.startedAt), `active ${since(snap, worker.activeAt)} ago`].filter(Boolean).join(' · ')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    cwd = e.cwd
    const [config, home, env] = await Promise.all([
      $.env.get('CLAUDE_CONFIG_DIR'),
      $.env.get('HOME'),
      $.process.hookEnv().catch(() => ({}) as Record<string, string>),
    ])
    configDir = config ?? (home === undefined ? '' : `${home}/.claude`)
    ownSession = env.CLAUDE_CODE_SESSION_ID ?? ''
    await $.command.register({
      name: COMMAND,
      description: "Show this project's long runs, their workers and their journals in a pane",
    })
    timer = $.clock.every(EVERY_MS, () => void refresh($).catch(() => undefined))
    void refresh($).catch(() => undefined)
    return started
  })

  on('command.run', { command: COMMAND }, async $ => {
    await update($, view, () => LIST)
    await refresh($)
    const opened = await openPane($)
    return { text: opened.isPlaced ? 'Opened the long runs pane.' : `The long runs pane is waiting to open: ${opened.reason}` }
  }).catch(() => ({ text: "The long runs pane couldn't open." }))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const snap = await read($, snapshot)
    const shown = await read($, view)
    const go = (to: View) => () => void update($, view, () => to)
    const live = snap.runs.filter(run => LIVE.has(run.state))
    const blocked = live.filter(run => run.state === 'blocked').length

    const run = shown.kind === 'run' ? snap.runs.find(one => one.name === shown.name) : undefined
    if (run !== undefined) {
      return (
        <Box flexDirection="column" gap={1}>
          <Box flexDirection="row" gap={1}>
            <Button key="back" hotkey="b" autoFocus onPress={go(LIST)}>
              Back
            </Button>
            <Text weight="semibold">{run.name}</Text>
          </Box>
          <Box flexDirection="column">
            <Text>
              <Text color={COLOR[run.state]}>{LABEL[run.state]}</Text>
              {run.detail === undefined ? '' : `: ${run.detail}`}
            </Text>
            <Text dimColor>{facts(snap, run)}</Text>
            {run.id !== undefined && (
              <Text dimColor>
                Open it: claude attach {run.id} · its tokens: /long-run:usage {run.id}
              </Text>
            )}
            {run.pid !== undefined && (
              <Text dimColor>
                pid {run.pid} · log .long-run/{run.name}.log
              </Text>
            )}
          </Box>
          {run.workers.length > 0 && (
            <Box flexDirection="column">
              <Text weight="semibold">Workers now</Text>
              {run.workers.map(worker => (
                <Text>
                  {worker.description} <Text dimColor>· {workerLine(snap, worker)}</Text>
                </Text>
              ))}
            </Box>
          )}
          <Box flexDirection="column">
            <Text weight="semibold">
              Journal <Text dimColor>· {run.steps === 1 ? '1 step' : `${run.steps} steps`}, the last {run.journal.length} entries, newest first</Text>
            </Text>
            {run.journal.length === 0 && <Text dimColor>Nothing yet.</Text>}
            {[...run.journal].reverse().map(entry => (
              <Text>- {entry}</Text>
            ))}
          </Box>
          <Box flexDirection="column">
            <Text weight="semibold">Goal</Text>
            <Text>{run.goal === '' ? '(the plan has no goal)' : run.goal}</Text>
          </Box>
          <Text dimColor>{run.plan}</Text>
        </Box>
      )
    }

    if (e.props.placement === 'widget') {
      return (
        <Box flexDirection="column">
          {snap.runs.length === 0 && <Text dimColor>No long runs.</Text>}
          {snap.runs.map(one => (
            <Text wrap="truncate-end">
              {one.name} <Text color={COLOR[one.state]}>{LABEL[one.state]}</Text>
            </Text>
          ))}
        </Box>
      )
    }

    const summary = [
      live.length - blocked > 0 ? `${live.length - blocked} working` : undefined,
      blocked > 0 ? `${blocked} ${blocked === 1 ? 'needs' : 'need'} you` : undefined,
      snap.checkedAt === 0 ? 'checking…' : undefined,
    ].filter(Boolean)

    return (
      <Box flexDirection="column" gap={1}>
        <Text dimColor>{summary.length === 0 ? 'No run is going.' : summary.join(' · ')}</Text>
        {snap.note !== undefined && <Text color="warning">{snap.note}</Text>}
        {snap.runs.length === 0 && snap.checkedAt !== 0 && (
          <Text dimColor>No long runs in this project. Start one with /long-run:start.</Text>
        )}
        {snap.runs.map((one, i) => {
          const last = lastEntry(one)
          return (
            <Box flexDirection="column">
              <Button key={`run:${one.name}`} plain {...(i === 0 ? { autoFocus: true as const } : {})} onPress={go({ kind: 'run', name: one.name })}>
                {one.name} <Text color={COLOR[one.state]}>{LABEL[one.state]}</Text>
              </Button>
              <Text dimColor wrap="truncate-end">
                {facts(snap, one)}
              </Text>
              {one.detail !== undefined && (
                <Text color={COLOR[one.state]} wrap="truncate-end">
                  {one.detail}
                </Text>
              )}
              {one.workers.slice(0, 3).map(worker => (
                <Text wrap="truncate-end">
                  ▸ {worker.description} <Text dimColor>· {workerLine(snap, worker)}</Text>
                </Text>
              ))}
              {last !== undefined && (
                <Text dimColor wrap="truncate-end">
                  {last}
                </Text>
              )}
            </Box>
          )
        })}
        {snap.older > 0 && <Text dimColor>{snap.older} older {snap.older === 1 ? 'run' : 'runs'} in .long-run/ not shown.</Text>}
      </Box>
    )
  })
}
