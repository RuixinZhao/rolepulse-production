export interface QualityInputs {
  anchorCoverage: number
  reviewProgress: number
  unclassified: number
  blocks: number
}

/**
 * Single, explainable quality score for the review header.
 *
 * Weights are deliberately simple so the number can be defended in a demo:
 * evidence anchoring matters most, then how much the user has confirmed, then
 * how little source text was left unclassified.
 */
export function qualityScore({ anchorCoverage, reviewProgress, unclassified, blocks }: QualityInputs): number {
  const unclassifiedRatio = blocks > 0 ? unclassified / blocks : 0
  const score = anchorCoverage * 0.55 + reviewProgress * 0.3 + (1 - unclassifiedRatio) * 100 * 0.15
  return Math.max(0, Math.min(100, Math.round(score)))
}

export function ratio(part: number, total: number): number {
  if (total <= 0) return 100
  return Math.round((part / total) * 100)
}
