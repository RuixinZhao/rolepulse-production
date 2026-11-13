import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import PrototypeDefinitionPanel from '@/views/emerging-roles/PrototypeDefinitionPanel.vue'
import type { RolePrototype } from '@/types/domain'

const api = vi.hoisted(() => ({
  updatePrototypeDefinition: vi.fn(), getPrototypeDefinitionHistory: vi.fn(),
}))
vi.mock('@/api/rolePrototypes', () => api)
vi.mock('element-plus', () => ({ ElMessage: { warning: vi.fn(), success: vi.fn(), error: vi.fn() } }))

const DialogStub = defineComponent({
  props: ['modelValue'],
  setup(props, { slots }) { return () => props.modelValue ? h('div', [slots.default?.(), slots.footer?.()]) : null },
})
const InputStub = defineComponent({
  inheritAttrs: false,
  props: ['modelValue'],
  emits: ['update:modelValue'],
  setup(props, { emit, attrs }) {
    return () => h('textarea', { ...attrs, value: props.modelValue, onInput: (event: Event) => emit('update:modelValue', (event.target as HTMLTextAreaElement).value) })
  },
})
const SlotStub = defineComponent({ setup(_, { slots }) { return () => h('div', slots.default?.()) } })
const ButtonStub = defineComponent({
  inheritAttrs: false, emits: ['click'],
  setup(_, { attrs, slots, emit }) { return () => h('button', { ...attrs, onClick: () => emit('click') }, slots.default?.()) },
})

const prototype = {
  id: 'prototype_a', suggested_name: '岗位雏形', responsibilities: [{ text: '处理任务', evidence: [] }],
  capabilities: [{ text: 'Python', evidence: [] }], scenarios: [],
  definition: { role_name: '岗位雏形', summary: '', core_responsibilities: ['处理任务'], required_skills: [], preferred_skills: [], industry_scenarios: [] },
  unclassified_skills: [{ text: 'Python', evidence: [] }],
  definition_meta: { version: 0, manual_fields: [], updated_at: null, source_changed: false },
} as unknown as RolePrototype

describe('prototype definition panel', () => {
  it('shows each field and saves human classifications with the expected version', async () => {
    const updated = { ...prototype, definition_meta: { version: 1, manual_fields: ['required_skills'], updated_at: '2026-11-13', source_changed: false } }
    api.updatePrototypeDefinition.mockResolvedValue(updated)
    const wrapper = mount(PrototypeDefinitionPanel, { props: { prototype, canEdit: true }, global: {
      directives: { loading: {} },
      stubs: { 'el-dialog': DialogStub, 'el-input': InputStub, 'el-button': ButtonStub, 'el-form': SlotStub, 'el-form-item': SlotStub, 'el-alert': SlotStub, 'el-checkbox': SlotStub, 'el-checkbox-group': SlotStub },
    } })
    expect(wrapper.text()).toContain('典型行业应用场景')
    expect(wrapper.text()).toContain('待分类能力：Python')
    await wrapper.get('[data-testid="edit-prototype-definition"]').trigger('click')
    await wrapper.get('[data-testid="prototype-required"]').setValue('Python')
    await wrapper.get('[data-testid="prototype-preferred"]').setValue('图数据库')
    await wrapper.get('[data-testid="prototype-scenarios"]').setValue('招聘数据治理')
    await wrapper.get('[data-testid="save-prototype-definition"]').trigger('click')
    await flushPromises()
    expect(api.updatePrototypeDefinition).toHaveBeenCalledWith('prototype_a', expect.objectContaining({
      required_skills: ['Python'], preferred_skills: ['图数据库'], industry_scenarios: ['招聘数据治理'],
    }), 0, [])
    expect(wrapper.emitted('updated')?.[0]).toEqual([updated])
    wrapper.unmount()
  })

  it('keeps editing unavailable for a non-admin viewer', () => {
    const wrapper = mount(PrototypeDefinitionPanel, { props: { prototype, canEdit: false }, global: {
      directives: { loading: {} }, stubs: { 'el-dialog': DialogStub, 'el-button': ButtonStub, 'el-alert': SlotStub, 'el-checkbox': SlotStub, 'el-checkbox-group': SlotStub, 'el-input': InputStub, 'el-form': SlotStub, 'el-form-item': SlotStub },
    } })
    expect(wrapper.find('[data-testid="edit-prototype-definition"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
