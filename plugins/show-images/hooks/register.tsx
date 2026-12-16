import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Picture, Shelf } from '../types'

const PANE = 'show-images'
const KEEP_ROWS = 60
const shelf = atom({ plugin: 'show-images', key: 'shelf' } as const, [] as Shelf, { shape: 'shelf-3' })

// Top-level calls of Code Mode's own tools that are running now, newest last.
// A script's tool calls happen inside one of these, so its pictures go under it.
const running: string[] = []
// The newest REPL or Poll call: a script that runs on after its call returned loads its images under it.
let lastTop: string | undefined
let made = 0

type Found = { base64: string; mime: string; width?: number; height?: number }

/** Every base64 image block in a tool result, in the shapes MCP and the API use. */
function findImages(value: unknown, out: Found[] = [], depth = 0): Found[] {
  if (depth > 6 || value === null || typeof value !== 'object') return out
  if (Array.isArray(value)) {
    for (const one of value) findImages(one, out, depth + 1)
    return out
  }
  const o = value as Record<string, unknown>
  if (o.type === 'image') {
    const src = o.source as Record<string, unknown> | undefined
    const data = (o.data ?? src?.data) as unknown
    const mime = (o.mimeType ?? src?.media_type ?? 'image/png') as unknown
    if (typeof data === 'string' && typeof mime === 'string') out.push({ base64: data, mime })
    return out
  }
  for (const v of Object.values(o)) findImages(v, out, depth + 1)
  return out
}

const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

/** Decodes a short base64 text (whole groups of four) to bytes. */
function decode(text: string): Uint8Array {
  const bytes: number[] = []
  for (let i = 0; i + 3 < text.length; i += 4) {
    const [a = 0, b = 0, c = 0, d = 0] = [0, 1, 2, 3].map(k => Math.max(0, ALPHABET.indexOf(text[i + k] ?? 'A')))
    const word = (a << 18) | (b << 12) | (c << 6) | d
    bytes.push((word >> 16) & 255, (word >> 8) & 255, word & 255)
  }
  return new Uint8Array(bytes)
}

/** Width and height from a PNG's header, or undefined. */
function pngSize(base64: string): { width: number; height: number } | undefined {
  const head = decode(base64.slice(0, 44))
  if (head.length < 24 || head[1] !== 0x50 || head[2] !== 0x4e || head[3] !== 0x47) return undefined
  const v = new DataView(head.buffer, head.byteOffset)
  return { width: v.getUint32(16), height: v.getUint32(20) }
}

const baseName = (path: string) => path.slice(path.lastIndexOf('/') + 1)

const DAY_MS = 86_400_000
// The folder this module made private already, so it does so once per load.
let madeDir: string | undefined

/** The home folder's cache, made private to this user; undefined where there is no home folder. */
async function cacheDir($: EngineInterface): Promise<string | undefined> {
  const home = await $.env.get('HOME')
  if (!home) return undefined
  const dir = `${home}/.cache/claude-show-images`
  if (madeDir !== dir) {
    await $.process.run(['mkdir', '-p', '-m', '700', dir])
    // mkdir -m sets the mode only on a folder it makes.
    await $.process.run(['chmod', '700', dir])
    madeDir = dir
  }
  return dir
}

/** Deletes the copies earlier sessions left, once they are a day old. */
async function sweep($: EngineInterface): Promise<void> {
  const dir = await cacheDir($)
  if (dir === undefined) return
  const now = Date.now()
  for (const entry of await $.fs.list(dir)) {
    if (entry.kind === 'file' && now - entry.mtimeMs > DAY_MS) await $.fs.remove(`${dir}/${entry.name}`).catch(() => undefined)
  }
}

/** Writes found bytes as a PNG file the terminal can read; undefined when it can't. */
async function toFile($: EngineInterface, found: Found): Promise<Omit<Picture, 'label' | 'call'> | undefined> {
  const dir = await cacheDir($)
  if (dir === undefined) return undefined
  const stem = `${dir}/${Date.now()}-${made++}-${Math.random().toString(36).slice(2, 10)}`
  const sub = (found.mime.split('/')[1] ?? 'bin').replace(/[^a-z0-9]/g, '')
  if (sub === 'png') {
    const size = pngSize(found.base64)
    if (size === undefined) return undefined
    await $.fs.write(`${stem}.png`, { base64: found.base64 })
    return { path: `${stem}.png`, ...size }
  }
  const source = `${stem}.${sub}`
  await $.fs.write(source, { base64: found.base64 })
  try {
    // -n: never overwrite a file that is already there.
    const ran = await $.process
      .run(['ffmpeg', '-loglevel', 'error', '-n', '-i', source, '-frames:v', '1', `${stem}.png`])
      .catch(() => undefined)
    if (ran?.exitCode !== 0) {
      await $.fs.remove(`${stem}.png`).catch(() => undefined)
      return undefined
    }
  } finally {
    await $.fs.remove(source).catch(() => undefined)
  }
  const { base64 } = await $.fs.read(`${stem}.png`, { as: 'bytes', length: 32 })
  const size = pngSize(base64)
  if (size === undefined) await $.fs.remove(`${stem}.png`).catch(() => undefined)
  return size === undefined ? undefined : { path: `${stem}.png`, ...size }
}

/** Fits a picture into the width given, cells being about twice as tall as wide. */
function fit(p: Picture, maxColumns: number, maxRows: number) {
  let columns = Math.max(1, Math.min(maxColumns, 255))
  let rows = Math.round((columns * p.height) / p.width / 2)
  if (rows > maxRows) {
    rows = maxRows
    columns = Math.max(1, Math.round((rows * 2 * p.width) / p.height))
  }
  return { columns: Math.min(columns, 255), rows: Math.max(1, Math.min(rows, 255)) }
}

