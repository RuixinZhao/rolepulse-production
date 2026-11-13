export interface PageSlice<T> {
  items: T[]
  page: number
  pageSize: number
  total: number
  start: number
  end: number
}

export function getPageSlice<T>(items: readonly T[], page: number, pageSize: number): PageSlice<T> {
  const total = items.length
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const normalizedPage = Math.min(Math.max(1, page), totalPages)
  const startIndex = (normalizedPage - 1) * pageSize
  const pageItems = items.slice(startIndex, startIndex + pageSize)

  return {
    items: pageItems,
    page: normalizedPage,
    pageSize,
    total,
    start: total === 0 ? 0 : startIndex + 1,
    end: startIndex + pageItems.length,
  }
}
