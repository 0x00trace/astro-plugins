export type Picture = {
  /** Absolute path of a PNG the terminal reads. */
  path: string
  width: number
  height: number
  label: string
  /** The tool call that loaded it. */
  call: string
}

/** Pictures by the tool row they show under, oldest row first. */
export type Shelf = { anchor: string; pictures: Picture[] }[]

declare module 'claude-code' {
  interface PluginState {
    'show-images': { shelf: Shaped<Shelf> }
  }
}
