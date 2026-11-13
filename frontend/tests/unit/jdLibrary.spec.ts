import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { listLibraryJds } from '@/api/jdLibrary'
import JdLibraryPanel from '@/views/data-provenance/JdLibraryPanel.vue'

vi.mock('@/api/jdLibrary', () => ({ listLibraryJds: vi.fn(), changeLibraryJdStatus: vi.fn() }))

it('loads active records and allows retrying a failed inventory request', async () => {
  vi.mocked(listLibraryJds)
    .mockRejectedValueOnce(new Error('数据库不可用'))
    .mockResolvedValueOnce({ items: [], page: 1, page_size: 20, total: 0, total_pages: 0 })
  const wrapper = mount(JdLibraryPanel, {
    global: {
      stubs: {
        RouterLink: true,
        ElAlert: true,
        ElInput: true,
        ElPagination: true,
        ElTable: true,
        ElTableColumn: true,
        ElTag: true,
        ElSelect: true,
        ElOption: true,
        ElDialog: true,
        ElSkeleton: true,
        ElButton: { template: '<button><slot /></button>' },
        ElResult: { props: ['subTitle'], template: '<div>{{ subTitle }}<slot name="extra" /></div>' },
        ElEmpty: { props: ['description'], template: '<p>{{ description }}</p>' },
      },
    },
  })
  expect(wrapper.find('[data-testid="state-loading"]').exists()).toBe(true)
  await flushPromises()
  expect(wrapper.get('[data-testid="state-error"]').text()).toContain('数据库不可用')
  expect(listLibraryJds).toHaveBeenCalledWith({
    page: 1, page_size: 20, keyword: '', status: 'active', freshness: 'all',
  }, expect.any(AbortSignal))
  await wrapper.get('[data-testid="state-retry"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('[data-testid="state-empty"]').text()).toContain('没有符合条件')
  wrapper.unmount()
})
