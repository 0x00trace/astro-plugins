import type { Register } from 'claude-code'

// The card's one colour: the theme's own accent, which the text around the card doesn't use.
const ACCENT = 'claude'

// For a file with no media type, which SendUserFile leaves out when it doesn't know the extension.
const EXTENSIONS: readonly (readonly [string, RegExp])[] = [
  ['VIDEO', /\.(mp4|m4v|webm|mov|mkv|avi)$/i],
  ['AUDIO', /\.(wav|mp3|ogg|opus|flac|m4a|aac)$/i],
  ['IMAGE', /\.(png|jpe?g|gif|webp|svg|bmp|avif)$/i],
  ['PDF', /\.pdf$/i],
]

type Sent = { path: string; media_type?: string }

/** The kind of file in one plain word: VIDEO, AUDIO, IMAGE, PDF, or FILE for the rest. */
function kindOf(file: Sent): string {
  const type = file.media_type ?? ''
  if (type.startsWith('video/')) return 'VIDEO'
  if (type.startsWith('audio/')) return 'AUDIO'
  if (type.startsWith('image/')) return 'IMAGE'
  if (type === 'application/pdf') return 'PDF'
  return EXTENSIONS.find(([, extension]) => extension.test(file.path))?.[0] ?? 'FILE'
}

const baseName = (path: string) => path.slice(path.lastIndexOf('/') + 1)

/**
 * What the bar says. One file: its kind and name. Several: each kind once, in the order sent, with a count when
 * there are more than one, as in "AUDIO · IMAGE ×3"; the row under the bar names each file.
 */
function title(files: readonly Sent[]): string {
  const [first] = files
  if (first !== undefined && files.length === 1) return `${kindOf(first)}: ${baseName(first.path)}`
  const counts = new Map<string, number>()
  for (const file of files) counts.set(kindOf(file), (counts.get(kindOf(file)) ?? 0) + 1)
  return [...counts].map(([kind, count]) => (count > 1 ? `${kind} ×${count}` : kind)).join(' · ')
}

export const register: Register = on => {
  on('ui.render', { component: 'ToolResult', surface: 'terminal', props: { tool: 'SendUserFile' } }, async ($, e, next) => {
    // Claude Code's own row has the caption, the links, the sizes and picture previews, so the card goes around it.
    // It is empty in a session that no longer has SendUserFile, such as one resumed without Remote Control, and a
    // hook can't tell, so the bar names the file.
    const row = await next(e)
    const files = (e.props.output as { attachments?: readonly Sent[] } | undefined)?.attachments
    if (e.props.isErrored || !Array.isArray(files) || files.length === 0) return row
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box flexDirection="column" borderStyle="bold" borderColor={ACCENT} marginTop={1}>
        <Box backgroundColor={ACCENT} paddingX={1}>
          <Text bold color="inverseText">{title(files)}</Text>
        </Box>
        <Box paddingX={1}>{row}</Box>
      </Box>
    )
  }).catch(($, e, next) => next(e))
}
