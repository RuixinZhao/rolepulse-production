#!/usr/bin/env node
import { runBrowserJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runBrowserJsonApiCrawler({
  sourceName: '蚂蚁集团', sourceDomain: 'talent.antgroup.com', allowedDomains: ['talent.antgroup.com'],
  defaultReferer: 'https://talent.antgroup.com/home?chInfo=ch_official',
  collectionMethod: 'antgroup_official_browser_api', keywordAliases: {}, browserWaitMs: 22000,
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: '/api/social/position/search', matchUrl: '/api/social/position/search',
    pageUrl: `https://talent.antgroup.com/off-campus?search=${encodeURIComponent(keyword)}`,
    method: 'POST', replaceBrowserRequest: true,
    body: { key: keyword, regions: '', categories: '', subCategories: '', bgCode: '', socialQrCode: '',
      pageIndex: page, pageSize, channel: 'group_official_site', language: 'zh' },
  }),
  extractItems: (payload) => payload?.content || payload?.data?.content || payload?.data?.list || [],
  createSeed: (item) => ({
    detailUrl: `https://talent.antgroup.com/off-campus-position?positionId=${encodeURIComponent(item.id || item.positionId)}`,
    jobId: String(item.id || item.positionId || ''),
    metadata: { title: item.name || item.positionName || item.title, raw_item: item },
    detailText: JSON.stringify(item, null, 2),
  }),
});
