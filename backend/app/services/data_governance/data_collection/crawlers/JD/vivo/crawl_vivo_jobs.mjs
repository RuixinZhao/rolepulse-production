#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: 'vivo',
  sourceDomain: 'hr.vivo.com',
  allowedDomains: ['hr.vivo.com'],
  defaultReferer: 'https://hr.vivo.com/jobs',
  browserFallback: true,
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://hr.vivo.com/api/social/webSite/portal/page',
    method: 'POST',
    matchUrl: '/api/social/webSite/portal/page',
    pageUrl: `https://hr.vivo.com/jobs?_kw=${encodeURIComponent(keyword)}&_p=${page}`,
    replaceBrowserRequest: true,
    body: {
      city_code_list: [],
      company_id: 1,
      group_id: 1,
      user_id: null,
      job_category_id_list: [],
      keyword,
      max_results: pageSize,
      page,
      yoe_list: [],
      loading: true,
    },
  }),
  extractItems: (payload) => payload?.data || [],
  createSeed: (item) => ({
    detailUrl: `https://hr.vivo.com/job-detail?_collect=false&_irjc=${encodeURIComponent(item.job_category_id || '')}&_irjid=${encodeURIComponent(item.job_id)}`,
    jobId: String(item.job_id),
    metadata: item,
    detailText: [
      `job_title: ${item.job_title || ''}`,
      `department: ${item.requirement_org_name || ''}`,
      `location: ${JSON.stringify(item.job_location_list || [])}`,
      `degree: ${item.degree_range_name || ''}`,
      `job_category: ${item.job_category || ''}`,
      `publish_timestamp: ${item.publish_timestamp || ''}`,
      `job_desc: ${item.job_desc || ''}`,
    ].join('\n'),
  }),
};

process.exitCode = await runJsonApiCrawler(config);
