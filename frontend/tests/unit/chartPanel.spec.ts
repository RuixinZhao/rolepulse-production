import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ChartPanel from '@/components/ChartPanel.vue'

const chart = {
  setOption: vi.fn(),
  on: vi.fn(),
  off: vi.fn(),
  resize: vi.fn(),
  dispose: vi.fn(),
}

vi.mock('@/lib/echarts', () => ({
  init: vi.fn(() => chart),
}))

describe('ChartPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('forwards ECharts click events to the parent view', () => {
    const wrapper = mount(ChartPanel, {
      props: {
        title: '图谱',
        option: { series: [] },
      },
    })
    const clickHandler = chart.on.mock.calls.find(([event]) => event === 'click')?.[1]
    const payload = { dataType: 'node', data: { id: 'skill_1' } }

    expect(clickHandler).toBeTypeOf('function')
    clickHandler?.(payload)
    expect(wrapper.emitted('chartClick')?.[0]).toEqual([payload])
  })
})
