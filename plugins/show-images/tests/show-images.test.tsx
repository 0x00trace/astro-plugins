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

// Stands for the engine: every tool call answers `result`, and ffmpeg runs are kept in `runs`.
function engine(on: On, result: unknown, runs: string[][] = []) {
  const state = new Map<string, { value: unknown; version: number }>()
  on('state.get', (_, e) => ({ value: state.get(e.key) ?? { value: undefined, version: 0 } }))
  on('state.set', (_, e) => {
    const version = (state.get(e.key)?.version ?? 0) + 1
    state.set(e.key, { value: e.value, version })
    return { value: { isSet: true, version } }
  })
  on('ui.log', (_, e) => {
    throw new Error(`the mod logged: ${String(e.text ?? JSON.stringify(e))}`)
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'show-images' } }))
  on('tool.call', () => ({ result }))
  on('fs.write', () => ({ value: undefined }))
  on('fs.remove', () => ({ value: undefined }))
  on('fs.read', () => ({ value: { base64: PNG } }))
  on('process.run', (_, e) => {
    runs.push([...e.argv])
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>row</Text>
  })
}

test('a PNG that Read loads is drawn from its own file under the row', async ($, on) => {
  engine(on, {
    type: 'image',
    file: { base64: 'x', type: 'image/png', dimensions: { originalWidth: 480, originalHeight: 270 } },
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ran = { tool_use_id: 'toolu_png' }
  await $.tool.call({ tool: 'Read', file_path: '/work/shot.png', tool_use_id: ran.tool_use_id })

  const ui = await $.ui.mount({
    ...ROW,
    requestId: ran.tool_use_id,
    props: { tool_use_id: ran.tool_use_id, tool: 'Read', input: {}, isRunning: false, isErrored: false, isInterrupted: false },
  })
  const image = await ui.find({ type: 'Image' })
  expect(image?.props.source).toEqual({ file: '/work/shot.png', format: 'png' })
  expect((await ui.find({ type: 'Text', text: /shot\.png/ }))?.text).toBe('shot.png (480×270)')
  await ui.unmount()
})

test('a JPEG is turned into a PNG with ffmpeg first', async ($, on) => {
  const runs: string[][] = []
  engine(on, { type: 'image', file: { base64: '/9j/', type: 'image/jpeg', dimensions: {} } }, runs)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Read', file_path: '/work/photo.jpg' })

  expect(runs[0]?.[0]).toBe('ffmpeg')
  expect(runs[0]?.at(-1)).toMatch(/^\/tmp\/claude-show-images\/.*\.png$/)
})

test('an image an MCP tool returns is drawn under a folded group of calls', async ($, on) => {
  engine(on, { content: [{ type: 'image', data: PNG, mimeType: 'image/png' }] })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ran = { tool_use_id: 'toolu_shot' }
  await $.tool.call({ tool: 'mcp__firefox__screenshot_page', tool_use_id: ran.tool_use_id })

  const ui = await $.ui.mount({
    ...ROW,
    component: 'ToolGroup',
    requestId: 'group',
    props: {
      calls: [{ tool_use_id: ran.tool_use_id, tool: 'mcp__firefox__screenshot_page', input: {}, isRunning: false, isErrored: false, isInterrupted: false }],
      isActive: false,
      isExpanded: false,
    },
  })
  const image = await ui.find({ type: 'Image' })
  expect(image?.props.source).toMatchObject({ format: 'png' })
  await ui.unmount()
})

test('a row with no image is left as the engine draws it', async ($, on) => {
  engine(on, { type: 'text', file: { content: 'hello' } })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ran = { tool_use_id: 'toolu_txt' }
  await $.tool.call({ tool: 'Read', file_path: '/work/a.txt', tool_use_id: ran.tool_use_id })

  const ui = await $.ui.mount({
    ...ROW,
    requestId: ran.tool_use_id,
    props: { tool_use_id: ran.tool_use_id, tool: 'Read', input: {}, isRunning: false, isErrored: false, isInterrupted: false },
  })
  expect(await ui.find({ type: 'Image' })).toBeUndefined()
  await ui.unmount()
})
