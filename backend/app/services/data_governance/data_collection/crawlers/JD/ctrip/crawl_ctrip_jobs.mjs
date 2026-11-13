#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '携程集团',
  sourceDomain: 'job.ctrip.com',
  allowedDomains: ['job.ctrip.com'],
  defaultReferer: 'https://job.ctrip.com/#/experienced/jobList',
  detailUrlTemplate: 'https://job.ctrip.com/#/experienced/job-detail/{job_id}',
  browserFallback: true,
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://job.ctrip.com/api/hrrecruit/getJobAd',
    method: 'POST',
    matchUrl: '/api/hrrecruit/getJobAd',
    pageUrl: 'https://job.ctrip.com/#/experienced/jobList',
    replaceBrowserRequest: true,
    headers: { 'content-type': 'application/json' },
    body: {
      condition: {
        fromId: [],
        keyword,
        kind: [],
        country: [],
        city: [],
        bucode: [],
        jobFamilyCode: [],
        jobFamilyGroupCode: [],
        category: 1,
      },
      pager: { index: String(page), size: String(pageSize) },
      head: { language: 'zh_CN', version: '1' },
    },
  }),
  extractItems: (payload) => payload?.retValue?.recruitJobAdList || [],
};

process.exitCode = await runJsonApiCrawler(config);
