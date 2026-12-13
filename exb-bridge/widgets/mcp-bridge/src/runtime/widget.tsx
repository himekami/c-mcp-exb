/** @jsx jsx */
import { React, jsx, type AllWidgetProps } from 'jimu-core'
import { MapViewManager } from 'jimu-arcgis'
import type { IMConfig } from '../config'

export default function Widget (props: AllWidgetProps<IMConfig>) {
  const { config, id } = props
  const [status, setStatus] = React.useState('disconnected')
  const wsRef = React.useRef<WebSocket | null>(null)

  React.useEffect(() => {
    if (!config?.websocketUrl || !config?.bridgeToken) {
      setStatus('configure websocket + token')
      return
    }
    const ws = new WebSocket(config.websocketUrl)
    wsRef.current = ws
    ws.onopen = () => {
      ws.send(JSON.stringify({
        token: config.bridgeToken,
        session_id: config.sessionId,
        widget_id: id
      }))
    }
    ws.onmessage = async (ev) => {
      const msg = JSON.parse(ev.data)
      if (msg.type === 'ready') {
        setStatus('connected')
        return
      }
      if (msg.type === 'commands') {
        await handleCommands(msg.commands, config.targetMapWidgetId)
      }
      if (msg.type === 'animation') {
        await playTimeline(msg.timeline, config.targetMapWidgetId)
      }
      if (msg.type === 'scenario') {
        await applyScenario(msg.scenario, config.targetMapWidgetId)
      }
    }
    ws.onclose = () => setStatus('disconnected')
    return () => ws.close()
  }, [config, id])

  return (
    <div className="p-2 jimu-widget">
      <div>MCP Bridge</div>
      <div className="text-truncate">{status}</div>
    </div>
  )
}

async function handleCommands (commands: any[], mapWidgetId: string) {
  for (const cmd of commands) {
    const mapView = MapViewManager.getInstance().getJimuMapViewByWidgetId(mapWidgetId)
    if (!mapView) continue
    const view = mapView.view
  if (cmd.action_type === 'extent' && cmd.payload) {
      await view.goTo(cmd.payload)
    }
    if (cmd.action_type === 'filter' && cmd.payload?.where) {
      const layer = view.map.layers.find((l: any) => l.id === cmd.payload.layer_id)
      if (layer && 'definitionExpression' in layer) {
        layer.definitionExpression = cmd.payload.where
      }
    }
  }
}

async function playTimeline (timeline: any, mapWidgetId: string) {
  const mapView = MapViewManager.getInstance().getJimuMapViewByWidgetId(mapWidgetId)
  if (!mapView || !timeline?.keyframes) return
  const view = mapView.view
  const delay = 1000 / (timeline.fps || 2)
  for (const kf of timeline.keyframes) {
    if (kf.extent) await view.goTo(kf.extent)
    await new Promise(r => setTimeout(r, delay))
  }
}

async function applyScenario (_scenario: any, _mapWidgetId: string) {
  // Apply ghost graphics via GraphicsLayer in a full build; hook point for simulation preview.
}