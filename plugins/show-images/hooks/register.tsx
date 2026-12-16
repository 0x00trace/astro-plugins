import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Picture, Shelf } from '../types'

const PANE = 'show-images'
// The pictures kept, newest last; each is held in memory as PNG bytes.
const KEEP = 40
// What one drawing may hold: the engine draws at most 2 MiB of image bytes in a tree.
const TREE_BYTES = 2 * 1024 * 1024
// What the shelf may hold as JSON: the engine refuses a state value over 4 MiB, so this leaves room.
const STATE_CHARS = 4_000_000
const shelf = atom({ plugin: 'show-images', key: 'shelf' } as const, [] as Shelf, { shape: 'shelf-4' })

// Top-level calls of Code Mode's own tools that are running now, newest last.
// A script's tool calls happen inside one of these, so its pictures go under it.
const running: string[] = []
// The newest REPL or Poll call: a script that runs on after its call returned loads its images under it.
// Claude Code doesn't say which call started a script, so this is the best guess.
let lastTop: string | undefined

// size: the picture's real size, where the tool says it (Read does).
type Found = { base64: string; mime: string; size?: { width: number; height: number } }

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

/** Width and height from a PNG's header, or undefined when it isn't a PNG. */
function pngSize(base64: string): { width: number; height: number } | undefined {
  const head = decode(base64.slice(0, 44))
  if (head.length < 24 || head[1] !== 0x50 || head[2] !== 0x4e || head[3] !== 0x47) return undefined
  const v = new DataView(head.buffer, head.byteOffset)
  return { width: v.getUint32(16), height: v.getUint32(20) }
}

/** How many bytes a base64 text holds. */
const byteSize = (base64: string) => Math.floor((base64.length * 3) / 4)

/** The real size Read reports for an image, when it gives one. */
function readSize(file: Record<string, unknown>) {
  const d = file.dimensions as Record<string, unknown> | undefined
  const width = d?.originalWidth
  const height = d?.originalHeight
  return typeof width === 'number' && typeof height === 'number' && width > 0 && height > 0 ? { width, height } : undefined
}

const baseName = (path: string) => path.slice(path.lastIndexOf('/') + 1)

// The widest a big PNG is kept. A 1280×720 screenshot shrunk to it is about a quarter of its bytes,
// so a row's 2 MiB draws seven or eight of them.
const MAX_WIDTH = 640
// A PNG is shrunk only past this many bytes, so a row draws four as they are; smaller ones stay sharp.
const SHRINK_OVER = TREE_BYTES / 4
// How long ffmpeg may take before the engine stops it: the image is then kept as it is, or skipped when it isn't a PNG.
const CONVERT_MS = 10_000

// Turns any image ffmpeg reads into a PNG, shrunk to MAX_WIDTH when asked, base64 in and out, with no file on disk.
// base64 -d and a plain base64 are the flags both GNU and macOS have.
const ffmpeg = (shrink: boolean) =>
  `base64 -d | ffmpeg -loglevel error -i pipe:0 ${shrink ? `-vf 'scale=min(${MAX_WIDTH}\\,iw):-1' ` : ''}-frames:v 1 -f image2pipe -vcodec png pipe:1 | base64 | tr -d '\\n'`

/** ffmpeg's PNG, or undefined when it fails, gives no PNG or runs past CONVERT_MS. */
async function runFfmpeg($: EngineInterface, base64: string, shrink: boolean): Promise<string | undefined> {
  const ran = await $.process.run(['sh', '-c', ffmpeg(shrink)], { stdin: base64, timeoutMs: CONVERT_MS }).catch(() => undefined)
  const png = ran !== undefined && ran.exitCode === 0 && !ran.isStdoutTruncated ? ran.stdout.trim() : undefined
  return png !== undefined && pngSize(png) !== undefined ? png : undefined
}

/**
 * The image as PNG bytes with its size as loaded; undefined when it can't be read or converted. Each picture
 * gets at most one ffmpeg run: a JPEG, GIF or WebP is converted and, when wider than MAX_WIDTH, shrunk in the
 * same pass; a big wide PNG is shrunk, and kept as it is when ffmpeg can't do that. The size comes from what
 * Read reports, then the PNG's own header, then, for other tools' JPEG, GIF and WebP, the shrunk picture.
 */
