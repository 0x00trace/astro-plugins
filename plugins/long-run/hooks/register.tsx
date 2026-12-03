import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'
import type { Run, Scope, Snapshot, View, Worker } from '../types'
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
const EMPTY: Snapshot = { runs: [], older: { all: 0, here: 0 }, checkedAt: 0 }

// Change a tag when its type changes: a value an earlier version stored outlives a reload.
const snapshot = atom({ plugin: 'long-run', key: 'snapshot' } as const, EMPTY, { shape: 'snapshot-3' })
const view = atom({ plugin: 'long-run', key: 'view' } as const, LIST, { shape: 'view-2' })
const scope = atom({ plugin: 'long-run', key: 'scope' } as const, 'all' as Scope, { shape: 'scope-1' })

// The session's folder and Claude Code's configuration folder, as session.start found them.
let cwd = ''
let configDir = ''
let ownSession = ''
// The scope in force, as the store keeps it, for the checks that run outside a drawing.
let scopeNow: Scope = 'all'
// Plans read so far, kept until the file changes.
const plans = new Map<string, { mtimeMs: number; size: number; plan: Plan }>()
// Each run's state at the last check, by its plan's path, to tell the person when it changes.
const seen = new Map<string, Run['state']>()
let isPrimed = false
let scanning: Promise<void> | undefined
let isRunSession = false
let timer: { cancel: () => void } | undefined
let written = { key: '', at: 0 }

