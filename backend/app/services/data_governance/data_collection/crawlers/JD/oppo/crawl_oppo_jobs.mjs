#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: 'OPPO',
  sourceDomain: 'career.oppo.com',
  allowedDomains: ['career.oppo.com'],
  defaultReferer: 'https://career.oppo.com/official/oppo/recruitment/post',
  pageUrl: 'https://career.oppo.com/official/oppo/recruitment/post',
  detailUrlTemplate: 'https://career.oppo.com/official/oppo/recruitment/post/{job_id}',
  browserFallback: true,
  collectionMethod: 'oppo_official_json_api_title_search',
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://career.oppo.com/ats-candidate-api/open-api/position/queryPositionList',
    method: 'POST',
    matchUrl: '/ats-candidate-api/open-api/position/queryPositionList',
    pageUrl: 'https://career.oppo.com/official/oppo/recruitment/post',
    replaceBrowserRequest: true,
    headers: { 'content-type': 'application/json', 'tenant-id': '1000' },
    body: {
      pageNum: page,
      pageSize,
      publishName: keyword,
      workCityCodeList: [],
      jobTypeList: [],
      recruitTypeList: [],
      shareId: '',
    },
  }),
  buildEmptyResultFallbackRequest: () => ({
    url: 'https://career.oppo.com/ats-candidate-api/open-api/position/queryPositionList',
    method: 'POST',
    headers: { 'content-type': 'application/json', 'tenant-id': '1000' },
    body: {
      pageNum: 1,
      pageSize: 200,
      publishName: '',
      workCityCodeList: [],
      jobTypeList: [],
      recruitTypeList: [],
      shareId: '',
    },
  }),
  fallbackFilterItem: (item, keyword) => {
    const searchableText = [
      item?.publishName,
      item?.jobName,
      item?.jobDuty,
      item?.workRequire,
      item?.departmentName,
      item?.workCityName,
    ]
      .filter(Boolean)
      .join('\n')
      .toLocaleLowerCase('zh-CN');
    const normalizedKeyword = String(keyword || '').trim().toLocaleLowerCase('zh-CN');
    const searchTerms = [normalizedKeyword];
    if (normalizedKeyword.endsWith('开发') && normalizedKeyword.length > 2) {
      searchTerms.push(normalizedKeyword.slice(0, -2));
    }
    if (!searchTerms.some((term) => term && searchableText.includes(term))) return false;

    const frontendKeywords = new Set(['web', 'vue', 'react', '前端', '前端开发']);
    if (!frontendKeywords.has(normalizedKeyword)) return true;
    return /(javascript|typescript|react|vue|angular|html|css|浏览器|chromium|webkit|webview|webgl|webassembly)/iu
      .test(searchableText);
  },
  fallbackCollectionMethod: 'oppo_official_api_local_fulltext_filter',
  extractItems: (payload) => payload?.data?.list || [],
};

process.exitCode = await runJsonApiCrawler(config);