/** The pictures shown under a row of these calls: those they loaded, and those of scripts they ran. */
function picturesFor(list: Shelf, ids: readonly string[]): Picture[] {
  return list.flatMap(one =>
    ids.includes(one.anchor) ? one.pictures : one.pictures.filter(p => ids.includes(p.call)),
  )
}

type Elements = { Box: any; Text: any; Image: any }

/** The pictures, one under another, each with its name and size. */
function draw({ Box, Text, Image }: Elements, pictures: Picture[], viewColumns = 80) {
  const width = Math.max(10, Math.min(72, viewColumns - 6))
  return (
    <Box flexDirection="column" marginLeft={2}>
      {pictures.map((p, i) => (
        <Box key={`p${i}`} flexDirection="column">
          <Image source={{ file: p.path, format: 'png' }} {...fit(p, width, 20)} alt={`[image: ${p.label}]`} />
          <Text dimColor>
            {p.label} ({p.width}×{p.height})
          </Text>
        </Box>
      ))}
    </Box>
  )
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'show-images', description: 'Show the images Claude looked at in this session in a pane' })
    await sweep($).catch(() => undefined)
    return next(e)
  })

  on('command.run', { command: 'show-images' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Images' })
    return { text: 'Images pane opened.' }
  })

  for (const tool of ['REPL', 'Poll'] as const) {
    // REPL is Code Mode's own tool, missing from the tool-name type.
    on('tool.call', { tool: tool as 'Poll' }, async ($, e, next) => {
      running.push(e.tool_use_id)
      lastTop = e.tool_use_id
      try {
        return await next(e)
      } finally {
        running.splice(running.indexOf(e.tool_use_id), 1)
      }
    }).catch(($, e, next) => next(e))
  }

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    try {
      if (ran.deny !== undefined || ran.isError === true) return ran
      const pictures: Picture[] = []
      const result = ran.result as Record<string, unknown> | undefined
      const input = e as unknown as { file_path?: unknown }
      const file = (result?.file ?? undefined) as Record<string, unknown> | undefined
      if (e.tool === 'Read' && result?.type === 'image' && file !== undefined) {
        // A copy, not the file itself: a later write to the path must not change this row.
        const path = typeof input.file_path === 'string' ? input.file_path : ''
        const one = await toFile($, { base64: String(file.base64), mime: String(file.type) })
        if (one) pictures.push({ ...one, label: baseName(path) || 'image', call: e.tool_use_id })
      } else if (e.tool !== 'Read') {
        for (const found of findImages(ran.result).slice(0, 8)) {
          const one = await toFile($, found)
          if (one) pictures.push({ ...one, label: e.tool.replace(/^mcp__/, ''), call: e.tool_use_id })
        }
      }
      if (pictures.length === 0) return ran
      const anchor = running.at(-1) ?? lastTop ?? e.tool_use_id
      let dropped: Picture[] = []
      await update($, shelf, list => {
        const old = list.find(one => one.anchor === anchor)
        // A row that gets a new picture moves to the end, so the newest are last.
        const all = [...(old?.pictures ?? []), ...pictures]
        const grown = [...list.filter(one => one !== old), { anchor, pictures: all.slice(-12) }]
        dropped = [...all.slice(0, -12), ...grown.slice(0, -KEEP_ROWS).flatMap(one => one.pictures)]
        return grown.slice(-KEEP_ROWS)
      })
      const cache = await cacheDir($)
      for (const p of dropped) {
        if (cache !== undefined && p.path.startsWith(`${cache}/`)) await $.fs.remove(p.path).catch(() => undefined)
      }
    } catch (err) {
      $.ui.log(`show-images: ${String(err)}`)
    }
    return ran
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    const row = await next(e)
    const pictures = picturesFor(await read($, shelf), [e.props.tool_use_id])
    if (pictures.length === 0) return row
    const els = $.ui.resolve(e)
    const { Box } = els
    return <Box flexDirection="column">{row}{draw(els, pictures, e.viewport?.columns)}</Box>
  })

  // Reads and searches fold into one count line; the pictures go under it.
  on('ui.render', { component: 'ToolGroup' }, async ($, e, next) => {
    const row = await next(e)
    if (e.props.isExpanded) return row
    const ids = e.props.calls.flatMap(call => (call.tool_use_id === undefined ? [] : [call.tool_use_id]))
    const pictures = picturesFor(await read($, shelf), ids)
    if (pictures.length === 0) return row
    const els = $.ui.resolve(e)
    const { Box } = els
    return <Box flexDirection="column">{row}{draw(els, pictures, e.viewport?.columns)}</Box>
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Image } = $.ui.resolve(e)
    const all = (await read($, shelf)).flatMap(one => one.pictures)
    const width = Math.max(10, (e.props.bodyColumns ?? 60) - 2)
    const room = Math.max(4, (e.viewport?.rows ?? 30) - 6)
    if (all.length === 0) return <Text dimColor>No images yet.</Text>
    return (
      <Box flexDirection="column">
        {all.slice(-4).reverse().map((p, i) => (
          <Box key={`g${i}`} flexDirection="column">
            <Image source={{ file: p.path, format: 'png' }} {...fit(p, width, Math.floor(room / 2))} alt={`[image: ${p.label}]`} />
            <Text dimColor>{p.label || baseName(p.path)} ({p.width}×{p.height})</Text>
          </Box>
        ))}
      </Box>
    )
  })
}
