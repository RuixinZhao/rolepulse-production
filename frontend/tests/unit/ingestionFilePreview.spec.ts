import { createPinia } from 'pinia'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import IngestionView from '@/views/ingestion/IngestionView.vue'

let nextFile: File

const UploadStub = defineComponent({
  emits: ['change', 'exceed'],
  setup(_props, { emit, slots }) {
    return () => h('div', [
      h('button', {
        type: 'button',
        'data-testid': 'choose-test-file',
        onClick: () => emit('change', { raw: nextFile }),
      }),
      slots.default?.(),
      slots.tip?.(),
    ])
  },
})

const GenericStub = defineComponent({
  setup(_props, { slots }) {
    return () => h('div', slots.default?.())
  },
})

function mountView() {
  return mount(IngestionView, {
    global: {
      plugins: [createPinia()],
      stubs: {
        DataState: GenericStub,
        MetricCard: GenericStub,
        Close: GenericStub,
        Document: GenericStub,
        UploadFilled: GenericStub,
        'el-upload': UploadStub,
        'el-alert': GenericStub,
        'el-button': defineComponent({
          emits: ['click'],
          setup(_props, { emit, slots }) {
            return () => h('button', { type: 'button', onClick: () => emit('click') }, slots.default?.())
          },
        }),
        'el-checkbox': GenericStub,
        'el-descriptions': GenericStub,
        'el-descriptions-item': GenericStub,
        'el-icon': GenericStub,
        'el-input': GenericStub,
        'el-progress': GenericStub,
        'el-skeleton': GenericStub,
        'el-step': GenericStub,
        'el-steps': GenericStub,
        'el-switch': defineComponent({
          props: {
            modelValue: Boolean,
          },
          emits: ['update:modelValue'],
          setup(props, { emit }) {
            return () => h('button', {
              type: 'button',
              onClick: () => emit('update:modelValue', !props.modelValue),
            })
          },
        }),
        'el-tag': GenericStub,
      },
    },
  })
}

describe('manual ingestion file preview', () => {
  beforeEach(() => {
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn(() => 'blob:jd-preview'),
    })
    Object.defineProperty(URL, 'revokeObjectURL', {
      configurable: true,
      value: vi.fn(),
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows an image thumbnail and switches to a typed PDF icon', async () => {
    nextFile = new File(['image'], '岗位截图.png', { type: 'image/png' })
    const wrapper = mountView()

    await wrapper.get('[data-testid="choose-test-file"]').trigger('click')
    expect(wrapper.get('[data-testid="image-thumbnail"]').attributes('src')).toBe('blob:jd-preview')
    expect(wrapper.text()).toContain('岗位截图.png')

    nextFile = new File(['pdf'], '前端岗位说明.pdf', { type: 'application/pdf' })
    await wrapper.get('[data-testid="choose-test-file"]').trigger('click')

    expect(wrapper.find('[data-testid="image-thumbnail"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="document-type-icon"]').text()).toContain('PDF')
    expect(wrapper.text()).toContain('前端岗位说明.pdf')
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:jd-preview')
    wrapper.unmount()
  })

  it('uses the same file-or-database switch as the LLM update page', async () => {
    const wrapper = mountView()

    expect(wrapper.text()).toContain('治理完成后写入 PostgreSQL')
    await wrapper.get('[data-testid="ingestion-persist-to-db"]').trigger('click')
    expect(wrapper.text()).toContain('只保留 Data 任务文件，不写入 PostgreSQL')

    wrapper.unmount()
  })
})
