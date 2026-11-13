#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '新华三', sourceDomain: 'career.h3c.com', allowedDomains: ['career.h3c.com'],
  defaultReferer: 'https://career.h3c.com/social/jobs', collectionMethod: 'h3c_official_beisen_api',
  keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://career.h3c.com/api/JobAd/GetJobAdPageList', method: 'POST',
    headers: { 'Content-Type': 'application/json;charset=UTF-8' },
    body: { PageIndex: Math.max(0, page - 1), PageSize: pageSize, KeyWords: keyword,
      Category: ['1'], DisplayFields: ['Category', 'LocId', 'PostDate', 'ClassificationOne'] },
  }),
  extractItems: (payload) => payload?.Data || [],
  createSeed: (item) => ({
    detailUrl: `https://career.h3c.com/social/detail?jobAdId=${encodeURIComponent(item.Id)}`,
    jobId: String(item.Id || ''), metadata: { title: item.JobAdName, raw_item: item },
    detailText: [`职位名称：${item.JobAdName || ''}`, `工作地点：${(item.LocNames || []).join('、')}`,
      `岗位职责：${item.Duty || ''}`, `任职要求：${item.Require || ''}`].join('\n'),
  }),
});
