<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowRight, CircleCheck, Document, Plus } from '@element-plus/icons-vue'
import { groupResumeSkills, requiresReview, normalizedReviewStatus, skillTestIdPart } from '@/features/resume/skillAudit'
import {
  normalizeResumeProficiency,
  resumeProficiencyLabel,
  resumeProficiencyOptions,
} from '@/features/resume/proficiency'
import type { ResumeEvidenceItem, ResumeSkill, ResumeSkillEvidenceGroups, ResumeSkillProficiency } from '@/types/domain'

const props = defineProps<{
  skills: ResumeSkill[]
  activeBlockId?: string | null
  saving?: boolean
}>()

const emit = defineEmits<{
  'update:skills': [skills: ResumeSkill[]]
  'confirm-all': [skills: ResumeSkill[]]
  locate: [blockIds: string[]]
}>()

function isSkillHighlighted(skill: ResumeSkill): boolean {
  if (!props.activeBlockId) return false
  return Boolean(skill.evidence_refs?.includes(props.activeBlockId))
}

const addingSkill = ref(false)
const evidenceDialogVisible = ref(false)
const selectedSkill = ref<ResumeSkill | null>(null)
const addedSkillName = ref('')
const addedProficiency = ref<ResumeSkillProficiency>('aware')
const addedProjectEvidence = ref('')
const expandedCategoryKeys = ref<Set<string>>(new Set())

const skillCategories = computed(() => groupResumeSkills(props.skills))

// Open the first category once skills arrive so the section never looks empty.
watch(
  skillCategories,
  (categories) => {
    if (expandedCategoryKeys.value.size === 0 && categories.length > 0) {
      expandedCategoryKeys.value = new Set([categories[0].key])
    }
  },
  { immediate: true },
)

function isCategoryExpanded(categoryKey: string): boolean {
  return expandedCategoryKeys.value.has(categoryKey)
}

function toggleCategory(categoryKey: string) {
  const nextKeys = new Set(expandedCategoryKeys.value)
  if (nextKeys.has(categoryKey)) {
    nextKeys.delete(categoryKey)
  } else {
    nextKeys.add(categoryKey)
  }
  expandedCategoryKeys.value = nextKeys
}

function evidenceGroups(skill: ResumeSkill): ResumeSkillEvidenceGroups {
  if (skill.evidence_groups) return skill.evidence_groups
  const evidenceItems = skill.evidence_items ?? []
  return {
    resume_evidence: evidenceItems.filter((item) => !item.project_id && !item.project_name),
    project_evidence: evidenceItems.filter((item) => Boolean(item.project_id || item.project_name)),
  }
}

function evidenceLabel(evidence: ResumeEvidenceItem): string {
  const projectName = evidence.project_name?.trim()
  return projectName ? `${projectName}：${evidence.description}` : evidence.description
}

function openEvidence(skill: ResumeSkill) {
  selectedSkill.value = skill
  evidenceDialogVisible.value = true
}

function confirmEvidence(evidence: ResumeEvidenceItem): ResumeEvidenceItem {
  return {
    ...evidence,
    verification_status: 'user_confirmed',
    strength_analysis: evidence.strength_analysis ? {
      ...evidence.strength_analysis,
      verification_status: 'user_confirmed',
    } : undefined,
  }
}

function confirmEvidenceGroups(groups: ResumeSkillEvidenceGroups | undefined): ResumeSkillEvidenceGroups | undefined {
  if (!groups) return undefined
  return {
    resume_evidence: groups.resume_evidence.map(confirmEvidence),
    project_evidence: groups.project_evidence.map(confirmEvidence),
  }
}

function confirmSkill(index?: number) {
  const updated = props.skills.map((skill, itemIndex): ResumeSkill => {
    if (index === undefined ? !requiresReview(skill) : itemIndex !== index) return skill
    return {
      ...skill,
      status: 'confirmed',
      review_status: 'confirmed',
      verification_status: 'user_confirmed',
      evidence_analysis: skill.evidence_analysis ? {
        ...skill.evidence_analysis,
        verification_status: 'user_confirmed',
      } : skill.evidence_analysis,
      evidence_items: skill.evidence_items?.map(confirmEvidence),
      evidence_groups: confirmEvidenceGroups(skill.evidence_groups),
    }
  })
  if (index === undefined) emit('confirm-all', updated)
  else emit('update:skills', updated)
}

