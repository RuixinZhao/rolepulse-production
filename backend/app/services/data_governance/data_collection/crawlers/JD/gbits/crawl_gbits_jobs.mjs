#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';
process.exitCode = await runJsonApiCrawler({
  sourceName: '吉比特', sourceDomain: 'hr.g-bits.com', allowedDomains: ['hr.g-bits.com'],
  defaultReferer: 'https://hr.g-bits.com/web/index.html#/post-web/post-list/',
  collectionMethod: 'gbits_official_recruitment_api', keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://joinserver.g-bits.com:8666/humanResource/recruitmentExtranet/ExtrannetCampusPost/queryRecuitPost',
    method: 'POST', headers: { 'Content-Type': 'application/json;charset=UTF-8' },
    body: { currentPage: page, pageSize, recruitsType: 'CAMPUS_RECRUITING', postName: keyword },
  }),
  extractItems: (payload) => payload?.data?.list || [],
  createSeed: (item) => ({
    detailUrl: `https://hr.g-bits.com/web/index.html#/post-web/post-list/${encodeURIComponent(item.id)}`,
    jobId: String(item.id || ''), metadata: { title: item.postName, raw_item: item },
    detailText: [
      `职位名称：${item.postName || ''}`, `工作地点：${item.workAddress || item.workCity?.desc || ''}`,
      `职位类别：${item.postType || ''}`, `招聘项目：${item.recruitProjectName || ''}`,
      item.description || '',
    ].join('\n'),
  }),
});
