#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';
process.exitCode = await runJsonApiCrawler({
  sourceName: '海尔', sourceDomain: 'maker.haier.net', allowedDomains: ['maker.haier.net', 'vta.maker.haier.net'],
  defaultReferer: 'https://maker.haier.net/client/job/index',
  collectionMethod: 'haier_official_search_api', keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: `https://maker.haier.net/client/job/searchdata.html?page=${page}&pagesize=${pageSize}&key=${encodeURIComponent(keyword)}&source=&core_job=`,
    method: 'GET',
  }),
  extractItems: (payload) => payload?.data?.list || [],
  createSeed: (item) => ({
    detailUrl: `https://maker.haier.net/client/job/detail/id/${encodeURIComponent(item.id)}.html`,
    jobId: String(item.id || ''), metadata: { title: item.job_name, raw_item: item },
    detailText: '',
  }),
});
