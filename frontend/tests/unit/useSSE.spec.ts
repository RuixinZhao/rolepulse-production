import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useSSE, type UseSSEResult } from '@/composables/useSSE'

class MockEventSource {
  static instances: MockEventSource[] = []

  readonly url: string
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  close = vi.fn()

  constructor(url: string) {
    this.url = url
    MockEventSource.instances.push(this)
  }
}

describe('useSSE', () => {
  let stream: UseSSEResult<Record<string, unknown>>

  beforeEach(() => {
    MockEventSource.instances = []
    vi.stubGlobal('EventSource', MockEventSource)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function mountStream() {
    return mount(defineComponent({
      setup() {
        stream = useSSE<Record<string, unknown>>()
        return () => h('div')
      },
    }))
  }

  it('reuses the same task connection and reflects native reconnect events', () => {
    const wrapper = mountStream()
    stream.start('/tasks/task-1/events')
    const source = MockEventSource.instances[0]

    stream.start('/tasks/task-1/events')
    expect(MockEventSource.instances).toHaveLength(1)

    source.onopen?.(new Event('open'))
    expect(stream.connected.value).toBe(true)

    source.onerror?.(new Event('error'))
    expect(stream.connected.value).toBe(false)
    expect(stream.errorText.value).toBe('实时连接已断开')
    expect(source.close).not.toHaveBeenCalled()

    source.onopen?.(new Event('open'))
    expect(stream.connected.value).toBe(true)
    expect(stream.errorText.value).toBe('')
    wrapper.unmount()
  })

  it('disconnects on a terminal task message and component unmount', () => {
    const wrapper = mountStream()
    stream.start('/tasks/task-2/events')
    const completedSource = MockEventSource.instances[0]
    completedSource.onopen?.(new Event('open'))
    completedSource.onmessage?.(
      new MessageEvent('message', { data: JSON.stringify({ status: 'success' }) }),
    )

    expect(stream.latestMessage.value).toEqual({ status: 'success' })
    expect(stream.connected.value).toBe(false)
    expect(completedSource.close).toHaveBeenCalledOnce()

    stream.start('/tasks/task-3/events')
    const activeSource = MockEventSource.instances[1]
    wrapper.unmount()
    expect(activeSource.close).toHaveBeenCalledOnce()
  })
})
