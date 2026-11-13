<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getPrototypeDefinitionHistory, updatePrototypeDefinition } from '@/api/rolePrototypes'
import type { PrototypeDefinition, PrototypeDefinitionField, PrototypeDefinitionRevision, RolePrototype } from '@/types/domain'

const props = defineProps<{ prototype: RolePrototype; canEdit: boolean }>()
const emit = defineEmits<{ updated: [value: RolePrototype] }>()
const fieldLabels: Record<PrototypeDefinitionField, string> = {
  role_name: '岗位名称', summary: '岗位定义说明', core_responsibilities: '核心职责',
  required_skills: '必备技能', preferred_skills: '加分技能', industry_scenarios: '典型行业应用场景',
}
const definition = computed<PrototypeDefinition>(() => props.prototype.definition ?? ({
  role_name: props.prototype.suggested_name, summary: '',
  core_responsibilities: props.prototype.responsibilities.map((item) => item.text),
  required_skills: [], preferred_skills: [],
  industry_scenarios: props.prototype.scenarios.map((item) => item.text),
}))
const unclassified = computed(() => props.prototype.unclassified_skills ?? props.prototype.capabilities)
const meta = computed(() => props.prototype.definition_meta ?? ({
  version: 0, manual_fields: [], updated_at: null, source_changed: false,
}))
const editVisible = ref(false)
const historyVisible = ref(false)
const saving = ref(false)
const historyLoading = ref(false)
const historyError = ref('')
const history = ref<PrototypeDefinitionRevision[]>([])
const editVersion = ref(0)
const resetFields = ref<PrototypeDefinitionField[]>([])
const form = reactive({
  role_name: '', summary: '', core_responsibilities: '', required_skills: '',
  preferred_skills: '', industry_scenarios: '',
})
function openEditor() {
  editVersion.value = meta.value.version
  resetFields.value = []
  form.role_name = definition.value.role_name
  form.summary = definition.value.summary
  form.core_responsibilities = definition.value.core_responsibilities.join('\n')
  form.required_skills = definition.value.required_skills.join('\n')
  form.preferred_skills = definition.value.preferred_skills.join('\n')
  form.industry_scenarios = definition.value.industry_scenarios.join('\n')
  editVisible.value = true
}
function lines(value: string) {
  return value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean)
}
async function saveDefinition() {
  const payload: PrototypeDefinition = {
    role_name: form.role_name.trim(), summary: form.summary.trim(),
    core_responsibilities: lines(form.core_responsibilities),
    required_skills: lines(form.required_skills), preferred_skills: lines(form.preferred_skills),
    industry_scenarios: lines(form.industry_scenarios),
  }
  if (!payload.role_name && !resetFields.value.includes('role_name')) {
    ElMessage.warning('请填写岗位名称')
    return
  }
  saving.value = true
  try {
    const updated = await updatePrototypeDefinition(props.prototype.id, payload, editVersion.value, resetFields.value)
    emit('updated', updated)
    editVisible.value = false
    ElMessage.success('岗位定义已保存')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '保存岗位定义失败')
  } finally {
    saving.value = false
  }
}
async function openHistory() {
  historyVisible.value = true
  historyLoading.value = true
  historyError.value = ''
  history.value = []
  try { history.value = await getPrototypeDefinitionHistory(props.prototype.id) }
  catch (error) { historyError.value = error instanceof Error ? error.message : '版本历史加载失败' }
  finally { historyLoading.value = false }
}
</script>