async function sessions($: EngineInterface): Promise<Session[] | undefined> {
  const ran = await $.process
    .run(['claude', 'agents', '--json', '--all'], { timeoutMs: 15_000 })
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

// A run to look at: its plan, and the sessions that may be its own.
type Candidate = { name: string; project: string; path: string; mtimeMs: number; size: number; hasPid: boolean; sessions: Session[] }

function isUnder(path: string | undefined, folder: string) {
  return path !== undefined && (path === folder || path.startsWith(`${folder}/`))
}

async function scan($: EngineInterface): Promise<Snapshot> {
  const now = await $.clock.now()
  const dir = `${cwd}/.long-run`
  const files = (await $.fs.list(dir).catch(() => [])).filter(file => file.kind === 'file')
  const names = new Set(files.map(file => file.name))
  const listed = await sessions($)
  if (listed !== undefined && ownSession !== '') {
    const own = listed.find(one => one.sessionId === ownSession)
    isRunSession = own?.kind === 'background' && (own.name ?? '').startsWith('long-run-')
  }
  const runSessions = (listed ?? []).filter(one => one.kind === 'background' && (one.name ?? '').startsWith('long-run-'))

  // This folder's plans, whether or not their run is going.
  const mine = runSessions.filter(one => one.cwd === undefined || isUnder(one.cwd, cwd))
  const candidates: Candidate[] = files
    .filter(file => file.name.endsWith('.md'))
    .map(file => {
      const name = file.name.slice(0, -3)
      return { name, project: cwd, path: `${dir}/${file.name}`, mtimeMs: file.mtimeMs, size: file.size, hasPid: names.has(`${name}.pid`), sessions: mine }
    })

  // Runs that other folders started, as `claude agents` lists them.
  const elsewhere = new Map<string, { name: string; project: string }>()
  for (const one of runSessions) {
    if (one.cwd === undefined || isUnder(one.cwd, cwd)) continue
    const name = (one.name ?? '').slice('long-run-'.length)
    elsewhere.set(`${one.cwd}/.long-run/${name}.md`, { name, project: one.cwd })
  }
  for (const [path, { name, project }] of elsewhere) {
    const stat = await $.fs.stat(path).catch(() => undefined)
    const sessionsThere = runSessions.filter(one => one.cwd === project)
    const started = sessionFor(name, sessionsThere)?.startedAt ?? now
    candidates.push({ name, project, path, mtimeMs: stat?.mtimeMs ?? started, size: stat?.size ?? -1, hasPid: false, sessions: sessionsThere })
  }

  const runs = await Promise.all(
    candidates.map(async (found): Promise<Run> => {
      const plan = found.size < 0 ? parsePlan('') : await planOf($, found.path, found.mtimeMs, found.size)
      const run: Run = {
        name: found.name,
        project: found.project,
        runtime: 'claude',
        state: 'ended',
        updatedAt: found.mtimeMs,
        plan: found.path,
        goal: plan.goal,
        steps: plan.steps,
        journal: plan.journal.slice(-JOURNAL_KEPT),
        workers: [],
        ...(found.size < 0 ? { isPlanMissing: true as const } : {}),
      }
      const session = sessionFor(found.name, found.sessions)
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
      if (found.hasPid) {
        const pid = Number.parseInt((await $.fs.read(`${dir}/${found.name}.pid`).catch(() => '')).trim(), 10)
        if (Number.isInteger(pid) && pid > 0) {
          const alive = await isAlive($, pid)
          return { ...run, runtime: 'antigravity', pid, state: alive ? 'working' : 'ended' }
        }
        return { ...run, runtime: 'antigravity' }
      }
      return run
    }),
  )
  // What either scope shows, so a switch needs no new check.
  const all = order(runs)
  const here = order(runs.filter(run => run.project === cwd))
  const kept = [...all.shown, ...here.shown.filter(run => !all.shown.includes(run))]
  const checked: Snapshot = { runs: kept, older: { all: all.older, here: here.older }, checkedAt: now }
  return listed === undefined
    ? { ...checked, note: `\`claude agents --json\` failed, so Claude Code runs may show as not running.` }
    : checked
}

function inScope(runs: readonly Run[], which: Scope) {
  return which === 'all' ? [...runs] : runs.filter(run => run.project === cwd)
}

async function setScope($: EngineInterface, which: Scope) {
  scopeNow = which
  await update($, scope, () => which)
  await $.store.set('scope', which).catch(() => undefined)
}

async function openPane($: EngineInterface) {
  return $.ui.open({ id: PANE, title: TITLE })
}

function lastEntry(run: Run) {
  return run.journal[run.journal.length - 1]
}

// Tells the person when a run starts, needs them or stops. The first check after a start or a
// reload only records what it finds, and opens the pane when a run is going.
function announce($: EngineInterface, found: readonly Run[]) {
  const runs = inScope(found, scopeNow)
  if (!isPrimed) {
    for (const run of runs) seen.set(run.plan, run.state)
    isPrimed = true
    if (!isRunSession && runs.some(run => LIVE.has(run.state))) void openPane($).catch(() => undefined)
    return
  }
  for (const run of runs) {
    const before = seen.get(run.plan)
    seen.set(run.plan, run.state)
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

// The folder's last name, for a run another folder started.
function elsewhereLabel(run: Run) {
  return run.project === cwd ? undefined : `in ${run.project.split('/').filter(Boolean).pop() ?? run.project}`
}

function facts(snap: Snapshot, run: Run) {
  const running = LIVE.has(run.state) ? since(snap, run.startedAt) : undefined
  return [
    elsewhereLabel(run),
    running === undefined ? undefined : `for ${running}`,
    run.steps === 1 ? '1 step' : `${run.steps} steps`,
    run.isPlanMissing ? 'no plan' : `plan updated ${since(snap, run.updatedAt)} ago`,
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
    const stored = await $.store.get('scope').catch(() => undefined)
    scopeNow = stored === 'here' ? 'here' : 'all'
    await update($, scope, () => scopeNow)
    await $.command.register({
      name: COMMAND,
      description: 'Show the long runs, their workers and their journals in a pane: of every folder, or with "here" of this one',
      argumentHint: 'all | here',
    })
    timer = $.clock.every(EVERY_MS, () => void refresh($).catch(() => undefined))
    void refresh($).catch(() => undefined)
    return started
  })

  on('command.run', { command: COMMAND }, async ($, e) => {
    const asked = e.args.trim().toLowerCase()
    if (asked === 'all' || asked === 'here') await setScope($, asked)
    await update($, view, () => LIST)
    await refresh($)
    const opened = await openPane($)
    return { text: opened.isPlaced ? 'Opened the long runs pane.' : `The long runs pane is waiting to open: ${opened.reason}` }
  }).catch(() => ({ text: "The long runs pane couldn't open." }))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const snap = await read($, snapshot)
    const shown = await read($, view)
    const which = await read($, scope)
    const go = (to: View) => () => void update($, view, () => to)
    const listed = order(inScope(snap.runs, which)).shown
    const live = listed.filter(run => LIVE.has(run.state))
    const blocked = live.filter(run => run.state === 'blocked').length

    const run = shown.kind === 'run' ? snap.runs.find(one => one.plan === shown.plan) : undefined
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
          {listed.length === 0 && <Text dimColor>No long runs.</Text>}
          {listed.map(one => (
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
    const older = snap.older[which]
    const toggle = () => void setScope($, which === 'all' ? 'here' : 'all')

    return (
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="row" gap={1}>
          <Button key="scope" hotkey="s" onPress={toggle}>
            {which === 'all' ? 'All folders' : 'This folder'}
          </Button>
          <Text dimColor>{summary.length === 0 ? 'No run is going.' : summary.join(' · ')}</Text>
        </Box>
        {snap.note !== undefined && <Text color="warning">{snap.note}</Text>}
        {listed.length === 0 && snap.checkedAt !== 0 && (
          <Text dimColor>
            {which === 'all' ? 'No long runs here, and none going elsewhere.' : 'No long runs in this folder.'} Start one with /long-run:start.
          </Text>
        )}
        {listed.map((one, i) => {
          const last = lastEntry(one)
          return (
            <Box flexDirection="column">
              <Button key={`run:${one.name}`} plain {...(i === 0 ? { autoFocus: true as const } : {})} onPress={go({ kind: 'run', plan: one.plan })}>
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
        {older > 0 && <Text dimColor>{older} older {older === 1 ? 'run' : 'runs'} not shown.</Text>}
      </Box>
    )
  })
}
