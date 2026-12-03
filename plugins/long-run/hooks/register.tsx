import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'
import type { Run, Scope, Snapshot, View, Worker } from '../types'
import { COLOR, LABEL, LIVE, STILL, age, isDone, order, parsePlan, parseSessions, projectFolder, sessionFor, stateOf, workerFrom } from './runs'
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
// Whether a person can see this session; a headless one checks only when asked.
let isInteractive = false
// What `claude agents` last listed, kept for a check where it fails.
let lastSessions: Session[] | undefined
// Worker records that said they finished, by path, with the time they were written: a worker
// resumed under the same id rewrites its record, and is read again.
const doneRecords = new Map<string, number>()
// Antigravity process files whose process had ended, with their time: not checked again until rewritten.
const endedPids = new Map<string, number>()
// When `claude agents` last answered, to tell a run that started and ended between two checks.
let lastKnownAt: number | undefined
// Plans read so far, kept until the file changes.
const plans = new Map<string, { mtimeMs: number; size: number; plan: Plan }>()
// Each run's state at the last check, by its plan's path, to tell the person when it changes.
const seen = new Map<string, { state: Run['state']; name: string; project: string; runtime: Run['runtime'] }>()
// Each session's transcript folder, found once; a miss is looked for again after a minute.
const sessionDirs = new Map<string, string>()
const sessionDirMisses = new Map<string, number>()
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
  // A read that fails is tried again at the next check.
  const text = await $.fs.read(path).catch(() => undefined)
  if (text === undefined) return parsePlan('')
  const plan = parsePlan(text)
  plans.set(path, { mtimeMs, size, plan })
  return plan
}

// The workers a Claude Code run has going: its subagents whose record doesn't say they finished.
// Where Claude Code keeps a session's transcripts. The folder is named after the project's path,
// except where the path is long (cut, with a hash) or the host names it: then it is looked for.
async function sessionDir($: EngineInterface, session: Session, now: number): Promise<string | undefined> {
  const id = session.sessionId
  if (id === undefined || configDir === '') return undefined
  const kept = sessionDirs.get(id)
  if (kept !== undefined) return kept
  const projects = `${configDir}/projects`
  const guess = `${projects}/${projectFolder(session.cwd ?? cwd)}/${id}`
  let found = (await $.fs.exists(guess).catch(() => false)) ? guess : undefined
  // The search through every project folder waits a minute after a miss; the guess above doesn't.
  if (found === undefined && now - (sessionDirMisses.get(id) ?? -Infinity) >= 60_000) {
    for (const folder of (await $.fs.list(projects).catch(() => [])).filter(entry => entry.kind === 'dir')) {
      const path = `${projects}/${folder.name}/${id}`
      if (await $.fs.exists(path).catch(() => false)) {
        found = path
        break
      }
    }
  }
  if (found === undefined) sessionDirMisses.set(id, now)
  else sessionDirs.set(id, found)
  return found
}

async function workersOf($: EngineInterface, session: Session, now: number): Promise<Worker[]> {
  const home = await sessionDir($, session, now)
  if (home === undefined) return []
  const dir = `${home}/subagents`
  const entries = await $.fs.list(dir).catch(() => [])
  const logs = new Map(entries.filter(entry => entry.name.endsWith('.jsonl')).map(entry => [entry.name, entry.mtimeMs]))
  // Every record not known to be done whose worker moved lately; there is no cap that could hide a live one.
  const records = entries
    .filter(entry => entry.kind === 'file' && entry.name.endsWith('.meta.json'))
    .map(entry => ({ entry, path: `${dir}/${entry.name}`, logMtime: logs.get(entry.name.replace(/\.meta\.json$/, '.jsonl')) ?? 0 }))
    .filter(one => doneRecords.get(one.path) !== one.entry.mtimeMs && now - Math.max(one.entry.mtimeMs, one.logMtime) <= STILL)
  const found = await Promise.all(
    records.map(async one => {
      const meta = await $.fs.read(one.path).catch(() => undefined)
      if (meta === undefined) return undefined
      if (isDone(meta)) doneRecords.set(one.path, one.entry.mtimeMs)
      return workerFrom(meta, one.entry.mtimeMs, one.logMtime, now)
    }),
  )
  return found.filter((worker): worker is Worker => worker !== undefined).sort((a, b) => b.activeAt - a.activeAt)
}