<template>
  <section class="definition-panel" :data-testid="'prototype-definition-' + prototype.id">
    <div class="definition-header">
      <div><h4>岗位定义</h4><p>来源内容与人工优化分开记录；未明确分类的能力不会自动标为必备或加分。</p></div>
      <div class="definition-actions">
        <el-button size="small" @click="openHistory">版本历史</el-button>
        <el-button v-if="canEdit" size="small" type="primary" data-testid="edit-prototype-definition" @click="openEditor">人工优化</el-button>
      </div>
    </div>
    <el-alert v-if="meta.source_changed" type="warning" :closable="false" show-icon title="来源已变化，显示最新来源；已保存的人工字段仍保留。" />
    <div class="definition-grid">
      <div><strong>岗位名称</strong><p>{{ definition.role_name || '待补充' }}</p></div>
      <div><strong>岗位定义说明</strong><p>{{ definition.summary || '待人工补充' }}</p></div>
      <div><strong>核心职责</strong><ul v-if="definition.core_responsibilities.length"><li v-for="value in definition.core_responsibilities" :key="value">{{ value }}</li></ul><p v-else>暂无，待补充</p></div>
      <div><strong>必备技能</strong><ul v-if="definition.required_skills.length"><li v-for="value in definition.required_skills" :key="value">{{ value }}</li></ul><p v-else>尚未分类，待人工确认</p></div>
      <div><strong>加分技能</strong><ul v-if="definition.preferred_skills.length"><li v-for="value in definition.preferred_skills" :key="value">{{ value }}</li></ul><p v-else>尚未分类，待人工确认</p></div>
      <div><strong>典型行业应用场景</strong><ul v-if="definition.industry_scenarios.length"><li v-for="value in definition.industry_scenarios" :key="value">{{ value }}</li></ul><p v-else>来源暂无，待人工补充</p></div>
    </div>
    <p v-if="unclassified.length" class="definition-note">待分类能力：{{ unclassified.map((item) => item.text).join('、') }}</p>
    <p class="definition-note">
      {{ meta.version ? '定义版本 ' + meta.version : '基于最新来源的初始定义' }}
      <template v-if="meta.manual_fields.length"> · 人工优化：{{ meta.manual_fields.map((field) => fieldLabels[field]).join('、') }}</template>
    </p>

    <el-dialog v-model="editVisible" title="人工优化岗位定义" width="min(680px, 92vw)" append-to-body>
      <p>每行填写一项。人工内容是待核验的岗位定义，不会自动成为原始证据。</p>
      <el-form label-position="top">
        <el-form-item label="岗位名称" required><el-input v-model="form.role_name" data-testid="prototype-role-name" maxlength="120" /></el-form-item>
        <el-form-item label="岗位定义说明"><el-input v-model="form.summary" data-testid="prototype-summary" type="textarea" :rows="2" maxlength="2000" /></el-form-item>
        <el-form-item label="核心职责"><el-input v-model="form.core_responsibilities" data-testid="prototype-responsibilities" type="textarea" :rows="3" placeholder="每行一项" /></el-form-item>
        <el-form-item label="必备技能"><el-input v-model="form.required_skills" data-testid="prototype-required" type="textarea" :rows="3" placeholder="每行一项" /></el-form-item>
        <el-form-item label="加分技能"><el-input v-model="form.preferred_skills" data-testid="prototype-preferred" type="textarea" :rows="3" placeholder="每行一项" /></el-form-item>
        <el-form-item label="典型行业应用场景"><el-input v-model="form.industry_scenarios" data-testid="prototype-scenarios" type="textarea" :rows="3" placeholder="每行一项" /></el-form-item>
        <el-form-item v-if="meta.manual_fields.length" label="恢复跟随最新来源">
          <el-checkbox-group v-model="resetFields"><el-checkbox v-for="field in meta.manual_fields" :key="field" :value="field">{{ fieldLabels[field] }}</el-checkbox></el-checkbox-group>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="editVisible = false">取消</el-button><el-button type="primary" :loading="saving" data-testid="save-prototype-definition" @click="saveDefinition">保存定义</el-button></template>
    </el-dialog>

    <el-dialog v-model="historyVisible" title="岗位定义版本历史" width="min(680px, 92vw)" append-to-body>
      <div v-loading="historyLoading">
        <p v-if="historyError">{{ historyError }}</p>
        <p v-else-if="!history.length && !historyLoading">暂无已保存的版本。</p>
        <details v-for="revision in history" :key="revision.version" class="revision">
          <summary>v{{ revision.version }} · {{ revision.action === 'source_refresh' ? '来源更新' : '人工优化' }} · {{ revision.actor_name || '系统' }} · {{ revision.created_at }}</summary>
          <p>岗位：{{ revision.definition.role_name }}</p><p>说明：{{ revision.definition.summary || '未填写' }}</p>
          <p>核心职责：{{ revision.definition.core_responsibilities.join('、') || '未填写' }}</p>
          <p>必备技能：{{ revision.definition.required_skills.join('、') || '未填写' }}</p>
          <p>加分技能：{{ revision.definition.preferred_skills.join('、') || '未填写' }}</p>
          <p>行业场景：{{ revision.definition.industry_scenarios.join('、') || '未填写' }}</p>
        </details>
      </div>
    </el-dialog>
  </section>
</template>

<style scoped>
.definition-panel { margin: 12px 0; padding: 14px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.definition-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.definition-header h4 { margin: 0; }
.definition-header p, .definition-note { color: var(--color-text-secondary); font-size: 12px; line-height: 1.5; }
.definition-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.definition-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.definition-grid > div { padding: 10px; background: #f8fafc; border-radius: 6px; overflow-wrap: anywhere; }
.definition-grid p, .definition-grid ul { margin: 5px 0 0; color: var(--color-text-secondary); font-size: 13px; line-height: 1.5; }
.definition-grid ul { padding-left: 20px; }
.revision { padding: 8px 0; border-bottom: 1px solid var(--color-border); }
.revision summary { cursor: pointer; }
@media (max-width: 700px) { .definition-header { flex-direction: column; } .definition-grid { grid-template-columns: 1fr; } }
</style>
