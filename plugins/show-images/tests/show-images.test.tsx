import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

// A whole 48×27 PNG.
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAADAAAAAbCAIAAAC1C5slAAAAO0lEQVR4nO3OMQHAIADAMIYaJE7iZO3nyQlHoyDP965xk3k6sCskhaSQFJJCUkgKSSEpJIWkkBSS60I/LNUBnqvLzhEAAAAASUVORK5CYII='

const ROW = {
  plugin: 'show-images',
  component: 'ToolUse',
  surface: 'terminal',
  viewport: { columns: 120, rows: 40 },
} as const

const PANE = {
  plugin: 'show-images',
  component: 'Pane',
  requestId: 'show-images',
  surface: 'terminal',
  viewport: { columns: 200, rows: 60 },
  props: {
    title: 'Images',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 50 },
    view: {},
  },
} as const

const READ_PNG = { type: 'image', file: { base64: PNG, type: 'image/png', dimensions: { originalWidth: 48, originalHeight: 27 } } }

type Disk = {
  // What each tool call answers; a function gets the call.
  result: unknown
  // ffmpeg is not installed: running it rejects.
  noFfmpeg?: boolean
  // ffmpeg's exit code.
  ffmpegExit?: number
  env?: Record<string, string>
  // What the cache folder holds when the session starts.
  listing?: { name: string; kind: 'file' | 'dir' | 'other'; size: number; mtimeMs: number; isLink: boolean }[]
}

// Stands for the engine and keeps what the mod did.
function engine(on: On, disk: Disk) {
  const seen = { runs: [] as string[][], writes: [] as string[], removes: [] as string[], logs: [] as string[] }
  const state = new Map<string, { value: unknown; version: number }>()
  on('state.get', (_, e) => ({ value: state.get(e.key) ?? { value: undefined, version: 0 } }))
  on('state.set', (_, e) => {
    const version = (state.get(e.key)?.version ?? 0) + 1
    state.set(e.key, { value: e.value, version })
    return { value: { isSet: true, version } }
  })
  on('ui.log', (_, e) => {
    seen.logs.push(String(e.text))
    return { value: undefined }
  })
  on('env.get', (_, e) => ({ value: (disk.env ?? { HOME: '/home/u' })[e.name] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'show-images' } }))
  on('tool.call', (_, e) => ({ result: typeof disk.result === 'function' ? disk.result(e) : disk.result }))
  on('fs.write', (_, e) => {
    seen.writes.push(e.path)
    return { value: undefined }
  })
  on('fs.remove', (_, e) => {
    seen.removes.push(e.path)
    return { value: undefined }
  })
  on('fs.read', () => ({ value: { base64: PNG } }))
  on('fs.list', () => ({ value: disk.listing ?? [] }))
  on('process.run', (_, e) => {
    seen.runs.push([...e.argv])
    if (e.argv[0] === 'ffmpeg' && disk.noFfmpeg) throw new Error('spawn ffmpeg ENOENT')
    const exitCode = e.argv[0] === 'ffmpeg' ? (disk.ffmpegExit ?? 0) : 0
    return { value: { exitCode, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>row</Text>
  })
  return seen
}

const row = (id: string, tool = 'Read') => ({
  ...ROW,
  requestId: id,
  props: { tool_use_id: id, tool, input: {}, isRunning: false, isErrored: false, isInterrupted: false },
})

test('a PNG that Read loads is drawn from a copy, so a later write to its path does not change the row', async ($, on) => {
  const seen = engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_png' })

  const ui = await $.ui.mount(row('toolu_png'))
  const image = await ui.find({ type: 'Image' })
  expect(image?.props.source).toEqual({ file: seen.writes[0], format: 'png' })
  expect(seen.writes[0]).toMatch(/^\/home\/u\/\.cache\/claude-show-images\/.+\.png$/)
  expect((await ui.find({ type: 'Text', text: /shot\.png/ }))?.text).toBe('shot.png (48×27)')
  await ui.unmount()
})

test('a file named .png that holds a JPEG is converted, not drawn as a PNG', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: '/9j/4AAQ', type: 'image/jpeg', dimensions: { originalWidth: 48, originalHeight: 27 } } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_fake' })

  expect(seen.runs.find(run => run[0] === 'ffmpeg')).toBeDefined()
})

test('a JPEG is turned into a PNG with ffmpeg, which overwrites nothing', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: '/9j/4AAQ', type: 'image/jpeg', dimensions: {} } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  const ffmpeg = seen.runs.find(run => run[0] === 'ffmpeg')
  expect(ffmpeg).toContain('-n')
  expect(ffmpeg).not.toContain('-y')
  expect(ffmpeg?.at(-1)).toMatch(/^\/home\/u\/\.cache\/claude-show-images\/.+\.png$/)
})

