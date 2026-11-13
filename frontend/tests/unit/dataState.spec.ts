import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import DataState from '@/components/DataState.vue'

describe('DataState', () => {
  it('emits retry from an actionable error state', async () => {
    const wrapper = mount(DataState, {
      props: {
        status: 'error',
        errorText: '服务暂不可用',
        retryable: true,
      },
      global: {
        stubs: {
          ElResult: { template: '<div><slot name="extra" /></div>' },
          ElSkeleton: { template: '<div />' },
          ElEmpty: { template: '<div />' },
          ElButton: {
            emits: ['click'],
            template: '<button @click="$emit(\'click\')"><slot /></button>',
          },
        },
      },
    })

    await wrapper.get('[data-testid="state-retry"]').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})
