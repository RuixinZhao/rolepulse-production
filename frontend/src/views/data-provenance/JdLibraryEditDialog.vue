<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { editLibraryJd } from '@/api/jdLibrary'
import type { JdEditField, JdLibraryEdit, JdLibraryRecord } from '@/types/jdLibrary'
import { jdLibraryCopy as text } from './copy'

const props = defineProps<{ record: JdLibraryRecord }>()
const emit = defineEmits<{ close: []; refresh: []; saved: [] }>()
const fields: JdEditField[] = ['title', 'company', 'city']
const values = reactive<Record<JdEditField, string>>({
  title: props.record.title,
  company: props.record.company ?? '',
  city: props.record.city ?? '',
})
const reason = ref('')
const saving = ref(false)
const error = ref('')
const changes = computed(() => {
  const result: JdLibraryEdit['changes'] = {}
  for (const field of fields) {
    const value = values[field].trim()
    if (value !== (props.record[field] ?? '').trim()) result[field] = value
  }
  return result
})
const canSave = computed(() => {
  const updates = Object.values(changes.value)
  return updates.length > 0 && updates.every((value) => value.length > 0 && value.length <= 200)
    && Boolean(reason.value.trim())
})

async function save() {
  if (!canSave.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    const result = await editLibraryJd(props.record.record_id, {
      changes: changes.value,
      edit_version: props.record.edit_version,
      reason: reason.value.trim(),
    })
    ElMessage.success(result.changed ? text.editSaved : text.editNoChange)
    emit('saved')
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : text.editError
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="true"
    :title="text.editTitle"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    width="min(90vw, 480px)"
    data-testid="jd-library-edit-dialog"
    @close="emit('close')"
  >
    <el-form
      label-position="top"
      @submit.prevent="save"
    >
      <el-form-item
        v-for="field in fields"
        :key="field"
        :label="text.editFields[field]"
      >
        <el-input
          v-model="values[field]"
          :disabled="saving"
          :maxlength="200"
          :data-testid="`jd-library-edit-${field}`"
        />
      </el-form-item>
      <el-form-item
        :label="text.editReason"
        required
      >
        <el-input
          v-model="reason"
          type="textarea"
          :disabled="saving"
          :maxlength="200"
          data-testid="jd-library-edit-reason"
        />
      </el-form-item>
      <el-alert
        v-if="error"
        :title="error"
        :closable="false"
        type="error"
        data-testid="jd-library-edit-error"
      />
    </el-form>
    <template #footer>
      <el-button
        v-if="error"
        data-testid="jd-library-edit-refresh"
        @click="emit('refresh')"
      >
        {{ text.editReload }}
      </el-button>
      <el-button
        :disabled="saving"
        data-testid="jd-library-edit-cancel"
        @click="emit('close')"
      >
        {{ text.cancel }}
      </el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="!canSave"
        data-testid="jd-library-edit-save"
        @click="save"
      >
        {{ text.editSave }}
      </el-button>
    </template>
  </el-dialog>
</template>
