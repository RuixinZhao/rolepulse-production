import { describe, expect, it } from 'vitest'
import { createNebulaLayout, nebulaColor } from '@/components/graph/nebulaLayout'
import type { UnifiedKnowledgeGraph } from '@/views/graph/unifiedKnowledgeGraph'

const graph: UnifiedKnowledgeGraph = {
  nodes: [
    { id: 'skill:python', label: 'Python', kind: 'skill', graphIds: ['g1', 'g2'], sourceIds: ['s0'], records: [] },
    { id: 'role:backend', label: '后端工程师', kind: 'role', graphIds: ['g1'], sourceIds: ['r1'], records: [] },
    { id: 'role:algorithm', label: '算法工程师', kind: 'role', graphIds: ['g2'], sourceIds: ['r2'], records: [] },
    { id: 'skill:database', label: '数据库', kind: 'skill', graphIds: ['g1'], sourceIds: ['s1'], records: [] },
    { id: 'skill:pytorch', label: 'PyTorch', kind: 'skill', graphIds: ['g2'], sourceIds: ['s2'], records: [] },
  ],
  edges: [
    { id: 'e1', source: 'role:backend', target: 'skill:python', kind: 'requirement', graphIds: ['g1'], evidenceIds: [], records: [] },
    { id: 'e2', source: 'role:algorithm', target: 'skill:python', kind: 'requirement', graphIds: ['g2'], evidenceIds: [], records: [] },
    { id: 'e3', source: 'role:backend', target: 'skill:database', kind: 'requirement', graphIds: ['g1'], evidenceIds: [], records: [] },
    { id: 'e4', source: 'role:algorithm', target: 'skill:pytorch', kind: 'requirement', graphIds: ['g2'], evidenceIds: [], records: [] },
  ],
  roleNodeIdByGraphId: { g1: 'role:backend', g2: 'role:algorithm' },
}

function distance(
  left: { x: number; y: number; z: number },
  right: { x: number; y: number; z: number },
) {
  return Math.hypot(left.x - right.x, left.y - right.y, left.z - right.z)
}

describe('nebula layout', () => {
  it('uses only existing graph nodes and produces deterministic panorama positions', () => {
    const first = createNebulaLayout(graph)
    const second = createNebulaLayout(graph)

    expect(first).toEqual(second)
    expect(Object.keys(first).sort()).toEqual(graph.nodes.map((node) => node.id).sort())
    Object.values(first).forEach((position) => {
      expect(Number.isFinite(position.x)).toBe(true)
      expect(Number.isFinite(position.y)).toBe(true)
      expect(Number.isFinite(position.z)).toBe(true)
    })
  })

  it('places roles on an inner sphere and skills on a wider 3D shell', () => {
    const positions = createNebulaLayout(graph)
    const role = positions['role:backend']
    const skill = positions['skill:python']

    expect(Math.hypot(role.x, role.y, role.z)).toBeLessThan(300)
    expect(Math.hypot(skill.x, skill.y, skill.z)).toBeGreaterThan(450)
    expect(distance(role, skill)).toBeGreaterThan(0)
  })

  it('keeps semantic colors stable while providing distinct dark and light palettes', () => {
    expect(['#00e5ff', '#2f8cff', '#31e6b1']).toContain(nebulaColor(graph.nodes[1], 'dark'))
    expect(['#006fd6', '#008ba5', '#007d69']).toContain(nebulaColor(graph.nodes[1], 'light'))
    expect(nebulaColor(graph.nodes[0])).toBe(nebulaColor(graph.nodes[0]))
    expect(nebulaColor(graph.nodes[0], 'light')).not.toBe(nebulaColor(graph.nodes[0], 'dark'))
  })
})
