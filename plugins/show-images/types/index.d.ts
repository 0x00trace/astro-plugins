export type Picture = {
  /** The image as a whole PNG, base64. */
  png: string
  width: number
  height: number
  label: string
  /** The tool call that loaded it. */
  call: string
  /** The row it shows under: the call itself, or the REPL or Poll call whose script loaded it. */
  anchor: string
  /** Orders pictures and keys them in a drawing. */
  seq: number
}

/** The pictures of the session, oldest first. */
export type Shelf = Picture[]

declare module 'claude-code' {
  interface PluginState {
    'show-images': { shelf: Shaped<Shelf> }
  }
}