// Whether a command line is this run's agy: launch.py passes agy the plan's absolute path, so a
// process id the system gave out again, to agy or anything else, doesn't pass. An exited process
// whose parent hasn't reaped it has an empty command line, and doesn't pass either.
function isRunOf(command: string, plans: readonly string[]) {
  return /(^|[\/\0\s])agy([\0\s]|$)/.test(command) && plans.some(plan => command.includes(plan))
}

async function isAlive($: EngineInterface, pid: number, plan: string): Promise<boolean> {
  // launch.py resolves the plan's path, links and all.
  const real = (await $.fs.stat(plan, { resolve: true }).catch(() => undefined))?.realPath
  const plans = real === undefined || real === plan ? [plan] : [plan, real]
  if (await $.fs.exists('/proc/self').catch(() => false)) {
    const command = await $.fs.read(`/proc/${pid}/cmdline`).catch(() => '')
    return isRunOf(command, plans)
  }
  const ran = await $.process.run(['ps', '-p', String(pid), '-o', 'command=']).catch(() => undefined)
  return ran !== undefined && ran.exitCode === 0 && isRunOf(ran.stdout, plans)
}

// A run to look at: its plan, and the Antigravity process file beside it.
type Candidate = { name: string; project: string; path: string; mtimeMs: number; size: number; pidFile?: { mtimeMs: number } }

// A plan's name as launch.py makes it: one file name, never a path out of .long-run/.
const isPlanName = (name: string) => /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(name) && !name.includes('..')

type Scan = { runs: Run[]; isKnown: boolean; checkedAt: number }

async function scan($: EngineInterface): Promise<Scan> {
  // /cd, a host's directory change or a worktree move change the folder after the session started.
  cwd = await $.session.root().catch(() => cwd)
  const now = await $.clock.now()
  const dir = `${cwd}/.long-run`
  const files = (await $.fs.list(dir).catch(() => [])).filter(file => file.kind === 'file')
  const fresh = await sessions($)
  if (fresh !== undefined) {
    lastSessions = fresh
    if (ownSession !== '') {
      const own = fresh.find(one => one.sessionId === ownSession)
      isRunSession = own?.kind === 'background' && (own.name ?? '').startsWith('long-run-')
    }
  }
  const listed = fresh ?? lastSessions
  const runSessions = (listed ?? []).filter(
    one => one.kind === 'background' && (one.name ?? '').startsWith('long-run-') && one.cwd !== undefined,
  )

  // Every run, by its plan's path: this folder's plans, whether or not they run, and every
  // folder's runs that `claude agents` lists, whether or not their plan is still there.
  const candidates = new Map<string, Candidate>()
  for (const file of files.filter(one => one.name.endsWith('.md'))) {
    const name = file.name.slice(0, -3)
    const pidFile = files.find(one => one.name === `${name}.pid`)
    const path = `${dir}/${file.name}`
    candidates.set(path, { name, project: cwd, path, mtimeMs: file.mtimeMs, size: file.size, ...(pidFile === undefined ? {} : { pidFile }) })
  }
  for (const one of runSessions) {
    const project = one.cwd ?? cwd
    const name = (one.name ?? '').slice('long-run-'.length)
    if (!isPlanName(name)) continue
    const path = `${project}/.long-run/${name}.md`
    if (candidates.has(path)) continue
    const stat = await $.fs.stat(path).catch(() => undefined)
    candidates.set(path, { name, project, path, mtimeMs: stat?.mtimeMs ?? one.startedAt ?? now, size: stat?.size ?? -1 })
  }

  const runs = await Promise.all(
    [...candidates.values()].map(async (found): Promise<Run> => {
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
      const session = sessionFor(found.name, runSessions.filter(one => one.cwd === found.project))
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
      if (found.pidFile === undefined && listed === undefined) return { ...run, state: 'unknown' }
      if (found.pidFile !== undefined) {
        const pidPath = `${dir}/${found.name}.pid`
        if (endedPids.get(pidPath) === found.pidFile.mtimeMs) return { ...run, runtime: 'antigravity' }
        const pid = Number.parseInt((await $.fs.read(pidPath).catch(() => '')).trim(), 10)
        if (Number.isInteger(pid) && pid > 0) {
          const alive = await isAlive($, pid, found.path)
          if (!alive) endedPids.set(pidPath, found.pidFile.mtimeMs)
          // launch.py writes the file as it starts the process.
          return { ...run, runtime: 'antigravity', pid, state: alive ? 'working' : 'ended', startedAt: found.pidFile.mtimeMs }
        }
        return { ...run, runtime: 'antigravity' }
      }
      return run
    }),
  )
  return { runs, isKnown: fresh !== undefined, checkedAt: now }
}