async function toPng($: EngineInterface, found: Found): Promise<Pick<Picture, 'png' | 'width' | 'height'> | undefined> {
  // A file named .png can hold a JPEG, so the bytes decide.
  const original = pngSize(found.base64)
  if (original === undefined) {
    const png = await runFfmpeg($, found.base64, true)
    const size = png === undefined ? undefined : pngSize(png)
    return png === undefined || size === undefined ? undefined : { png, ...(found.size ?? size) }
  }
  const shrunk = original.width > MAX_WIDTH && byteSize(found.base64) > SHRINK_OVER ? await runFfmpeg($, found.base64, true) : undefined
  return { png: shrunk ?? found.base64, ...(found.size ?? original) }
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

/** The newest pictures that fit in one state value, oldest first; a picture too large to draw is left out. */
function trim(list: Shelf): Shelf {
  const kept: Picture[] = []
  let total = 2
  for (const p of list.slice(-KEEP).reverse()) {
    if (byteSize(p.png) > TREE_BYTES) continue
    const size = JSON.stringify(p).length + 1
    if (total + size > STATE_CHARS) break
    total += size
    kept.push(p)
  }
  return kept.reverse()
}

/** The pictures shown under a row of these calls: each picture shows under its anchor alone, never twice. */
function picturesFor(list: Shelf, ids: readonly string[]): Picture[] {
  return list.filter(p => ids.includes(p.anchor))
}

type Elements = { Box: any; Text: any; Image: any }

/** The pictures, one under another, each with its name and size; those past the drawing's byte limit by name alone. */
function draw({ Box, Text, Image }: Elements, pictures: Picture[], width: number, maxRows: number) {
  let room = TREE_BYTES
  return (
    <Box flexDirection="column">
      {pictures.map(p => {
        const fits = byteSize(p.png) <= room
        if (fits) room -= byteSize(p.png)
        return (
          <Box key={`p${p.seq}`} flexDirection="column">
            {fits && <Image source={{ png: p.png }} {...fit(p, width, maxRows)} alt={`[image: ${p.label}]`} />}
            <Text dimColor>
              {p.label} ({p.width}×{p.height}){fits ? '' : ', too large to draw with the others'}
            </Text>
          </Box>
        )
      })}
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
      // A script's own calls stored its images already.
      if ((e.tool as string) === 'REPL' || e.tool === 'Poll') return ran
      const result = ran.result as Record<string, unknown> | undefined
      const file = result?.file as Record<string, unknown> | undefined
      const isRead = e.tool === 'Read'
      const found: Found[] =
        isRead && result?.type === 'image' && file !== undefined
          ? [{ base64: String(file.base64), mime: String(file.type), size: readSize(file) }]
          : isRead
            ? []
            : findImages(ran.result).slice(0, 8)
      if (found.length === 0) return ran
      const path = (e as unknown as { file_path?: unknown }).file_path
      const label = isRead ? baseName(typeof path === 'string' ? path : '') || 'image' : e.tool.replace(/^mcp__/, '')
      const anchor = running.at(-1) ?? lastTop ?? e.tool_use_id
      const pngs = (await Promise.all(found.map(one => toPng($, one)))).filter(png => png !== undefined)
      // Each seq follows the newest on the shelf, which outlives a reload of this module, so no two share a key.
      if (pngs.length > 0) {
        await update($, shelf, list => {
          const after = list.at(-1)?.seq ?? 0
          return trim([...list, ...pngs.map((png, i) => ({ ...png, label, call: e.tool_use_id, anchor, seq: after + 1 + i }))])
        })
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
    const width = Math.max(10, Math.min(72, (e.viewport?.columns ?? 80) - 6))
    return (
      <Box flexDirection="column">
        {row}
        <Box marginLeft={2}>{draw(els, pictures, width, 20)}</Box>
      </Box>
    )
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
    const width = Math.max(10, Math.min(72, (e.viewport?.columns ?? 80) - 6))
    return (
      <Box flexDirection="column">
        {row}
        <Box marginLeft={2}>{draw(els, pictures, width, 20)}</Box>
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const els = $.ui.resolve(e)
    const { Text } = els
    const newest = (await read($, shelf)).slice(-4).reverse()
    if (newest.length === 0) return <Text dimColor>No images yet.</Text>
    const room = Math.max(4, (e.viewport?.rows ?? 30) - 6)
    return draw(els, newest, Math.max(10, (e.props.bodyColumns ?? 60) - 2), Math.floor(room / 2))
  })
}