test('without ffmpeg a JPEG is skipped quietly and its temp file removed', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: '/9j/4AAQ', type: 'image/jpeg', dimensions: {} } }, noFfmpeg: true })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.logs).toEqual([])
  expect(seen.removes).toEqual(expect.arrayContaining(seen.writes))
})

test('the cache is a private folder in the home cache, never the RAM-backed runtime folder', async ($, on) => {
  const seen = engine(on, { result: READ_PNG, env: { HOME: '/home/u', XDG_RUNTIME_DIR: '/run/user/1000' } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_png' })

  expect(seen.writes[0]).toMatch(/^\/home\/u\/\.cache\/claude-show-images\/.+\.png$/)
  expect(seen.runs).toContainEqual(['mkdir', '-p', '-m', '700', '/home/u/.cache/claude-show-images'])
  expect(seen.runs).toContainEqual(['chmod', '700', '/home/u/.cache/claude-show-images'])
})

test('with no home folder nothing is copied anywhere', async ($, on) => {
  const seen = engine(on, { result: READ_PNG, env: {} })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_png' })

  expect(seen.writes).toEqual([])
})

test('a new session deletes copies older than a day that earlier sessions left', async ($, on) => {
  const old = { name: 'old.png', kind: 'file' as const, size: 10, mtimeMs: Date.now() - 2 * 86_400_000, isLink: false }
  const fresh = { name: 'fresh.png', kind: 'file' as const, size: 10, mtimeMs: Date.now(), isLink: false }
  const seen = engine(on, { result: READ_PNG, listing: [old, fresh] })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  expect(seen.removes).toEqual(['/home/u/.cache/claude-show-images/old.png'])
})

test('a conversion that fails leaves no PNG behind', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: '/9j/4AAQ', type: 'image/jpeg', dimensions: {} } }, ffmpegExit: 1 })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.removes.some(path => path.endsWith('.png'))).toBe(true)
})

test('an image a script loads after its REPL call returned goes under that REPL row', async ($, on) => {
  engine(on, { result: (e: { tool: string }) => (e.tool === 'REPL' ? { text: '(dispatched #1)' } : READ_PNG) })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)
  await $.tool.call({ tool: 'Read', file_path: '/work/a.png', tool_use_id: 'toolu_inner' })

  const ui = await $.ui.mount(row('toolu_repl', 'REPL'))
  expect(await ui.find({ type: 'Image' })).toBeDefined()
  await ui.unmount()
})

test('an image an MCP tool returns is drawn under a folded group of calls', async ($, on) => {
  engine(on, { result: { content: [{ type: 'image', data: PNG, mimeType: 'image/png' }] } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: 'toolu_shot' })

  const ui = await $.ui.mount({
    ...ROW,
    component: 'ToolGroup',
    requestId: 'group',
    props: {
      calls: [{ tool_use_id: 'toolu_shot', tool: 'mcp__firefox__screenshot_page', input: {}, isRunning: false, isErrored: false, isInterrupted: false }],
      isActive: false,
      isExpanded: false,
    },
  })
  expect((await ui.find({ type: 'Image' }))?.props.source).toMatchObject({ format: 'png' })
  await ui.unmount()
})

test('the pane shows the newest image first, even when it joined an older row', async ($, on) => {
  engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/one.png', tool_use_id: 'toolu_a' })
  await $.tool.call({ tool: 'Read', file_path: '/work/two.png', tool_use_id: 'toolu_b' })
  await $.tool.call({ tool: 'Read', file_path: '/work/three.png', tool_use_id: 'toolu_a' })

  const ui = await $.ui.mount(PANE)
  const names = (await ui.findAll({ type: 'Text' })).map(t => t.text)
  expect(names[0]).toMatch(/^three\.png/)
  await ui.unmount()
})

test('the copies of rows that fall off the shelf are deleted', async ($, on) => {
  const seen = engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  for (let i = 0; i < 61; i++) {
    await $.tool.call({ tool: 'Read', file_path: `/work/${i}.png`, tool_use_id: `toolu_${i}` })
  }

  expect(seen.removes).toContain(seen.writes[0])
})

test('a row with no image is left as the engine draws it', async ($, on) => {
  engine(on, { result: { type: 'text', file: { content: 'hello' } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/a.txt', tool_use_id: 'toolu_txt' })

  const ui = await $.ui.mount(row('toolu_txt'))
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
})
