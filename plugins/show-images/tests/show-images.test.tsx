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
  props: { title: 'Images', isFocused: false, bodyColumns: 60, placement: 'dock', scroll: { offset: 0, bodyRows: 50 }, view: {} },
} as const

const READ_PNG = { type: 'image', file: { base64: PNG, type: 'image/png', dimensions: { originalWidth: 48, originalHeight: 27 } } }
const READ_JPEG = { type: 'image', file: { base64: '/9j/4AAQ', type: 'image/jpeg', dimensions: { originalWidth: 48, originalHeight: 27 } } }

type Disk = {
  // What each tool call answers; a function gets the call.
  result: unknown
  // How the conversion ends: ffmpeg is missing, fails, or writes the PNG.
  convert?: 'missing' | 'fails' | 'hangs' | 'ok'
  // Pictures already on the shelf, as a session left them before the plugin reloaded.
  shelf?: unknown[]
}

// Stands for the engine and keeps what the mod did.
function engine(on: On, disk: Disk) {
  const seen = { runs: [] as { argv: string[]; stdin?: string; timeoutMs?: number }[], files: [] as string[], logs: [] as string[], busy: 0, mostBusy: 0 }
  const state = new Map<string, { value: unknown; version: number }>()
  if (disk.shelf) state.set('shelf', { value: { shape: 'shelf-4', value: disk.shelf }, version: 1 })
  on('state.get', (_, e) => ({ value: state.get(e.key) ?? { value: undefined, version: 0 } }))
  on('state.set', (_, e) => {
    // The engine refuses a value over 4 MiB of JSON.
    const chars = JSON.stringify(e.value).length
    if (chars > 4194304) throw new Error(`$.state.set: the value is ${chars} characters, over the 4194304 limit`)
    // Like the engine, a write made against an older version is refused, and update() tries again.
    const now = state.get(e.key)?.version ?? 0
    if (e.ifVersion !== undefined && e.ifVersion !== now) return { value: { isSet: false, version: now } }
    const version = now + 1
    state.set(e.key, { value: e.value, version })
    return { value: { isSet: true, version } }
  })
  on('ui.log', (_, e) => {
    seen.logs.push(String(e.text))
    return { value: undefined }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'show-images' } }))
  on('tool.call', (_, e) => ({ result: typeof disk.result === 'function' ? disk.result(e) : disk.result }))
  on('fs.write', (_, e) => {
    seen.files.push(e.path)
    return { value: undefined }
  })
  on('process.run', async (_, e) => {
    seen.runs.push({ argv: [...e.argv], stdin: e.init?.stdin, timeoutMs: e.init?.timeoutMs })
    if (disk.convert === 'missing') throw new Error('spawn sh ENOENT')
    // The engine stops a command at its timeoutMs; with none, a hung ffmpeg never ends.
    if (disk.convert === 'hangs') {
      if (e.init?.timeoutMs === undefined) return new Promise(() => {})
      throw new Error(`timed out after ${e.init.timeoutMs} ms`)
    }
    seen.busy++
    seen.mostBusy = Math.max(seen.mostBusy, seen.busy)
    for (let i = 0; i < 20; i++) await Promise.resolve()
    seen.busy--
    const ok = (disk.convert ?? 'ok') === 'ok'
    return { value: { exitCode: ok ? 0 : 1, stdout: ok ? PNG + '\n' : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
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

test('a PNG that Read loads is drawn from its bytes under the row, with no file written', async ($, on) => {
  const seen = engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_png' })

  const ui = await $.ui.mount(row('toolu_png'))
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: PNG })
  expect((await ui.find({ type: 'Text', text: /shot\.png/ }))?.text).toBe('shot.png (48×27)')
  expect(seen.files).toEqual([])
  await ui.unmount()
})

test('a JPEG is piped through ffmpeg as base64, with no file on disk', async ($, on) => {
  const seen = engine(on, { result: READ_JPEG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.runs).toHaveLength(1)
  expect(seen.runs[0]?.argv.slice(0, 2)).toEqual(['sh', '-c'])
  expect(seen.runs[0]?.argv[2]).toContain('ffmpeg')
  expect(seen.runs[0]?.stdin).toBe('/9j/4AAQ')
  expect(seen.files).toEqual([])
  const ui = await $.ui.mount(row('toolu_jpg'))
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: PNG })
  await ui.unmount()
})

test('a file named .png that holds a JPEG is converted, not drawn as a PNG', async ($, on) => {
  const seen = engine(on, { result: READ_JPEG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_fake' })

  expect(seen.runs).toHaveLength(1)
})

test('without ffmpeg, the image is skipped quietly', async ($, on) => {
  const seen = engine(on, { result: READ_JPEG, convert: 'missing' })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.logs).toEqual([])
  const ui = await $.ui.mount(row('toolu_jpg'))
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
})

test('when ffmpeg fails, the image is skipped quietly', async ($, on) => {
  const seen = engine(on, { result: READ_JPEG, convert: 'fails' })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.logs).toEqual([])
  const ui = await $.ui.mount(row('toolu_jpg'))
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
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

test('an image under a REPL row is not drawn again under the call that loaded it', async ($, on) => {
  engine(on, { result: (e: { tool: string }) => (e.tool === 'REPL' ? { text: '(dispatched #1)' } : READ_PNG) })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)
  await $.tool.call({ tool: 'Read', file_path: '/work/a.png', tool_use_id: 'toolu_inner' })

  const ui = await $.ui.mount(row('toolu_inner'))
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
})

test('the images in a REPL result are not stored a second time', async ($, on) => {
  engine(on, { result: { content: [{ type: 'image', data: PNG, mimeType: 'image/png' }] } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)

  const ui = await $.ui.mount(row('toolu_repl', 'REPL'))
  expect(await ui.findAll({ type: 'Image' })).toHaveLength(0)
  await ui.unmount()
})

test('the conversion uses base64 flags that macOS has too', async ($, on) => {
  const seen = engine(on, { result: READ_JPEG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.runs[0]?.argv[2]).not.toContain('-w0')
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
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: PNG })
  await ui.unmount()
})

test('the pane shows the newest image first', async ($, on) => {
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

test('only the newest 40 pictures are kept', async ($, on) => {
  engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  for (let i = 0; i < 41; i++) {
    await $.tool.call({ tool: 'Read', file_path: `/work/${i}.png`, tool_use_id: `toolu_${i}` })
  }

  const first = await $.ui.mount(row('toolu_0'))
  expect(await first.find({ type: 'Image' })).toBeUndefined()
  await first.unmount()
  const last = await $.ui.mount(row('toolu_40'))
  expect(await last.find({ type: 'Image' })).toBeDefined()
  await last.unmount()
})

test('large pictures push the oldest out instead of going past the state limit', async ($, on) => {
  // Each picture is about 1.5 million characters of base64, so three are over the limit.
  const big = PNG.slice(0, 44) + 'A'.repeat(1_500_000)
  const seen = engine(on, { result: { type: 'image', file: { base64: big, type: 'image/png' } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  for (let i = 0; i < 3; i++) {
    await $.tool.call({ tool: 'Read', file_path: `/work/${i}.png`, tool_use_id: `toolu_${i}` })
  }

  expect(seen.logs).toEqual([])
  const first = await $.ui.mount(row('toolu_0'))
  expect(await first.find({ type: 'Text', text: /0\.png/ })).toBeUndefined()
  await first.unmount()
  const last = await $.ui.mount(row('toolu_2'))
  expect(await last.find({ type: 'Text', text: /2\.png/ })).toBeDefined()
  await last.unmount()
})

test('a picture too large for the state is skipped quietly, with no error', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: PNG.slice(0, 44) + 'A'.repeat(4_500_000), type: 'image/png' } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/huge.png', tool_use_id: 'toolu_huge' })

  expect(seen.logs).toEqual([])
})

test('a picture too large to draw does not push the others out', async ($, on) => {
  const huge = PNG.slice(0, 44) + 'A'.repeat(3_200_000)
  const seen = engine(on, { result: (e: { file_path: string }) => ({ type: 'image', file: { base64: e.file_path.includes('huge') ? huge : PNG.slice(0, 44) + 'A'.repeat(1_000_000), type: 'image/png' } }) })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/small.png', tool_use_id: 'toolu_small' })
  await $.tool.call({ tool: 'Read', file_path: '/work/huge.png', tool_use_id: 'toolu_huge' })

  expect(seen.logs).toEqual([])
  const ui = await $.ui.mount(row('toolu_small'))
  expect(await ui.find({ type: 'Image' })).toBeDefined()
  await ui.unmount()
})

// The start of a 1280×720 PNG, as a game screenshot has.
const WIDE = 'iVBORw0KGgoAAAANSUhEUgAABQAAAALQ'

test('three 1280×720 screenshots of about a megabyte each, read in one script, are all drawn', async ($, on) => {
  const shot = WIDE + 'A'.repeat(1_300_000)
  engine(on, { result: (e: { tool: string }) => (e.tool === 'REPL' ? { text: '(dispatched #1)' } : { type: 'image', file: { base64: shot, type: 'image/png' } }) })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)
  for (let i = 0; i < 3; i++) {
    await $.tool.call({ tool: 'Read', file_path: `/work/shot${i}.png`, tool_use_id: `toolu_${i}` })
  }

  const ui = await $.ui.mount(row('toolu_repl', 'REPL'))
  expect(await ui.findAll({ type: 'Image' })).toHaveLength(3)
  expect((await ui.find({ type: 'Text', text: /shot2\.png/ }))?.text).toBe('shot2.png (1280×720)')
  await ui.unmount()
})

test('a wide PNG is shrunk through ffmpeg, and kept as it is when ffmpeg is missing', async ($, on) => {
  const shot = WIDE + 'A'.repeat(1_000_000)
  const seen = engine(on, { result: { type: 'image', file: { base64: shot, type: 'image/png' } }, convert: 'missing' })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/wide.png', tool_use_id: 'toolu_wide' })

  expect(seen.runs[0]?.argv[2]).toContain('scale=')
  expect(seen.logs).toEqual([])
  const ui = await $.ui.mount(row('toolu_wide'))
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: shot })
  await ui.unmount()
})

test('when ffmpeg hangs, the engine stops it, the tool call returns and the wide PNG is kept as it is', async ($, on) => {
  const shot = WIDE + 'A'.repeat(1_000_000)
  const seen = engine(on, { result: { type: 'image', file: { base64: shot, type: 'image/png' } }, convert: 'hangs' })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/wide.png', tool_use_id: 'toolu_wide' })

  expect(seen.runs[0]?.timeoutMs).toBeGreaterThanOrEqual(10_000)

  const ui = await $.ui.mount(row('toolu_wide'))
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: shot })
  await ui.unmount()
})

