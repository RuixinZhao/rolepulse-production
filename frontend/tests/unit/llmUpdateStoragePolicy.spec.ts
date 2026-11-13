import { createPinia, setActivePinia } from 'pinia'
import { useBackgroundTaskStore } from '@/stores/backgroundTasks'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LlmUpdateView from '@/views/llm-update/LlmUpdateView.vue'

const apiMocks = vi.hoisted(() => ({
  createJd: vi.fn(),
  createEvidence: vi.fn(),
  getJd: vi.fn(),
  getEvidence: vi.fn(),
}))

const draftStorageKey = 'jobgraph:llm-update:draft:v1'
const taskSessionKey = 'jobgraph:background-tasks:v1:test-owner'

vi.mock('@/api/llmUpdates', () => ({
  createLlmUpdateTask: apiMocks.createJd,
  getLlmUpdateTask: apiMocks.getJd,
}))

vi.mock('@/api/externalEvidence', () => ({
  createExternalEvidenceTask: apiMocks.createEvidence,
  getExternalEvidenceTask: apiMocks.getEvidence,
}))

const task = (type: 'llm_update' | 'external_evidence') => ({
  task_id: `${type}_test`,
  id: `${type}_test`,
  type,
  status: 'success',
  stage: 'completed',
  progress: 100,
  message: 'done',
  result: {},
  logs: [],
  created_at: '2026-08-14T00:00:00Z',
  updated_at: '2026-08-14T00:00:00Z',
})

function mountView() {
  useBackgroundTaskStore().setOwner('test-owner')
  const genericStub = { template: '<div><slot /></div>' }
  return mount(LlmUpdateView, {
    global: {
      stubs: {
        'el-switch': {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: '<button type="button" @click="$emit(\'update:modelValue\', !modelValue)"><slot /></button>',
        },
        'el-button': {
          emits: ['click'],
          template: '<button type="button" @click="$emit(\'click\')"><slot /></button>',
        },
        'el-alert': genericStub,
        'el-checkbox-button': genericStub,
        'el-checkbox-group': genericStub,
        'el-collapse': genericStub,
        'el-collapse-item': genericStub,
        'el-descriptions': genericStub,
        'el-descriptions-item': genericStub,
        'el-empty': genericStub,
        'el-form': genericStub,
        'el-form-item': genericStub,
        'el-input': genericStub,
        'el-input-number': genericStub,
        'el-option': genericStub,
        'el-progress': genericStub,
        'el-select': genericStub,
        'el-table': genericStub,
        'el-table-column': genericStub,
        'el-tag': genericStub,
        'el-timeline': genericStub,
        'el-timeline-item': genericStub,
      },
    },
  })
}

describe('LLM update unified storage policy', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    window.localStorage.clear()
    window.sessionStorage.clear()
    apiMocks.createJd.mockResolvedValue(task('llm_update'))
    apiMocks.createEvidence.mockResolvedValue(task('external_evidence'))
  })

  it('sends the same file-only choice to JD and Evidence tasks', async () => {
    const wrapper = mountView()

    await wrapper.get('[data-testid="collection-persist-switch"]').trigger('click')
    await wrapper.get('[data-testid="llm-update-submit"]').trigger('click')
    await wrapper.get('[data-testid="evidence-update-submit"]').trigger('click')
    await flushPromises()

    expect(apiMocks.createJd).toHaveBeenCalledWith(
      expect.objectContaining({ persist_to_db: false, llm_concurrency: 20 }),
    )
    expect(apiMocks.createEvidence).toHaveBeenCalledWith(
      expect.objectContaining({ persist_to_db: false, llm_concurrency: 20 }),
    )
    const saved = JSON.parse(window.localStorage.getItem(draftStorageKey) ?? '{}') as {
      storage?: { persistToDb?: boolean }
    }
    expect(saved.storage?.persistToDb).toBe(false)
    expect(window.sessionStorage.getItem(taskSessionKey)).toContain('llm_update_test')
    expect(window.sessionStorage.getItem(taskSessionKey)).toContain('external_evidence_test')
    wrapper.unmount()
  })

  it('restores non-sensitive form fields after a refresh', async () => {
    window.localStorage.setItem(draftStorageKey, JSON.stringify({
      version: 1,
      jd: { sources: ['xiaomi'], keywordsText: '前端\nTypeScript', pages: 3, perSourceLimit: 6 },
      evidence: { sources: ['github'], keywordsText: 'Vue 3', totalLimit: 12 },
      storage: { persistToDb: false },
    }))

    const wrapper = mountView()
    await wrapper.get('[data-testid="llm-update-submit"]').trigger('click')
    await wrapper.get('[data-testid="evidence-update-submit"]').trigger('click')
    await flushPromises()

    expect(apiMocks.createJd).toHaveBeenCalledWith(expect.objectContaining({
      sources: ['xiaomi'],
      keywords: ['前端', 'TypeScript'],
      pages: 3,
      per_source_limit: 6,
      persist_to_db: false,
    }))
    expect(apiMocks.createEvidence).toHaveBeenCalledWith(expect.objectContaining({
      sources: ['github'],
      keywords: ['Vue 3'],
      total_limit: 12,
      persist_to_db: false,
    }))
    wrapper.unmount()
  })

  it('reloads saved task ids and restores task results', async () => {
    window.sessionStorage.setItem(taskSessionKey, JSON.stringify([
      { kind: 'crawl', id: 'llm_update_saved' },
      { kind: 'evidence', id: 'external_evidence_saved' },
    ]))
    apiMocks.getJd.mockResolvedValue({ ...task('llm_update'), task_id: 'llm_update_saved', id: 'llm_update_saved' })
    apiMocks.getEvidence.mockResolvedValue({ ...task('external_evidence'), task_id: 'external_evidence_saved', id: 'external_evidence_saved' })

    const wrapper = mountView()
    await flushPromises()

    expect(apiMocks.getJd).toHaveBeenCalledWith('llm_update_saved')
    expect(apiMocks.getEvidence).toHaveBeenCalledWith('external_evidence_saved')
    expect(wrapper.text()).toContain('llm_update_saved')
    expect(wrapper.text()).toContain('external_evidence_saved')
    wrapper.unmount()
  })
})
