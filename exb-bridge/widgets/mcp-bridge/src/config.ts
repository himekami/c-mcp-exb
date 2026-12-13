import type { ImmutableObject } from 'seamless-immutable'

export interface Config {
  websocketUrl: string
  sessionId: string
  bridgeToken: string
  targetMapWidgetId: string
}

export type IMConfig = ImmutableObject<Config>