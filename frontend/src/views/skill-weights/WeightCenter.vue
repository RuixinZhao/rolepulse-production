<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import { getKnowledgeGraph } from '@/api/graph'
import { listWeightRoles, getRoleWeights, publishWeights, type RoleWeights, type WeightRole, type WeightPublish } from '@/api/skillWeights'
import type { EvidenceRecord } from '@/types/knowledgeGraph'
import { percentLabel, rawLabel } from './charts'
import SkillWeightTrend from './SkillWeightTrend.vue'

const route = useRoute()
const roles = ref<WeightRole[]>([])
const roleId = ref('')
const snap = ref<RoleWeights | null>(null)
const selected = ref('')
const edits = ref<Record<string, string>>({})
const reason = ref('')
const refs = ref<Record<string, string[]>>({})
const evidence = ref<EvidenceRecord[]>([])
const error = ref('')
const sourcesError = ref('')
const status = ref('')
const busy = ref(false)
const saving = ref(false)
const refresh = ref(0)
const selectedSkill = computed(() => snap.value?.skills.find(s => s.skill_id === selected.value))
function draftValue(id: string, original: number) {
  return edits.value[id] ?? String(original)
}
function numberFor(id: string, original: number) {
  const value = draftValue(id, original).trim()
  return value === '' ? NaN : Number(value)
}
const changes = computed(() => (snap.value?.skills ?? []).filter(
  skill => numberFor(skill.skill_id, skill.weight) !== skill.weight,
))
const newTotal = computed(() => (snap.value?.skills ?? []).reduce(
  (sum, skill) => sum + numberFor(skill.skill_id, skill.weight), 0,
))
const valid = computed(() => {
  if (!snap.value || snap.value.has_pending_draft || sourcesError.value || busy.value) return false
  if (changes.value.length < 1 || changes.value.length > 50 || !reason.value.trim()) return false
  if (!Number.isFinite(newTotal.value) || newTotal.value <= 0) return false
  return changes.value.every(skill => {
    const weight = numberFor(skill.skill_id, skill.weight)
    return Number.isFinite(weight) && weight >= 0 && weight <= 1 && refs.value[skill.skill_id]?.length
  })
})
const sourceLabels = computed(() => new Map(evidence.value.map(item => [item.id, item])))
const errText = (error: unknown, fallback: string) => error instanceof Error ? error.message : fallback
async function loadRoles() {
  busy.value = true
  error.value = ''
  try {
    roles.value = (await listWeightRoles()).items
    const requested = route.query.role
    roleId.value = roles.value.find(item => item.role_id === requested)?.role_id ?? roles.value[0]?.role_id ?? ''
  } catch (cause) {
    error.value = errText(cause, '岗位列表获取失败')
  } finally {
    busy.value = false
  }
}
watch([roleId, refresh], async ([id], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  snap.value = null
  selected.value = ''
  edits.value = {}
  refs.value = {}
  reason.value = ''
  evidence.value = []
  sourcesError.value = ''
  error.value = ''
  busy.value = Boolean(id)
  if (!id) return
  try {
    const data = await getRoleWeights(id)
    if (!current) return
    snap.value = data
    refs.value = Object.fromEntries(data.skills.map(skill => [skill.skill_id, []]))
    try {
      const graph = await getKnowledgeGraph(data.graph_id)
      if (current) evidence.value = graph.evidences
    } catch (cause) {
      if (current) sourcesError.value = errText(cause, '关联证据原文读取失败')
    }
  } catch (cause) {
    if (current) error.value = errText(cause, '岗位权重读取失败')
  } finally {
    if (current) busy.value = false
  }
})
function retry() {
  if (roleId.value) refresh.value++
  else void loadRoles()
}
async function changeRole(id: string) {
  if (id === roleId.value || saving.value) return
  if (changes.value.length) {
    try {
      await ElMessageBox.confirm('切换岗位会放弃未发布的权重调整。', '切换岗位', {
        confirmButtonText: '切换岗位', cancelButtonText: '继续编辑',
      })
    } catch {
      return
    }
  }
  status.value = ''
  roleId.value = id
}
async function publish() {
  const data = snap.value
  if (!data || !valid.value || saving.value) return
  const payload: WeightPublish = {
    expected_graph_id: data.graph_id,
    reason: reason.value.trim(),
    changes: changes.value.map(skill => ({
      skill_id: skill.skill_id,
      weight: numberFor(skill.skill_id, skill.weight),
      evidence_ids: [...refs.value[skill.skill_id]],
    })),
  }
  const diff = changes.value.map(skill => (
    skill.name + '：' + rawLabel(skill.weight) + ' → ' + rawLabel(numberFor(skill.skill_id, skill.weight))
  )).join('；')
  saving.value = true
  try {
    try {
      await ElMessageBox.confirm('将在“' + data.role_name + '”的 v' + data.version + ' 基础上发布。' + diff, '确认发布权重', {
        type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '继续编辑',
      })
    } catch {
      return
    }
    error.value = ''
    status.value = ''
    const result = await publishWeights(data.role_id, payload)
    const entry = roles.value.find(item => item.role_id === result.role_id)
    if (entry) {
      entry.version = result.version
      entry.graph_id = result.graph_id
    }
    status.value = ['已发布“' + result.role_name + '” v' + result.version, ...(result.warnings ?? [])].join(' · ')
    refresh.value++
  } catch (cause) {
    error.value = errText(cause, '发布失败，请检查最新版本后重试')
  } finally {
    saving.value = false
  }
}
onMounted(loadRoles)
</script>
<template>
  <main class="weight-center">
    <header>
      <h1>技能权重动态更新中心</h1>
      <label>已发布岗位
        <el-select
          :model-value="roleId"
          filterable
          :disabled="saving"
          aria-label="已发布岗位"
          data-testid="weight-role"
          @update:model-value="changeRole"
        >
          <el-option
            v-for="r in roles"
            :key="r.role_id"
            :value="r.role_id"
            :label="r.role_name"
          />
        </el-select>
      </label>
    </header>
    <p
      v-if="status"
      role="status"
      class="success"
    >
      {{ status }}
    </p>
    <p
      v-if="error"
      role="alert"
    >
      {{ error }} <button
        type="button"
        @click="retry"
      >
        重新加载最新版本
      </button>
    </p>
    <p
      v-if="busy && !snap"
      role="status"
    >
      正在读取岗位权重…
    </p>
    <p v-else-if="!error && !snap && !roles.length">
      暂无已发布岗位。
    </p>
    <template v-if="snap">
      <div class="sheet">
        <h2>{{ snap.role_name }} <small>已发布 v{{ snap.version }}</small></h2>
        <p>占比按本技能权重除以该岗位所有技能权重之和计算。</p>
        <p
          v-if="snap.has_pending_draft"
          class="notice"
        >
          该岗位有待处理草稿，请先在图谱治理中处理，再调整权重。 <RouterLink :to="{name:'graphGovernance'}">
            打开图谱治理
          </RouterLink>
        </p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>技能</th><th>要求</th><th>正式权重</th><th>岗位内占比</th><th>拟定权重</th><th v-if="changes.length">
                  调整后占比
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="s in snap.skills"
                :key="s.skill_id"
              >
                <td>
                  <button
                    class="link"
                    type="button"
                    :aria-label="'查看'+s.name+'的趋势'"
                    @click="selected = s.skill_id"
                  >
                    {{ s.name }}
                  </button>
                </td>
                <td>{{ s.requirement_type === 'required' ? '必备' : '加分' }} · L{{ s.required_level }}</td>
                <td>{{ rawLabel(s.weight) }}</td><td>{{ percentLabel(s.share) }}</td>
                <td>
                  <input
                    type="number"
                    min="0"
                    max="1"
                    step="0.01"
                    :data-testid="'edit-weight-'+s.skill_id"
                    :aria-label="s.name+'拟定权重'"
                    :value="draftValue(s.skill_id,s.weight)"
                    :disabled="saving || snap.has_pending_draft"
                    @input="edits[s.skill_id] = ($event.target as HTMLInputElement).value"
                  >
                </td>
                <td v-if="changes.length">
                  {{ Number.isFinite(newTotal) && newTotal > 0 ? percentLabel(numberFor(s.skill_id,s.weight)/newTotal) : '—' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!snap.skills.length">
          这个岗位尚无已发布的技能要求。
        </p>
      </div>
      <div
        v-if="selectedSkill"
        class="sheet"
      >
        <SkillWeightTrend
          :skill="selectedSkill"
          :snapshot="snap"
        />
      </div>
      <form
        v-if="changes.length"
        class="sheet"
        @submit.prevent="publish"
      >
        <h2>发布 {{ changes.length }} 项调整</h2>
        <p
          v-if="changes.length > 50"
          role="alert"
        >
          请分批发布，每次最多 50 项。
        </p>
        <p
          v-if="sourcesError"
          role="alert"
        >
          {{ sourcesError }}。 <button type="button" @click="retry">重新加载证据</button>
        </p>
        <fieldset
          v-for="s in changes"
          :key="s.skill_id"
          :disabled="saving"
        >
          <legend>{{ s.name }} · 选择本次调整依据</legend>
          <p v-if="!s.evidence_ids.length">
            该技能缺少可引用证据，请先补证。
          </p>
          <label
            v-for="ev in s.evidence_ids"
            :key="ev"
            class="evidence"
          >
            <input
              v-model="refs[s.skill_id]"
              type="checkbox"
              :value="ev"
            >
            <span>{{ sourceLabels.get(ev)?.excerpt || ev }} <small>{{ sourceLabels.get(ev)?.company }} {{ ev }}</small></span>
          </label>
        </fieldset>
        <label>调整理由<textarea
          v-model="reason"
          required
          maxlength="500"
          :disabled="saving"
          rows="3"
          data-testid="weight-reason"
        /></label>
        <el-button
          native-type="submit"
          type="primary"
          :disabled="!valid || saving"
          :loading="saving"
          data-testid="publish-weights"
        >
          审核并发布
        </el-button>
      </form>
    </template>
  </main>
</template>
<style scoped>
.weight-center {max-width:1220px;margin:auto;display:grid;gap:16px;color:#172b4d;}
header,.sheet {background:#fff;border:1px solid #dfe6ed;border-radius:8px;padding:18px;} header {display:flex;gap:16px;align-items:center;justify-content:space-between;flex-wrap:wrap;}
h1,h2,p {margin:0;} h1 {font-size:22px;} h2 {font-size:17px;} h2 small {font-size:12px;padding-left:8px;color:#63758b;}
label {display:grid; gap:6px;} header label {min-width:min(300px,100%);} .sheet {display:grid;gap:12px;min-width:0;} .sheet p {color:#54687c;}
.table-wrap {overflow:auto;} table {border-collapse:collapse;width:100%;font-size:14px;text-align:left;} th,td {padding:8px 12px;border-bottom:1px solid #e2e9f1;white-space:nowrap;}
th {background:#f4f7fb;} input[type=number],textarea {border:1px solid #c4cfdd;border-radius:5px;padding:7px;font:inherit;}
input[type=number] {width:5.5em;} .link {background:none;color:#005dbd;border:0;cursor:pointer;padding:7px 0;text-align:left;font:inherit;}
fieldset {border:1px solid #dce5ef;max-height:230px;overflow:auto;} .evidence {display:flex;gap:8px;align-items:flex-start;padding:5px;} .evidence small {color:#60758a;}
form .el-button {justify-self:start;} .notice {background:#fff7e6;padding:8px;} .success {color:#087b54;}
</style>
