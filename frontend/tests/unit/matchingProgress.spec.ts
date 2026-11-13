import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import MatchingView from '@/views/matching/MatchingView.vue'
import { useMatchingStore } from '@/stores/matching'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

describe('matching ranking progress', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('shows an indeterminate progress indicator while calculating rankings', async () => {
    const store = useMatchingStore()
    store.loading = true
    vi.spyOn(store, 'searchJobs').mockResolvedValue([])

    const wrapper = mount(MatchingView, {
      global: {
        stubs: {
          DataAnalysis: true,
          ArrowRight: true,
          Search: true,
          'el-alert': true,
          'el-button': true,
          'el-empty': true,
          'el-icon': true,
          'el-input': true,
          'el-option': true,
          'el-pagination': true,
          'el-progress': true,
          'el-select': true,
          'el-skeleton': true,
          'el-tag': true,
        },
      },
    })
    await flushPromises()

    expect(wrapper.get('[data-testid="matching-ranking-progress"]').text()).toContain('正在计算岗位匹配度')
    expect(wrapper.get('[data-testid="matching-ranking-progress"]').text()).toContain('岗位要求')
  })
})
