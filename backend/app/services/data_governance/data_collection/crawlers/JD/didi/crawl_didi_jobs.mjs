#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '滴滴',
  sourceDomain: 'talent.didiglobal.com',
  allowedDomains: ['talent.didiglobal.com'],
  defaultReferer: 'https://talent.didiglobal.com/social',
  buildSearchRequest: ({ keyword, page, pageSize }) => {
    const params = new URLSearchParams({
      page: String(page),
      size: String(pageSize),
      recruitType: '1',
      jobName: keyword,
    });
    return {
      url: `https://talent.didiglobal.com/recruit-portal-service/api/job/front/list?${params}`,
      method: 'GET',
    };
  },
  extractItems: (payload) => payload?.data?.items || [],
  createSeed: (item) => ({
    detailUrl: `https://talent.didiglobal.com/social/p/${encodeURIComponent(item.jdId)}`,
    detailFetchUrl: `https://talent.didiglobal.com/recruit-portal-service/api/job/front/view/${encodeURIComponent(item.jdId)}`,
    jobId: String(item.jdId),
    metadata: item,
    detailText: '',
  }),
};

process.exitCode = await runJsonApiCrawler(config);
