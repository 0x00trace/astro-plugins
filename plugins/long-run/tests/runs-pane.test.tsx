import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'
import { age, order, parsePlan, sessionFor, stateOf, workerFrom } from '../hooks/runs'
import type { Run } from '../types'

const NOW = Date.UTC(2026, 11, 3, 15, 0, 0)
const MIN = 60_000
const SID = '62d97060-b5aa-46d4-9807-5ed4e9ee2dbd'
const SUBAGENTS = `/home/u/.claude/projects/-p/${SID}/subagents`

const PLAN = `# Goal

\`npm test\` passes in the parser, or .long-run/fix-parser-1a2b3c4d.md records that a limit was reached or that only the user can remove what blocks the work

## Limits

none

## Ask the user before

nothing beyond the repository's rules

## Journal

- 2026-12-03T09:00 started, session ${SID}
- Step 1: read the failing tests — Haiku low — 3 fail in lexer.ts. Notes /tmp/s1.md
- Step 2: fix the lexer — Opus high — 1 left
`

// What /proc holds for the Antigravity run's process: agy, given the plan's absolute path.
const AGY_CMDLINE = 'agy\0--output-format\0stream-json\0-p\0/goal port it ... /p/.long-run/agy-run-12345678.md ...\0'

const PANE = {
  plugin: 'long-run',
  component: 'Pane',
  requestId: 'long-run',
  props: {
    title: 'Long runs',
    isFocused: false,
    bodyColumns: 80,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

type World = {
  // What `claude agents --json` lists.
  sessions: object[]
  // Whether `claude agents` fails, and how often it ran.
  agentsFail: boolean
  agentsCalls: number
  // Files whose read fails.
  unreadable: Set<string>
  files: Record<string, { text: string; mtimeMs: number }>
  // The session's project folder, as /cd may change it.
  root: string
  clock: ReturnType<typeof mock.clock>
  own?: string
  toasts: string[]
  notes: string[]
  opened: string[]
}

function world(on: On, sessions: object[], own = 'own-session'): World {
  const files: Record<string, { text: string; mtimeMs: number }> = {
    '/p/.long-run/fix-parser-1a2b3c4d.md': { text: PLAN, mtimeMs: NOW - 2 * MIN },
    '/p/.long-run/old-run-9f9f9f9f.md': { text: '# Goal\n\nold\n\n## Journal\n\n- Step 1: done it\n', mtimeMs: NOW - 3 * 24 * 60 * MIN },
    '/p/.long-run/agy-run-12345678.md': { text: '# Goal\n\nport it\n\n## Journal\n', mtimeMs: NOW - 5 * MIN },
    '/p/.long-run/agy-run-12345678.pid': { text: '4242\n', mtimeMs: NOW - 60 * MIN },
    '/q/.long-run/other-run-11111111.md': { text: '# Goal\n\nship it\n\n## Journal\n\n- Step 1: built it\n', mtimeMs: NOW - 7 * MIN },
    [`${SUBAGENTS}/agent-b.meta.json`]: {
      text: JSON.stringify({ agentType: 'long-run:worker', description: 'Step 3: fix the parser', model: 'opus' }),
      mtimeMs: NOW - 4 * MIN,
    },
    [`${SUBAGENTS}/agent-b.jsonl`]: { text: '', mtimeMs: NOW - 30_000 },
    [`${SUBAGENTS}/agent-a.meta.json`]: {
      text: JSON.stringify({ agentType: 'long-run:worker', description: 'Step 2: fix the lexer', finished: true }),
      mtimeMs: NOW - 20 * MIN,
    },
    '/proc/4242/cmdline': { text: AGY_CMDLINE, mtimeMs: NOW },
  }
  const clock = mock.clock(on, { now: NOW })
  const w: World = { sessions, own, toasts: [], notes: [], opened: [], agentsFail: false, agentsCalls: 0, unreadable: new Set(), files, root: '/p', clock }
  on('session.root', () => ({ value: w.root }))
  mock.store(on)
  on('env.get', (_, e) => ({ value: ({ HOME: '/home/u' } as Record<string, string>)[e.name] }))
  on('process.hookEnv', () => ({ value: { CLAUDE_CODE_SESSION_ID: w.own ?? '' } }))
  on('command.register', (_, e) => ({ value: { command: e.name } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', (_, e) => {
    w.opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  on('ui.toast', (_, e) => {
    w.toasts.push(e.text)
    return { value: undefined }
  })
  on('ui.notify', (_, e) => {
    w.notes.push(e.text)
    return { value: { isSent: true as const, channel: 'client' as const } }
  })
  on('process.run', (_, e) => {
    const ran = { stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
    if (e.argv[0] === 'claude') {
      w.agentsCalls += 1
      if (w.agentsFail) return { value: { ...ran, exitCode: 1, stdout: '' } }
      return { value: { ...ran, exitCode: 0, stdout: JSON.stringify(w.sessions) } }
    }
    return { value: { ...ran, exitCode: 1, stdout: '' } }
  })
  on('fs.exists', (_, e) => ({
    value: e.path === '/proc/self' || Object.keys(files).some(path => path === e.path || path.startsWith(`${e.path}/`)),
  }))
  on('fs.read', (_, e) => {
    if (w.unreadable.has(e.path)) throw new Error('EACCES')
    const found = files[e.path]
    if (found === undefined) throw new Error('ENOENT')
    return { value: found.text }
  })
  on('fs.stat', (_, e) => {
    const found = files[e.path]
    if (found === undefined) throw new Error(`stat ${e.path} failed: ENOENT`)
    return { value: { kind: 'file' as const, size: found.text.length, mtimeMs: found.mtimeMs, isLink: false, version: 1 } }
  })
  on('fs.list', (_, e) => {
    const folder = `${e.path}/`
    const inside = Object.entries(files).filter(([path]) => path.startsWith(folder) && !path.slice(folder.length).includes('/'))
    const dirs = new Set(
      Object.keys(files)
        .filter(path => path.startsWith(folder) && path.slice(folder.length).includes('/'))
        .map(path => path.slice(folder.length).split('/')[0] ?? ''),
    )
    return {
      value: [
        ...inside.map(([path, one]) => ({
          name: path.slice(folder.length),
          kind: 'file' as const,
          size: one.text.length,
          mtimeMs: one.mtimeMs,
          isLink: false,
        })),
        ...[...dirs].map(name => ({ name, kind: 'dir' as const, size: 0, mtimeMs: 0, isLink: false })),
      ],
    }
  })
  return w
}

const WORKING = {
  id: '62d97060',
  sessionId: SID,
  kind: 'background',
  cwd: '/p',
  pid: 99,
  name: 'long-run-fix-parser-1a2b3c4d',
  startedAt: NOW - 90 * MIN,
  status: 'busy',
  state: 'working',
}
const EARLIER = { ...WORKING, id: 'cfd9e739', sessionId: 'cfd9e739-x', pid: undefined, startedAt: NOW - 600 * MIN, state: 'stopped' }

// The person typing /long-run.
const OPEN = {
  command: 'long-run',
  args: '',
  origin: { kind: 'composer' as const },
  presentation: { isFullscreen: true, columns: 160 },
}

async function start($: Engine) {
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(OPEN)
}

test('the pane lists each run with its state, its worker and its last step, on every surface', async ($, on) => {
  const w = world(on, [EARLIER, WORKING])
  await start($)
  expect(w.opened).toContain('long-run')

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Text', text: /^2 working/ }))?.text).toBe('2 working')
    expect((await ui.find({ type: 'Button', text: /fix-parser/ }))?.text).toBe('fix-parser-1a2b3c4d working')
    expect((await ui.find({ type: 'Text', text: /^for 1h 30m/ }))?.text).toBe('for 1h 30m · 2 steps · plan updated 2m ago')
    expect((await ui.find({ type: 'Text', text: /Step 3/ }))?.text).toBe('▸ Step 3: fix the parser · opus · 4m · active 30s ago')
    expect(await ui.find({ type: 'Text', text: /Step 2: fix the lexer ·/ })).toBeUndefined()
    expect((await ui.find({ type: 'Text', text: /^Step 2/ }))?.text).toBe('Step 2: fix the lexer — Opus high — 1 left')
    expect((await ui.find({ type: 'Button', text: /agy-run/ }))?.text).toBe('agy-run-12345678 working')
    expect((await ui.find({ type: 'Text', text: /^for 1h 00m/ }))?.text).toBe('for 1h 00m · 0 steps · plan updated 5m ago')
    expect((await ui.find({ type: 'Button', text: /old-run/ }))?.text).toBe('old-run-9f9f9f9f not running')
    await ui.unmount()
  }
})

const ELSEWHERE = {
  ...WORKING,
  id: '7a7a7a7a',
  sessionId: '7a7a7a7a-0000',
  cwd: '/q',
  name: 'long-run-other-run-11111111',
  startedAt: NOW - 20 * MIN,
}

test('a run that another folder started shows too, with its folder', async ($, on) => {
  const w = world(on, [WORKING, ELSEWHERE, { ...ELSEWHERE, id: 'gone', cwd: '/r', name: 'long-run-no-plan-22222222', state: 'stopped' }])
  await start($)
  expect(w.toasts).toEqual([])
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /^3 working/ }))?.text).toBe('3 working')
  expect((await ui.find({ type: 'Button', text: /other-run/ }))?.text).toBe('other-run-11111111 working')
  expect((await ui.find({ type: 'Text', text: /^in q/ }))?.text).toBe('in q · for 20m · 1 step · plan updated 7m ago')
  expect((await ui.find({ type: 'Text', text: /^in r/ }))?.text).toBe('in r · 0 steps · no plan')
  await ui.press({ key: 'run:/q/.long-run/other-run-11111111.md' })
  expect((await ui.find({ type: 'Text', text: /^ship it/ }))?.text).toBe('ship it')
  expect((await ui.find({ type: 'Text', text: /claude attach/ }))?.text).toBe('Open it: claude attach 7a7a7a7a · its tokens: /long-run:usage 7a7a7a7a')
  await ui.unmount()
})

test('the toggle lists this folder only, and the choice outlives the session', async ($, on) => {
  world(on, [WORKING, ELSEWHERE])
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', key: 'scope' }))?.text).toBe('All folders')
  await ui.press({ key: 'scope' })
  expect((await ui.find({ type: 'Button', key: 'scope' }))?.text).toBe('This folder')
  expect(await ui.find({ type: 'Button', text: /other-run/ })).toBeUndefined()
  expect((await ui.find({ type: 'Text', text: /working$/ }))?.text).toBe('2 working')
  await ui.unmount()

  // A later session reads the choice back; /long-run all switches again.
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const again = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await again.find({ type: 'Button', key: 'scope' }))?.text).toBe('This folder')
  await $.command.run({ ...OPEN, args: 'all' })
  expect((await again.find({ type: 'Button', key: 'scope' }))?.text).toBe('All folders')
  expect(await again.find({ type: 'Button', text: /other-run/ })).toBeDefined()
  await again.unmount()
})