// What either scope shows, so a switch needs no new check.
function snapshotOf(found: Scan): Snapshot {
  const all = order(found.runs)
  const here = order(found.runs.filter(run => run.project === cwd))
  const kept = [...all.shown, ...here.shown.filter(run => !all.shown.includes(run))]
  const checked: Snapshot = { runs: kept, older: { all: all.older, here: here.older }, checkedAt: found.checkedAt }
  return found.isKnown
    ? checked
    : { ...checked, note: `\`claude agents --json\` failed, so Claude Code runs show what it last listed.` }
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

function toldStop($: EngineInterface, name: string, state: Run['state'], last: string | undefined) {
  const text = `${name} ${state === 'ended' ? 'ended' : LABEL[state]}${last === undefined ? '.' : `: ${last}`}`
  $.ui.toast(text, { timeoutMs: 15_000 })
  void $.ui.notify(text, { title: 'long-run' }).catch(() => undefined)
}

// Tells the person when a run starts, needs them or stops. The first check after a start or a
// reload only records what it finds, and opens the pane when a run is going. Every run's state is
// recorded, the ones the scope hides too. Where `claude agents` failed, only Antigravity runs,
// whose process is checked apart from it, change.
function announce($: EngineInterface, found: Scan) {
  const shows = (run: { project: string }) => scopeNow === 'all' || run.project === cwd
  const counts = (run: Run) => found.isKnown || run.runtime === 'antigravity'
  if (!isPrimed) {
    if (!found.isKnown) return
    for (const run of found.runs) seen.set(run.plan, { state: run.state, name: run.name, project: run.project, runtime: run.runtime })
    isPrimed = true
    lastKnownAt = found.checkedAt
    if (!isRunSession && found.runs.some(run => shows(run) && LIVE.has(run.state))) void openPane($).catch(() => undefined)
    return
  }
  const present = new Set<string>()
  for (const run of found.runs) {
    present.add(run.plan)
    if (!counts(run)) continue
    const before = seen.get(run.plan)?.state
    seen.set(run.plan, { state: run.state, name: run.name, project: run.project, runtime: run.runtime })
    if (before === run.state || isRunSession || !shows(run)) continue
    const wasLive = before !== undefined && LIVE.has(before)
    // A run first seen already over, that started after the last check, ran entirely between two.
    const ranBetween = before === undefined && lastKnownAt !== undefined && (run.startedAt ?? 0) > lastKnownAt
    if (LIVE.has(run.state) && !wasLive) void openPane($).catch(() => undefined)
    if (run.state === 'working' && !wasLive) {
      $.ui.toast(`${run.name} started.`)
    } else if (run.state === 'blocked') {
      const how = run.id === undefined ? '' : ` Open it with claude attach ${run.id}.`
      const text = `${run.name} needs you${run.detail === undefined ? '' : `: ${run.detail}`}.${how}`
      $.ui.toast(text, { timeoutMs: 15_000 })
      void $.ui.notify(text, { title: 'long-run' }).catch(() => undefined)
    } else if ((wasLive || ranBetween) && !LIVE.has(run.state)) {
      toldStop($, run.name, run.state, lastEntry(run))
    }
  }
  // A Claude Code run that `claude agents` no longer lists, such as one `claude rm` removed, has
  // ended. An Antigravity run is found only in the session's folder, so after /cd it is out of sight,
  // not over.
  if (!found.isKnown) return
  lastKnownAt = found.checkedAt
  for (const [plan, was] of seen) {
    if (present.has(plan)) continue
    seen.delete(plan)
    if (was.runtime === 'claude' && LIVE.has(was.state) && !isRunSession && shows(was)) toldStop($, was.name, 'ended', undefined)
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
  const scanned = await scan($)
  announce($, scanned)
  const found = snapshotOf(scanned)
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
    isInteractive = e.isInteractive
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
    // A headless session (`claude -p`, the SDK) has nobody to show the pane to: it checks only for /long-run.
    if (isInteractive) {
      timer = $.clock.every(EVERY_MS, () => void refresh($).catch(() => undefined))
      void refresh($).catch(() => undefined)
    }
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
    const unknown = listed.filter(run => run.state === 'unknown').length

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
      unknown > 0 ? `${unknown} unknown` : undefined,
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
              <Button key={`run:${one.plan}`} plain {...(i === 0 ? { autoFocus: true as const } : {})} onPress={go({ kind: 'run', plan: one.plan })}>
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