test('a wide PNG small enough to draw several of is kept sharp, with no ffmpeg', async ($, on) => {
  const seen = engine(on, { result: { type: 'image', file: { base64: WIDE + 'A'.repeat(1_000), type: 'image/png' } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/wide.png', tool_use_id: 'toolu_wide' })

  expect(seen.runs).toEqual([])
})

test('the images of one tool result are converted at the same time, not one after another', async ($, on) => {
  const seen = engine(on, { result: { content: [1, 2, 3].map(() => ({ type: 'image', data: '/9j/4AAQ', mimeType: 'image/jpeg' })) } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: 'toolu_shots' })

  expect(seen.runs).toHaveLength(3)
  expect(seen.mostBusy).toBe(3)
})

test('images from two tools a script runs at once all show under its row, each once', async ($, on) => {
  engine(on, {
    result: (e: { tool: string }) =>
      e.tool === 'REPL' ? { text: '(dispatched #1)' } : { content: [1, 2].map(() => ({ type: 'image', data: '/9j/4AAQ', mimeType: 'image/jpeg' })) },
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)
  await Promise.all([
    $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: 'toolu_a' }),
    $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: 'toolu_b' }),
  ])

  const ui = await $.ui.mount(row('toolu_repl', 'REPL'))
  expect(await ui.findAll({ type: 'Image' })).toHaveLength(4)
  // Each picture's box is keyed by its seq.
  const keys = (await ui.findAll({ type: 'Box' })).flatMap(b => (typeof b.key === 'string' && /^p\d/.test(b.key) ? [b.key] : []))
  expect(keys).toHaveLength(4)
  expect(new Set(keys).size).toBe(4)
  await ui.unmount()
})