function addSkill() {
  const name = addedSkillName.value.trim()
  const evidence = addedProjectEvidence.value.trim()
  if (!name || !evidence) return

  const skillId = `user_skill_${Date.now()}`
  emit('update:skills', [...props.skills, {
    id: skillId,
    name,
    original_mentions: [name],
    extraction_source: 'user',
    review_status: 'pending',
    level_basis: 'self_reported',
    proficiency: addedProficiency.value,
    level: resumeProficiencyLabel(addedProficiency.value),
    years: null,
    last_used: null,
    confidence: 1,
    evidence_strength: 0,
    evidence,
    status: 'pending',
    alignment_status: 'candidate',
    verification_status: 'self_reported',
    evidence_items: [{
      id: `evidence_${Date.now()}`,
      description: evidence,
      source_section: '用户补充',
      verification_status: 'self_reported',
    }],
    evidence_groups: {
      resume_evidence: [{
        id: `evidence_${Date.now()}`,
        description: evidence,
        source_section: '用户补充',
        verification_status: 'self_reported',
      }],
      project_evidence: [],
    },
  }])
  addedSkillName.value = ''
  addedProficiency.value = 'aware'
  addedProjectEvidence.value = ''
  addingSkill.value = false
}
</script>

<template>
  <section
    class="skill-audit"
    data-testid="resume-skill-audit"
  >
    <div class="audit-actions">
      <el-button size="small" type="success" plain :loading="saving" :disabled="!skills.some(requiresReview)"
        data-testid="confirm-all-resume-skills" @click="confirmSkill()">一键确认技能</el-button>
      <el-button
        type="primary"
        size="small"
        data-testid="add-resume-skill"
        @click="addingSkill = true"
      >
        <el-icon><Plus /></el-icon>添加技能
      </el-button>
    </div>

    <el-empty
      v-if="skills.length === 0"
      description="暂未识别到技能"
    />
    <div
      v-else
      class="skill-directory"
      data-testid="resume-skill-list"
    >
      <section
        v-for="category in skillCategories"
        :key="category.key"
        class="skill-category"
        :data-testid="`resume-skill-category-${skillTestIdPart(category.key)}`"
      >
        <button
          class="category-heading"
          type="button"
          :aria-expanded="isCategoryExpanded(category.key)"
          :data-testid="`toggle-resume-skill-category-${skillTestIdPart(category.key)}`"
          @click="toggleCategory(category.key)"
        >
          <div>
            <span class="category-kicker">SKILL GROUP</span>
            <h4>{{ category.label }}</h4>
          </div>
          <div class="category-meta">
            <span class="category-count">{{ category.skills.length }} 项</span>
            <el-icon class="category-toggle-icon" aria-hidden="true">
              <ArrowDown v-if="isCategoryExpanded(category.key)" />
              <ArrowRight v-else />
            </el-icon>
          </div>
        </button>
        <div
          v-show="isCategoryExpanded(category.key)"
          class="category-skills"
          :data-testid="`resume-skill-category-items-${skillTestIdPart(category.key)}`"
        >
          <article
            v-for="skill in category.skills"
            :key="skill.id ?? skill.name"
            class="skill-row"
            :class="{ 'evidence-hit': isSkillHighlighted(skill) }"
          >
          <div class="skill-main">
            <span class="skill-dot" aria-hidden="true" />
            <strong class="skill-name">{{ skill.name }}</strong>
          </div>
          <div class="skill-proficiency">
            <span>掌握程度</span>
            <el-tag
              size="small"
              effect="plain"
              :data-testid="`resume-skill-proficiency-${skillTestIdPart(skill.id ?? skill.name)}`"
            >
              {{ resumeProficiencyLabel(normalizeResumeProficiency(skill.proficiency)) }}
            </el-tag>
          </div>
          <div class="skill-actions">
            <el-button
              v-if="skill.evidence_refs?.length"
              size="small"
              text
              type="primary"
              :data-testid="`locate-resume-skill-${skillTestIdPart(skill.id ?? skill.name)}`"
              @click="emit('locate', skill.evidence_refs ?? [])"
            >定位</el-button>
            <el-button
              size="small"
              plain
              :data-testid="`open-resume-skill-evidence-${skillTestIdPart(skill.id ?? skill.name)}`"
              @click="openEvidence(skill)"
            ><el-icon><Document /></el-icon>证据</el-button>
            <el-button
              type="success"
              plain
              size="small"
              :disabled="normalizedReviewStatus(skill) === 'confirmed'"
              :data-testid="`confirm-resume-skill-${skillTestIdPart(skill.id ?? skill.name)}`"
              @click="confirmSkill(skills.indexOf(skill))"
            >
              <el-icon><CircleCheck /></el-icon>
              {{ normalizedReviewStatus(skill) === 'confirmed' ? '已确认' : '确认' }}
            </el-button>
          </div>
          </article>
        </div>
      </section>
    </div>

    <el-dialog
      v-model="evidenceDialogVisible"
      :title="selectedSkill ? `${selectedSkill.name} 的证据` : '技能证据'"
      width="min(620px, 92vw)"
      data-testid="resume-skill-evidence-dialog"
    >
      <template v-if="selectedSkill">
        <div class="evidence-summary">
          <span>技能证据</span>
          <strong>{{ selectedSkill.name }}</strong>
          <el-tag size="small" effect="plain">
            {{ resumeProficiencyLabel(normalizeResumeProficiency(selectedSkill.proficiency)) }}
          </el-tag>
        </div>
        <div class="evidence-grid">
          <section class="evidence-section">
            <header>
              <h4>简历证据</h4>
              <span>{{ evidenceGroups(selectedSkill).resume_evidence.length }} 条</span>
            </header>
            <p
              v-if="!evidenceGroups(selectedSkill).resume_evidence.length"
              class="evidence-empty"
            >暂无简历证据</p>
            <ul v-else>
              <li v-for="evidence in evidenceGroups(selectedSkill).resume_evidence" :key="evidence.id">
                <p>{{ evidenceLabel(evidence) }}</p>
              </li>
            </ul>
          </section>
          <section class="evidence-section">
            <header>
              <h4>项目佐证</h4>
              <span>{{ evidenceGroups(selectedSkill).project_evidence.length }} 条</span>
            </header>
            <p
              v-if="!evidenceGroups(selectedSkill).project_evidence.length"
              class="evidence-empty"
            >暂无项目佐证</p>
            <ul v-else>
              <li v-for="evidence in evidenceGroups(selectedSkill).project_evidence" :key="evidence.id">
                <p>{{ evidenceLabel(evidence) }}</p>
              </li>
            </ul>
          </section>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="addingSkill"
      title="添加技能"
      width="min(520px, 92vw)"
      data-testid="add-resume-skill-dialog"
    >
      <el-form label-position="top">
        <el-form-item label="技能名称" required>
          <el-input
            v-model="addedSkillName"
            data-testid="add-resume-skill-name"
            placeholder="例如：Java"
          />
        </el-form-item>
        <el-form-item label="掌握程度" required>
          <el-select
            v-model="addedProficiency"
            data-testid="add-resume-skill-proficiency"
          >
            <el-option
              v-for="option in resumeProficiencyOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="技能证据" required>
          <el-input
            v-model="addedProjectEvidence"
            type="textarea"
            :rows="4"
            data-testid="add-resume-skill-project-evidence"
            placeholder="说明你如何使用这项技能，以及具体职责或成果。"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addingSkill = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!addedSkillName.trim() || !addedProjectEvidence.trim()"
          data-testid="submit-add-resume-skill"
          @click="addSkill"
        >
          提交技能
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.skill-audit { display: grid; gap: 12px; }
.audit-actions { display: flex; justify-content: flex-end; }
.skill-directory { display: grid; gap: 12px; }
.skill-category { overflow: hidden; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-panel); transition: border-color .2s ease, box-shadow .2s ease; }
.skill-category:hover { border-color: #ccdfff; box-shadow: 0 6px 18px rgba(20, 64, 125, .05); }
.category-heading { display: flex; width: 100%; align-items: center; justify-content: space-between; min-height: 54px; padding: 10px 16px; border: 0; border-left: 3px solid var(--color-primary); background: linear-gradient(90deg, #f4f8ff 0%, #fbfdff 72%); color: inherit; cursor: pointer; text-align: left; }
.category-heading:hover { background: linear-gradient(90deg, #edf5ff 0%, #f8fbff 72%); }
.category-heading:focus-visible { outline: 2px solid var(--color-primary); outline-offset: -2px; }
.category-heading > div { display: grid; gap: 2px; }
.category-kicker { color: var(--color-primary); font-size: 10px; font-weight: 700; letter-spacing: .08em; }
.category-heading h4 { margin: 0; color: var(--color-text-primary); font-size: 15px; }
.category-meta { display: flex !important; align-items: center; gap: 10px; }
.category-count { padding: 3px 8px; border-radius: 12px; background: #eaf3ff; color: var(--color-primary); font-size: 12px; font-variant-numeric: tabular-nums; }
.category-toggle-icon { color: var(--color-primary); font-size: 16px; }
.skill-row { display: grid; grid-template-columns: minmax(220px, 440px) 142px auto; justify-content: start; align-items: center; gap: 18px; min-height: 64px; padding: 10px 16px; border-top: 1px solid var(--color-border); transition: background-color .18s ease; }
.skill-row:hover { background: #fbfdff; }
.skill-row.evidence-hit { background: rgba(0, 185, 239, 0.09); box-shadow: inset 3px 0 0 #00b9ef; }
.skill-main { display: flex; align-items: center; min-width: 0; gap: 10px; }
.skill-dot { width: 8px; height: 8px; flex: 0 0 auto; border-radius: 50%; background: var(--color-cyan); box-shadow: 0 0 0 4px rgba(0, 185, 239, .10); }
.skill-name { color: var(--color-text-primary); font-size: 15px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.skill-proficiency { display: flex; align-items: center; gap: 8px; color: var(--color-text-secondary); font-size: 12px; }
.skill-proficiency :deep(.el-tag) { min-width: 42px; justify-content: center; border-color: #9fc8ff; background: #f7fbff; color: var(--color-primary); }
.skill-actions { display: flex; flex: 0 0 auto; gap: 8px; }
.skill-actions :deep(.el-button) { min-width: 76px; }
.evidence-summary { display: flex; align-items: center; gap: 8px; margin: -6px 0 16px; padding: 10px 12px; border: 1px solid #dce8f8; border-radius: 8px; background: #f7fbff; color: var(--color-text-secondary); font-size: 12px; }
.evidence-summary strong { color: var(--color-text-primary); font-size: 15px; }
.evidence-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.evidence-section { min-height: 132px; padding: 14px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.evidence-section header { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-bottom: 9px; border-bottom: 1px solid var(--color-border); }
.evidence-section h4 { margin: 0; color: var(--color-text-primary); font-size: 14px; }
.evidence-section header span { color: var(--color-text-secondary); font-size: 12px; }
.evidence-section ul { display: grid; gap: 8px; margin: 12px 0 0; padding-left: 18px; color: var(--color-text-secondary); font-size: 13px; line-height: 1.6; }
.evidence-empty { margin: 20px 0 0; color: var(--color-text-secondary); font-size: 13px; text-align: center; }
@media (max-width: 640px) {
  .category-heading { padding: 10px 12px; }
  .skill-row { grid-template-columns: minmax(0, 1fr) auto; gap: 10px 12px; padding: 12px; }
  .skill-proficiency { grid-column: 1 / -1; }
  .skill-actions { grid-column: 1 / -1; }
  .evidence-grid { grid-template-columns: 1fr; }
}
</style>
