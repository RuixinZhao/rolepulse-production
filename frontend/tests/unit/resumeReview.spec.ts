import { describe, expect, it } from 'vitest'
import { groupBlocks, pageBreakBefore } from '@/features/resume/blockGroups'
import { qualityScore, ratio } from '@/features/resume/quality'
import type { ResumeTextBlock } from '@/types/domain'

const block = (id: string, line: number, text: string, page = 0): ResumeTextBlock => ({
  block_id: id,
  line,
  text,
  page_index: page,
})

describe('resume block grouping', () => {
  it('groups blocks by recognised section headings without dropping lines', () => {
    const blocks = [
      block('b1', 1, '张伟'),
      block('b2', 2, '求职意向：AI 应用开发工程师'),
      block('b3', 3, '教育背景'),
      block('b4', 4, '西安电子科技大学 计算机科学与技术'),
      block('b5', 5, '项目经历'),
      block('b6', 6, '企业知识库问答系统'),
    ]

    const groups = groupBlocks(blocks)

    expect(groups.map((group) => group.title)).toEqual(['开头', '教育背景', '项目经历'])
    expect(groups.map((group) => group.blocks.length)).toEqual([2, 1, 1])
    expect(groups.flatMap((group) => group.blocks).map((item) => item.block_id)).toEqual([
      'b1',
      'b2',
      'b4',
      'b6',
    ])
  })

  it('keeps a trailing section with no content out of the view', () => {
    const groups = groupBlocks([block('b1', 1, '项目经历')])
    expect(groups).toEqual([])
  })

  it('reports a page break only when the page actually changes', () => {
    const blocks = [
      block('b1', 1, '第一页', 0),
      block('b2', 2, '同一页', 0),
      block('b3', 3, '第二页', 1),
      { ...block('b4', 4, '未知页'), page_index: null },
    ]

    expect(pageBreakBefore(blocks, 0)).toBeNull()
    expect(pageBreakBefore(blocks, 1)).toBeNull()
    expect(pageBreakBefore(blocks, 2)).toBe(1)
    expect(pageBreakBefore(blocks, 3)).toBeNull()
  })
})

describe('resume quality score', () => {
  it('is 100 when everything is anchored, confirmed and classified', () => {
    expect(
      qualityScore({ anchorCoverage: 100, reviewProgress: 100, unclassified: 0, blocks: 10 }),
    ).toBe(100)
  })

  it('drops when anchors or confirmations are missing', () => {
    const weak = qualityScore({ anchorCoverage: 40, reviewProgress: 0, unclassified: 5, blocks: 10 })
    const strong = qualityScore({ anchorCoverage: 90, reviewProgress: 60, unclassified: 1, blocks: 10 })

    expect(weak).toBeLessThan(strong)
    expect(weak).toBeGreaterThanOrEqual(0)
  })

  it('never exceeds the 0-100 range', () => {
    expect(qualityScore({ anchorCoverage: 100, reviewProgress: 100, unclassified: 0, blocks: 1 })).toBeLessThanOrEqual(100)
    expect(qualityScore({ anchorCoverage: 0, reviewProgress: 0, unclassified: 50, blocks: 10 })).toBeGreaterThanOrEqual(0)
  })

  it('treats an empty item set as complete', () => {
    expect(ratio(0, 0)).toBe(100)
    expect(ratio(3, 4)).toBe(75)
  })
})
