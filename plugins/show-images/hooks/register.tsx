import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Picture, Shelf } from '../types'

const PANE = 'show-images'
const CACHE = '/tmp/claude-show-images'
const KEEP_ROWS = 60
const shelf = atom({ plugin: 'show-images', key: 'shelf' } as const, [] as Shelf, { shape: 'shelf-2' })

// Top-level calls of Code Mode's own tools that are running now, newest last.
// A script's tool calls happen inside one of these, so its pictures go under it.
const running: string[] = []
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

const isPng = (path: string) => /\.png$/i.test(path)
const baseName = (path: string) => path.slice(path.lastIndexOf('/') + 1)

/** Turns found bytes into a PNG file the terminal can read. */
async function toFile($: EngineInterface, found: Found): Promise<Omit<Picture, 'label' | 'call'> | undefined> {
  const stem = `${CACHE}/${Date.now()}-${made++}`
  const sub = found.mime.split('/')[1] ?? 'bin'
  if (sub === 'png') {
    const size = pngSize(found.base64)
    if (size === undefined) return undefined
    await $.fs.write(`${stem}.png`, { base64: found.base64 })
    return { path: `${stem}.png`, ...size }
  }
  await $.fs.write(`${stem}.${sub}`, { base64: found.base64 })
  const ran = await $.process.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', `${stem}.${sub}`, '-frames:v', '1', `${stem}.png`])
  await $.fs.remove(`${stem}.${sub}`).catch(() => undefined)
  if (ran.exitCode !== 0) return undefined
  const { base64 } = await $.fs.read(`${stem}.png`, { as: 'bytes', length: 32 })
  const size = pngSize(base64)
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
        const path = typeof input.file_path === 'string' ? input.file_path : ''
        const dims = file.dimensions as Record<string, number> | undefined
        if (isPng(path) && path.startsWith('/') && dims?.originalWidth && dims.originalHeight) {
          pictures.push({ path, width: dims.originalWidth, height: dims.originalHeight, label: baseName(path), call: e.tool_use_id })
        } else {
          const one = await toFile($, { base64: String(file.base64), mime: String(file.type) })
          if (one) pictures.push({ ...one, label: baseName(path) || 'image', call: e.tool_use_id })
        }
      } else if (e.tool !== 'Read') {
        for (const found of findImages(ran.result).slice(0, 8)) {
          const one = await toFile($, found)
          if (one) pictures.push({ ...one, label: e.tool.replace(/^mcp__/, ''), call: e.tool_use_id })
        }
      }
      if (pictures.length === 0) return ran
      const anchor = running.at(-1) ?? e.tool_use_id
      await update($, shelf, list => {
        const at = list.findIndex(one => one.anchor === anchor)
        const grown = at < 0 ? [...list, { anchor, pictures }]
          : list.map((one, i) => (i === at ? { anchor, pictures: [...one.pictures, ...pictures].slice(-12) } : one))
        return grown.slice(-KEEP_ROWS)
      })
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
