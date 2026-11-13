export function buildKeywordQueryPlan(config, keywords) {
  const primary = keywords.map((keyword) => ({ requestedKeyword: keyword, queryKeyword: keyword }));
  const groups = keywords.map((keyword) => (config.keywordAliases?.[keyword] || [])
    .map((alias) => ({ requestedKeyword: keyword, queryKeyword: alias })));
  const aliases = [];
  for (let index = 0; index < Math.max(0, ...groups.map((group) => group.length)); index += 1) {
    for (const group of groups) if (group[index]) aliases.push(group[index]);
  }
  const seen = new Set();
  return [...primary, ...aliases].filter(({ queryKeyword }) => {
    const normalized = String(queryKeyword).trim();
    if (!normalized || seen.has(normalized)) return false;
    seen.add(normalized); return true;
  });
}
