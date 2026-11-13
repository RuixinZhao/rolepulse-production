#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '国家大学生就业服务平台',
  sourceDomain: 'job.ncss.cn',
  allowedDomains: ['job.ncss.cn'],
  defaultReferer: 'https://job.ncss.cn/student/jobs/index.html',
  pageUrl: 'https://job.ncss.cn/student/jobs/index.html',
  detailUrlTemplate: 'https://job.ncss.cn/student/jobs/{job_id}/detail.html',
  preferDetailPage: true,
  collectionMethod: 'ncss_official_public_api',
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: `https://job.ncss.cn/student/jobs/jobslist/ajax/?${new URLSearchParams({
      jobType: '',
      areaCode: '',
      jobName: keyword,
      monthPay: '',
      industrySectors: '',
      property: '',
      categoryCode: '',
      memberLevel: '',
      recruitType: '',
      offset: String(Math.max(1, page)),
      limit: String(Math.max(1, Math.min(50, pageSize))),
      keyUnits: '',
      degreeCode: '',
      sourcesName: '',
      sourcesType: '',
    })}`,
    headers: {
      Accept: 'application/json,text/plain,*/*',
      'X-Requested-With': 'XMLHttpRequest',
    },
  }),
  extractItems: (payload) => payload?.data?.list || [],
});