test('a big JPEG that Read loads is shrunk in one ffmpeg run and labelled with the size Read reports', async ($, on) => {
  const seen = engine(on, { result: { ...READ_JPEG, file: { ...READ_JPEG.file, dimensions: { originalWidth: 1280, originalHeight: 720 } } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg', tool_use_id: 'toolu_jpg' })

  expect(seen.runs).toHaveLength(1)
  expect(seen.runs[0]?.argv[2]).toContain('scale=')
  const ui = await $.ui.mount(row('toolu_jpg'))
  expect((await ui.find({ type: 'Image' }))?.props.source).toEqual({ png: PNG })
  expect((await ui.find({ type: 'Text', text: /photo\.jpg/ }))?.text).toBe('photo.jpg (1280×720)')
  await ui.unmount()
})

test('a JPEG from another tool is labelled with the size ffmpeg gave it', async ($, on) => {
  const seen = engine(on, { result: { content: [{ type: 'image', data: '/9j/4AAQ', mimeType: 'image/jpeg' }] } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: 'toolu_shot' })

  expect(seen.runs).toHaveLength(1)
  const ui = await $.ui.mount(row('toolu_shot'))
  expect((await ui.find({ type: 'Text', text: /screenshot_page/ }))?.text).toBe('firefox__screenshot_page (48×27)')
  await ui.unmount()
})

test('after the plugin reloads, a new picture does not take the key of one already on the shelf', async ($, on) => {
  const kept = [0, 1].map(seq => ({ png: PNG, width: 48, height: 27, label: 'old.png', call: 'toolu_old', anchor: 'toolu_repl', seq }))
  engine(on, { result: (e: { tool: string }) => (e.tool === 'REPL' ? { text: '(dispatched #2)' } : READ_PNG), shelf: kept })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'REPL', code: 'x', tool_use_id: 'toolu_repl' } as never)
  await $.tool.call({ tool: 'Read', file_path: '/work/new.png', tool_use_id: 'toolu_new' })

  const ui = await $.ui.mount(row('toolu_repl', 'REPL'))
  const keys = (await ui.findAll({ type: 'Box' })).flatMap(b => (typeof b.key === 'string' && /^p\d/.test(b.key) ? [b.key] : []))
  expect(keys).toHaveLength(3)
  expect(new Set(keys).size).toBe(3)
  await ui.unmount()
})

test('a narrow PNG is drawn as it is, with no ffmpeg', async ($, on) => {
  const seen = engine(on, { result: READ_PNG })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: 'toolu_png' })

  expect(seen.runs).toEqual([])
})

test('a row with no image is left as the engine draws it', async ($, on) => {
  engine(on, { result: { type: 'text', file: { content: 'hello' } } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/a.txt', tool_use_id: 'toolu_txt' })

  const ui = await $.ui.mount(row('toolu_txt'))
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
})