test('a run in another folder is not told while the pane shows this folder only', async ($, on) => {
  const w = world(on, [WORKING, ELSEWHERE])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...OPEN, args: 'here' })
  w.sessions = [WORKING, { ...ELSEWHERE, state: 'stopped', pid: undefined }]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual([])
})

test('pressing a run shows its goal, its journal and how to open it', async ($, on) => {
  world(on, [WORKING])
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await ui.press({ key: 'run:/p/.long-run/fix-parser-1a2b3c4d.md' })

  expect((await ui.find({ type: 'Text', text: /^\`npm test/ }))?.text).toBe('`npm test` passes in the parser')
  expect((await ui.find({ type: 'Text', text: /claude attach/ }))?.text).toBe(
    'Open it: claude attach 62d97060 · its tokens: /long-run:usage 62d97060',
  )
  expect((await ui.find({ type: 'Text', text: /Step 1: read/ }))?.text).toBe(
    '- Step 1: read the failing tests — Haiku low — 3 fail in lexer.ts. Notes /tmp/s1.md',
  )
  await ui.press({ key: 'back' })
  expect(await ui.find({ type: 'Button', text: /fix-parser/ })).toBeDefined()
  await ui.unmount()
})

test('a run that stops or needs the user is told once; the first check only records', async ($, on) => {
  const w = world(on, [WORKING])
  await start($)
  expect(w.toasts).toEqual([])

  w.sessions = [{ ...WORKING, state: 'blocked', needs: 'approve a Bash command' }]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['fix-parser-1a2b3c4d needs you: approve a Bash command. Open it with claude attach 62d97060.'])

  w.sessions = [{ ...WORKING, state: 'stopped', pid: undefined }]
  await $.command.run(OPEN)
  await $.command.run(OPEN)
  expect(w.toasts.slice(1)).toEqual(['fix-parser-1a2b3c4d stopped: Step 2: fix the lexer — Opus high — 1 left'])
  expect(w.notes).toHaveLength(2)
})

test('a run that starts opens the pane', async ($, on) => {
  const w = world(on, [])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(OPEN)
  w.opened.length = 0
  w.sessions = [WORKING]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['fix-parser-1a2b3c4d started.'])
  // Once for the start, once for the command.
  expect(w.opened).toEqual(['long-run', 'long-run'])
})

test("a run's own session tells nobody", async ($, on) => {
  const w = world(on, [WORKING], SID)
  await start($)
  w.sessions = [{ ...WORKING, state: 'stopped', pid: undefined }]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual([])
})

test('a run started in a subfolder, or whose plan is gone, still shows', async ($, on) => {
  const w = world(on, [WORKING, { ...ELSEWHERE, cwd: '/p/child', name: 'long-run-nested-33333333' }, { ...ELSEWHERE, id: 'noplan', name: 'long-run-gone-44444444', cwd: '/p' }])
  w.files['/p/child/.long-run/nested-33333333.md'] = { text: '# Goal\n\nnested\n\n## Journal\n', mtimeMs: NOW - MIN }
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', text: /nested/ }))?.text).toBe('nested-33333333 working')
  expect((await ui.find({ type: 'Text', text: /^in child/ }))?.text).toBe('in child · for 20m · 0 steps · plan updated 1m ago')
  expect((await ui.find({ type: 'Button', text: /gone/ }))?.text).toBe('gone-44444444 working')
  await ui.unmount()
})

test('a failed check of claude agents keeps the states and tells nothing', async ($, on) => {
  const w = world(on, [WORKING])
  await start($)
  w.agentsFail = true
  await $.command.run(OPEN)
  w.agentsFail = false
  await $.command.run(OPEN)
  expect(w.toasts).toEqual([])
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', text: /fix-parser/ }))?.text).toBe('fix-parser-1a2b3c4d working')
  await ui.unmount()
})

test('a run that stops is told even when the list leaves it out', async ($, on) => {
  const failed = [1, 2, 3, 4, 5].map(i => ({ ...ELSEWHERE, id: `f${i}`, cwd: '/r', name: `long-run-failed-${i}`, state: 'failed', startedAt: NOW - i * MIN }))
  const w = world(on, [...failed, ELSEWHERE])
  await start($)
  w.sessions = [...failed, { ...ELSEWHERE, state: 'stopped', pid: undefined }]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['other-run-11111111 stopped: Step 1: built it'])
})

test('a run that changed while the scope hid it is not told when the scope widens', async ($, on) => {
  const w = world(on, [WORKING])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...OPEN, args: 'here' })
  w.sessions = [WORKING, ELSEWHERE]
  await $.command.run(OPEN)
  await $.command.run({ ...OPEN, args: 'all' })
  expect(w.toasts).toEqual([])
})

test('a run first seen waiting for the user opens the pane', async ($, on) => {
  const w = world(on, [])
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(OPEN)
  w.opened.length = 0
  w.sessions = [{ ...WORKING, state: 'blocked' }]
  await $.command.run(OPEN)
  expect(w.opened).toEqual(['long-run', 'long-run'])
})

test('a live worker shows behind many finished ones', async ($, on) => {
  const w = world(on, [WORKING])
  for (let i = 0; i < 10; i++) {
    w.files[`${SUBAGENTS}/agent-z${i}.meta.json`] = { text: JSON.stringify({ description: `done ${i}`, finished: true }), mtimeMs: NOW - i * 1000 }
  }
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /Step 3/ }))?.text).toBe('▸ Step 3: fix the parser · opus · 4m · active 30s ago')
  await ui.unmount()
})

test('a plan that could not be read is read again', async ($, on) => {
  const w = world(on, [WORKING])
  w.unreadable.add('/p/.long-run/fix-parser-1a2b3c4d.md')
  await start($)
  w.unreadable.clear()
  await $.command.run(OPEN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /^for 1h 30m/ }))?.text).toBe('for 1h 30m · 2 steps · plan updated 2m ago')
  await ui.unmount()
})

test('a process id that another program, or another agy, now holds is not the Antigravity run', async ($, on) => {
  const w = world(on, [])
  await start($)
  for (const text of ['python3\0server.py\0', 'agy\0-p\0/goal ... /p/.long-run/another-run.md\0', '']) {
    w.files['/proc/4242/cmdline'] = { text, mtimeMs: NOW }
    await $.command.run(OPEN)
    const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
    expect((await ui.find({ type: 'Button', text: /agy-run/ }))?.text).toBe('agy-run-12345678 not running')
    await ui.unmount()
  }
})

test('a session name that is not a plan name reads nothing', async ($, on) => {
  const w = world(on, [{ ...ELSEWHERE, name: 'long-run-../../etc/notes' }])
  w.files['/etc/notes.md'] = { text: '# Goal\n\nsecret\n', mtimeMs: NOW }
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Button', text: /notes/ })).toBeUndefined()
  await ui.unmount()
})

test('a run that started and failed between two checks is told', async ($, on) => {
  const w = world(on, [WORKING])
  await start($)
  // Started 2 s after the last check, and already failed at the next one, 5 s after it.
  w.sessions = [WORKING, { ...ELSEWHERE, state: 'failed', startedAt: NOW + 2_000 }]
  await w.clock.advance(5_000)
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['other-run-11111111 failed: Step 1: built it'])
})

test('an Antigravity run out of sight after /cd is not told as ended', async ($, on) => {
  const w = world(on, [WORKING])
  await start($)
  w.root = '/q'
  await $.command.run(OPEN)
  expect(w.toasts).toEqual([])
})

test('the folder follows /cd', async ($, on) => {
  const w = world(on, [WORKING, ELSEWHERE])
  await start($)
  w.root = '/q'
  await $.command.run({ ...OPEN, args: 'here' })
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', text: /other-run/ }))?.text).toBe('other-run-11111111 working')
  expect(await ui.find({ type: 'Button', text: /fix-parser/ })).toBeUndefined()
  await ui.unmount()
})

test("a session's workers are found where its project folder has another name", async ($, on) => {
  const w = world(on, [WORKING])
  for (const [path, one] of Object.entries(w.files)) {
    if (!path.startsWith(SUBAGENTS)) continue
    delete w.files[path]
    w.files[path.replace('/projects/-p/', '/projects/-p-a1b2c3/')] = one
  }
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /Step 3/ }))?.text).toBe('▸ Step 3: fix the parser · opus · 4m · active 30s ago')
  await ui.unmount()
})

test('a live run that claude agents stops listing is told as ended', async ($, on) => {
  const w = world(on, [WORKING, ELSEWHERE])
  await start($)
  w.sessions = [WORKING]
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['other-run-11111111 ended.'])
})

test('an Antigravity run that stops is told while claude agents fails', async ($, on) => {
  const w = world(on, [WORKING])
  await start($)
  w.agentsFail = true
  w.files['/proc/4242/cmdline'] = { text: '', mtimeMs: NOW }
  await $.command.run(OPEN)
  expect(w.toasts).toEqual(['agy-run-12345678 ended.'])
})

test('runs are unknown until claude agents has answered once', async ($, on) => {
  const w = world(on, [WORKING])
  w.agentsFail = true
  await start($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', text: /fix-parser/ }))?.text).toBe('fix-parser-1a2b3c4d unknown')
  expect((await ui.find({ type: 'Text', text: /unknown$/ }))?.text).toBe('1 working · 2 unknown')
  await ui.unmount()
})

test('a headless session checks only when asked', async ($, on) => {
  const w = world(on, [WORKING])
  await $.session.start({ cwd: '/p', surface: null, isInteractive: false })
  expect(w.agentsCalls).toBe(0)
  expect(w.opened).toEqual([])
  await $.command.run(OPEN)
  expect(w.agentsCalls).toBe(1)
})

test('the plan gives the goal without its ending clause, and counts the steps', () => {
  const plan = parsePlan(PLAN)
  expect(plan.goal).toBe('`npm test` passes in the parser')
  expect(plan.steps).toBe(2)
  expect(plan.journal).toHaveLength(3)
  expect(parsePlan('no headings at all')).toEqual({ goal: '', journal: [], steps: 0 })
})

test('a live session of the run comes before a later one that stopped', () => {
  const later = { ...EARLIER, startedAt: NOW }
  expect(sessionFor('fix-parser-1a2b3c4d', [later, WORKING])?.id).toBe('62d97060')
  expect(sessionFor('fix-parser-1a2b3c4d', [EARLIER])?.id).toBe('cfd9e739')
  expect(sessionFor('other', [WORKING])).toBeUndefined()
  expect(stateOf(undefined)).toEqual({ state: 'ended' })
  expect(stateOf({ state: 'something-new', pid: 1 })).toEqual({ state: 'working' })
  expect(stateOf({ state: 'stopped', reason: 'paused · reply to resume' })).toEqual({
    state: 'stopped',
    detail: 'paused · reply to resume',
  })
})

test('a worker counts while its record is unfinished and its transcript moved within 3 hours', () => {
  const meta = JSON.stringify({ description: 'Step 4', model: 'sonnet' })
  expect(workerFrom(meta, NOW - MIN, NOW, NOW)).toEqual({ description: 'Step 4', model: 'sonnet', startedAt: NOW - MIN, activeAt: NOW })
  expect(workerFrom(JSON.stringify({ description: 'x', finished: true }), NOW, NOW, NOW)).toBeUndefined()
  expect(workerFrom(JSON.stringify({ description: 'x', stoppedByUser: true }), NOW, NOW, NOW)).toBeUndefined()
  expect(workerFrom(meta, NOW - 200 * MIN, NOW - 190 * MIN, NOW)).toBeUndefined()
  expect(workerFrom('not json', NOW, NOW, NOW)).toBeUndefined()
})

test('ages read at a glance, and old ended runs are cut', () => {
  expect([age(45_000), age(12 * MIN), age(185 * MIN), age(50 * 60 * MIN)]).toEqual(['45s', '12m', '3h 05m', '2d 2h'])
  const run = (name: string, state: Run['state'], updatedAt: number): Run => ({
    name, state, updatedAt, project: '/p', runtime: 'claude', plan: '', goal: '', steps: 0, journal: [], workers: [],
  })
  const runs = [run('a', 'ended', 5), run('b', 'working', 1), run('c', 'blocked', 2), run('d', 'done', 9)]
  const { shown, older } = order(runs, 1)
  expect(shown.map(one => one.name)).toEqual(['c', 'b', 'd'])
  expect(older).toBe(1)
})
