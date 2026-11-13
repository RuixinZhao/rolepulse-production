import { createPinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getStorageReceipt } from '@/api/dataProvenance'
import StorageReceiptCard from '@/components/StorageReceiptCard.vue'
import { demoStorageReceipt } from '@/mocks/dataProvenance'
import { useAppStore } from '@/stores/app'

vi.mock('@/api/dataProvenance', () => ({ getStorageReceipt: vi.fn() }))

const id = 'task_123456789abc'

function mountCard(initial?: ReturnType<typeof demoStorageReceipt>) {
  const pinia = createPinia()
  const app = useAppStore(pinia)
  app.authUser = {
    id: 'expert', account: 'expert@example.com', account_type: 'email', display_name: '专家',
    role: 'ROLE_ADMIN', enterprise_id: null, must_change_password: false,
  }
  return mount(StorageReceiptCard, {
    props: { taskId: id, initial, archived: true },
    global: {
      plugins: [pinia],
      stubs: { ElButton: { template: '<button><slot /></button>' }, RouterLink: true },
    },
  })
}

describe('JD storage receipt', () => {
  beforeEach(() => vi.resetAllMocks())

  it('distinguishes file-only completion without reading the database', () => {
    const wrapper = mountCard(demoStorageReceipt(id, false, 2))
    expect(wrapper.get('[data-testid="storage-receipt-status"]').text()).toBe('仅保留文件')
    expect(wrapper.get('[data-testid="storage-receipt-stored"]').text()).toBe('—')
    expect(getStorageReceipt).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('explains that a completed query found zero records', async () => {
    vi.mocked(getStorageReceipt).mockResolvedValueOnce({
      ...demoStorageReceipt(id, true, 249),
      status: 'not_found',
      write_status: 'unknown',
      stored_count: 0,
      matched_count: 0,
      valid_stored_count: 0,
      samples: [],
    })
    const wrapper = mountCard()
    await flushPromises()
    expect(wrapper.get('[data-testid="storage-receipt-status"]').text()).toBe('本批未查到入库记录')
    expect(wrapper.get('[data-testid="storage-receipt-stored"]').text()).toBe('0')
    expect(wrapper.get('[data-testid="storage-receipt-next-step"]').text()).toContain('补写')
    expect(wrapper.get('[data-testid="storage-receipt-recheck"]').text()).toBe('重新查询数据库')
    wrapper.unmount()
  })

  it('retries readback and displays the database evidence when confirmed', async () => {
    vi.mocked(getStorageReceipt).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({
      ...demoStorageReceipt(id, true, 2),
      samples: [{ record_id: 'jd_1', title: '开发工程师', cleaning_status: 'valid' }],
    })
    const wrapper = mountCard()
    await flushPromises()
    expect(wrapper.find('[data-testid="storage-receipt-error"]').exists()).toBe(true)
    await wrapper.get('[data-testid="storage-receipt-recheck"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="storage-receipt-status"]').text()).toBe('已入库并核验')
    expect(wrapper.get('[data-testid="storage-receipt-stored"]').text()).toBe('2')
    expect(wrapper.get('[data-testid="storage-receipt-samples"]').text()).toContain('开发工程师')
    wrapper.unmount()
  })
})
