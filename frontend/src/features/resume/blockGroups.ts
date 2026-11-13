import type { ResumeTextBlock } from '@/types/domain'

const SECTION_HEADING =
  /^(基本信息|个人信息|联系方式|求职意向|教育(?:背景|经历)?|专业技能|技能(?:特长)?|项目(?:经历|经验|实践)|工作经历|实习经历|校园经历|获奖(?:情况)?|证书|荣誉|自我评价|其他)\s*[:：]?$/

export interface BlockGroup {
  key: string
  title: string
  blocks: ResumeTextBlock[]
}

/**
 * Group flat source blocks by resume section headings.
 *
 * Blocks before the first recognised heading are collected under「开头」so no
 * line is ever hidden. Headings themselves become group titles instead of rows.
 */
export function groupBlocks(blocks: ResumeTextBlock[]): BlockGroup[] {
  const groups: BlockGroup[] = []
  let current: BlockGroup = { key: 'intro', title: '开头', blocks: [] }

  for (const block of blocks) {
    if (SECTION_HEADING.test(block.text.trim())) {
      if (current.blocks.length) groups.push(current)
      current = {
        key: block.block_id,
        title: block.text.trim().replace(/[:：]\s*$/, ''),
        blocks: [],
      }
      continue
    }
    current.blocks.push(block)
  }
  if (current.blocks.length) groups.push(current)
  return groups
}

/** Page separators are only useful when the source spans multiple pages. */
export function pageBreakBefore(blocks: ResumeTextBlock[], index: number): number | null {
  if (index <= 0) return null
  const current = blocks[index]?.page_index
  const previous = blocks[index - 1]?.page_index
  if (current === null || current === undefined) return null
  if (previous === null || previous === undefined) return null
  return current !== previous ? current : null
}
