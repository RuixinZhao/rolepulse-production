#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '哔哩哔哩',
  sourceDomain: 'jobs.bilibili.com',
  allowedDomains: ['jobs.bilibili.com'],
  defaultReferer: 'https://jobs.bilibili.com/social/positions',
  detailUrlTemplate: 'https://jobs.bilibili.com/social/positions/{job_id}',
  collectionMethod: 'bilibili_official_csrf_json_api',
  buildPreflightRequest: () => ({
    url: 'https://jobs.bilibili.com/api/auth/v1/csrf/token',
    headers: {
      'X-AppKey': 'ops.ehr-api.auth',
      'X-UserType': '2',
    },
  }),
  extractPreflightContext: (payload) => {
    const csrfToken = payload?.data;
    if (!csrfToken) throw new Error('哔哩哔哩 CSRF token is missing.');
    return { csrfToken };
  },
  buildSearchRequest: ({ keyword, page, pageSize, requestContext }) => ({
    url: 'https://jobs.bilibili.com/api/rts/position/query/list',
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'X-AppKey': 'ops.ehr-api.auth',
      'X-UserType': '2',
      'X-CSRF': requestContext.csrfToken,
    },
    body: {
      pageSize,
      pageNum: page,
      positionName: keyword,
      postCode: [],
      postCodeList: [],
      workLocationList: [],
      workTypeList: ['3'],
      positionTypeList: ['3'],
      deptCodeList: [],
      recruitType: 0,
      practiceTypes: [],
      onlyHotRecruit: 0,
    },
  }),
  extractItems: (payload) => payload?.data?.list || [],
};

process.exitCode = await runJsonApiCrawler(config);
