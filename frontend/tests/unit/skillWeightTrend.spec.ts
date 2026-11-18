import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { getRoleWeights, getSkillMarket, getWeightHistory, type MarketPoint, type RoleWeights } from '@/api/skillWeights'
import { marketChart } from '@/views/skill-weights/charts'
import GraphSkillWeights from '@/views/skill-weights/GraphSkillWeights.vue'

vi.mock('@/api/skillWeights', () => ({getRoleWeights:vi.fn(),getSkillMarket:vi.fn(),getWeightHistory:vi.fn()}))
const role = (id:string,weight:number): RoleWeights => ({
  role_id:id, role_name:id,graph_id:id+'v1',version:1,effective_from:null,total_weight:weight,has_pending_draft:false,
  skills:[{skill_id:id+'Python', name:'Python',weight,share:1,required_level:2,requirement_type:'required',evidence_ids:[]}],
})
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(getRoleWeights).mockImplementation(async id => role(id,id === '甲' ? .75 : .3))
  vi.mocked(getSkillMarket).mockImplementation(async (id,s) => ({role_id:id,skill_id:s,status:'no_data',points:[]}))
  vi.mocked(getWeightHistory).mockImplementation(async (_id,s) => ({skill_id:s,points:[]}))
})
it('resolves a shared skill through each selected role and avoids stale history reads', async () => {
  const wrapper=mount(GraphSkillWeights,{props:{roles:[{role_id:'甲',role_name:'甲'},{role_id:'乙',role_name:'乙'}],preferredRole:'',skillName:'Python'}})
  await flushPromises()
  expect(getRoleWeights).not.toHaveBeenCalled()
  await wrapper.get('[data-testid="trend-role"]').setValue('甲')
  await flushPromises()
  expect(getWeightHistory).toHaveBeenCalledWith('甲','甲Python')
  expect(wrapper.get('[data-testid="skill-weight-trend"]').text()).toContain('0.75')
  await wrapper.get('[data-testid="trend-role"]').setValue('乙')
  await flushPromises()
  expect(getSkillMarket).toHaveBeenCalledWith('乙','乙Python')
  expect(wrapper.get('[data-testid="skill-weight-trend"]').text()).toContain('乙 · Python')
  expect(wrapper.get('[data-testid="skill-weight-trend"]').text()).not.toContain('0.75')
  wrapper.unmount()
})
it('does not route an ambiguous or missing node name to a different skill',async () => {
  const wrapper=mount(GraphSkillWeights,{props:{roles:[{role_id:'甲',role_name:'甲'}],preferredRole:'甲',skillName:'C++'}})
  await flushPromises()
  expect(wrapper.text()).toContain('没有唯一对应技能')
  expect(getSkillMarket).not.toHaveBeenCalled()
})
it('distinguishes measured zero, gaps and sparse samples in the smoothed market series',() => {
  const point=(rate: number|null,sufficient:boolean):MarketPoint => ({rate,sufficient,period:'2026-Q1',mentions:0,sample_count:10,company_count:3,source_count:2,observation_only_count:0,evidence_ids:[]})
  const option=marketChart([point(0,true),point(null,false),point(.3,false),point(.8,true)])
  expect(option.series).toMatchObject([{connectNulls:false,data:[0,null,null,80]}, {data:[null,null,30,null]}])
})
