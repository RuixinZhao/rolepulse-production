<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getRoleWeights, type RoleWeights } from '@/api/skillWeights'
import SkillWeightTrend from './SkillWeightTrend.vue'

const props = defineProps<{
  roles: { role_id: string; role_name: string }[]
  preferredRole: string
  skillName?: string
  skillId?: string
}>()
const role = ref('')
const selected = ref('')
const snapshot = ref<RoleWeights | null>(null)
const loading = ref(false)
const error = ref('')
const reload = ref(0)
const choice = computed(() => snapshot.value?.skills.find(s => s.skill_id === selected.value))
watch(() => [props.roles.map(r => r.role_id).join('|'), props.preferredRole, props.skillName] as const, () => {
  const preferred = props.roles.find(r => r.role_id === props.preferredRole)
  role.value = preferred?.role_id ?? (props.roles.length === 1 ? props.roles[0].role_id : '')
}, { immediate: true })
watch([role, reload], ([id], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  snapshot.value = null
  selected.value = ''
  error.value = ''
  loading.value = Boolean(id)
  if (id) void getRoleWeights(id).then(value => { if (current) snapshot.value = value }).catch(e => {
    if (current) error.value = e instanceof Error ? e.message : '岗位权重读取失败'
  }).finally(() => { if (current) loading.value = false })
}, { immediate: true })
watch(() => [snapshot.value, props.skillId, props.skillName] as const, ([data, id, name]) => {
  selected.value = ''
  if (!data) return
  if (id && data.skills.some(s => s.skill_id === id)) {
    selected.value = id
    return
  }
  if (!name) return
  const normalize = (s: string) => s.normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')
  const matches = data.skills.filter(s => normalize(s.name) === normalize(name))
  if (matches.length === 1) selected.value = matches[0].skill_id
}, { immediate: true })
</script>
<template>
  <section
    class="weight-box"
    data-testid="graph-skill-weights"
  >
    <h3>岗位技能动态</h3>
    <label v-if="roles.length > 1">关联岗位
      <select
        v-model="role"
        data-testid="trend-role"
        aria-label="查看哪个岗位的技能趋势"
      >
        <option
          value=""
          disabled
        >选择岗位</option>
        <option
          v-for="r in roles"
          :key="r.role_id"
          :value="r.role_id"
        >{{ r.role_name }}</option>
      </select>
    </label>
    <p
      v-if="loading"
      role="status"
    >
      正在读取已发布岗位…
    </p>
    <p
      v-else-if="error"
      role="alert"
    >
      {{ error }} <button
        type="button"
        @click="reload++"
      >
        重试
      </button>
    </p>
    <template v-else-if="snapshot">
      <label>已发布技能
        <select
          v-model="selected"
          data-testid="trend-skill"
        >
          <option
            value=""
            disabled
          >选择技能</option>
          <option
            v-for="s in snapshot.skills"
            :key="s.skill_id"
            :value="s.skill_id"
          >{{ s.name }}</option>
        </select>
      </label>
      <p v-if="(skillName || skillId) && !choice">
        该节点在所选岗位的已发布要求中没有唯一对应技能。
      </p>
      <SkillWeightTrend
        v-if="choice"
        :snapshot="snapshot"
        :skill="choice"
      />
    </template>
    <p v-else-if="!roles.length">
      暂无可关联的岗位。
    </p>
  </section>
</template>
<style scoped>
.weight-box {border:1px solid #cedff3; border-radius:8px;padding:14px;display:grid;gap:12px; min-width:0;background:#fbfdff;}
.weight-box h3,.weight-box p {margin:0;} label {display:flex;align-items:center;gap:10px;font-size:13px;}
select {min-width:0;max-width:100%;flex:1;border:1px solid #cad7e4;border-radius:5px;padding:6px;background:white;color:inherit;min-height:36px;}
</style>
