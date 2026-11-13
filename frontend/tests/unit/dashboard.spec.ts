import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import MetricCard from '@/components/MetricCard.vue'

describe('MetricCard', () => {
  it('renders metric value', () => {
    const wrapper = mount(MetricCard, {
      props: { metric: { label: '岗位数', value: 156, tone: 'primary' } },
    })
    expect(wrapper.text()).toContain('岗位数')
    expect(wrapper.text()).toContain('156')
  })
})
