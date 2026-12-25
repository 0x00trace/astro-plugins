import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

type File = { path: string; size: number; isImage: boolean; media_type?: string }

const VIDEO: File = { path: '/work/out/sunset.mp4', size: 1574920, isImage: false, media_type: 'video/mp4' }
const PNG: File = { path: '/work/out/cockpit.png', size: 2607, isImage: true, media_type: 'image/png' }

// Stands for Claude Code, which draws the row the card goes around.
function engine(on: On) {
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine row</Text>
  })
}

const row = (output: unknown, props: { tool?: string; isErrored?: boolean } = {}) =>
  ({
    plugin: 'sent-files',
    component: 'ToolResult',
    surface: 'terminal',
    requestId: 'toolu_1',
    viewport: { columns: 100, rows: 40 },
    props: { tool_use_id: 'toolu_1', tool: 'SendUserFile', isErrored: false, output, ...props },
  }) as const

const sent = (...attachments: File[]) => row({ caption: 'Here it is', attachments })

test('a video gets a card that names it, around the row Claude Code draws', async ($, on) => {
  engine(on)
  const ui = await $.ui.mount(sent(VIDEO))
  expect((await ui.find({ type: 'Text', text: /VIDEO/ }))?.text).toBe('VIDEO: sunset.mp4')
  expect((await ui.find({ type: 'Box' }))?.props.borderStyle).toBe('bold')
  expect(await ui.find({ type: 'Text', text: /engine row/ })).toBeDefined()
  await ui.unmount()
})

test('several files in one call are counted by kind', async ($, on) => {
  engine(on)
  const ui = await $.ui.mount(sent({ ...VIDEO, path: '/work/hum.wav', media_type: 'audio/wav' }, PNG, { ...PNG, path: '/work/hull.png' }))
  expect((await ui.find({ type: 'Text', text: /AUDIO/ }))?.text).toBe('AUDIO · IMAGE ×2')
  expect(await ui.find({ type: 'Text', text: /engine row/ })).toBeDefined()
  await ui.unmount()
})

test('a file with no media type goes by its extension, and an unknown one is a FILE', async ($, on) => {
  engine(on)
  for (const [path, title] of [
    ['/work/Engine Hum.WAV', 'AUDIO: Engine Hum.WAV'],
    ['/work/manual.pdf', 'PDF: manual.pdf'],
    ['/work/flight-log.blackbox', 'FILE: flight-log.blackbox'],
    ['/work/v1.mp4/LICENSE', 'FILE: LICENSE'],
    ['C:\\Users\\me\\sunset.mp4', 'VIDEO: sunset.mp4'],
  ] as const) {
    const ui = await $.ui.mount(sent({ path, size: 20000, isImage: false }))
    expect((await ui.find({ type: 'Text', text: /: / }))?.text).toBe(title)
    await ui.unmount()
  }
})

test('a send that failed, one with no files and other tools keep the row Claude Code draws', async ($, on) => {
  engine(on)
  for (const plain of [
    row('Error: File does not exist: /work/gone.mp4', { isErrored: true }),
    row({ attachments: [] }),
    row(undefined),
    row({ attachments: [VIDEO] }, { tool: 'Bash' }),
  ]) {
    const ui = await $.ui.mount(plain)
    expect(await ui.find({ type: 'Box' })).toBeUndefined()
    expect((await ui.find({ type: 'Text' }))?.text).toBe('engine row')
    await ui.unmount()
  }
})
