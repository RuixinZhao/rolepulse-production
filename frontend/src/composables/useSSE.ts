import { onBeforeUnmount, ref, type Ref } from 'vue'

export interface SSEMessage<T> {
  event: string
  data: T
}

export interface UseSSEResult<T> {
  connected: Readonly<Ref<boolean>>
  errorText: Readonly<Ref<string>>
  latestMessage: Readonly<Ref<T | null>>
  start: (url: string) => void
  stop: () => void
}

export function useSSE<T = unknown>(): UseSSEResult<T> {
  const connected = ref(false)
  const errorText = ref('')
  const latestMessage = ref(null) as Ref<T | null>
  let source: EventSource | null = null
  let activeUrl = ''

  function isTerminalMessage(value: unknown): boolean {
    if (!value || typeof value !== 'object') return false
    const record = value as Record<string, unknown>
    const status = String(record.status ?? record.stage ?? '').toLowerCase()
    return ['success', 'failed', 'cancelled', 'completed', 'done'].includes(status)
  }

  function stop() {
    source?.close()
    source = null
    activeUrl = ''
    connected.value = false
  }

  function start(url: string) {
    if (source && activeUrl === url) return
    stop()
    errorText.value = ''
    source = new EventSource(url)
    activeUrl = url
    source.onopen = () => {
      connected.value = true
      errorText.value = ''
    }
    source.onmessage = (event) => {
      let message: T
      try {
        message = JSON.parse(event.data) as T
      } catch {
        message = event.data as T
      }
      latestMessage.value = message
      if (isTerminalMessage(message)) stop()
    }
    source.onerror = () => {
      errorText.value = '实时连接已断开'
      connected.value = false
    }
  }

  onBeforeUnmount(stop)

  return { connected, errorText, latestMessage, start, stop }
}
