#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';
process.exitCode = await runJsonApiCrawler({
  sourceName: '中国建设银行', sourceDomain: 'job3.ccb.com', allowedDomains: ['job2.ccb.com', 'job3.ccb.com'],
  defaultReferer: 'https://job2.ccb.com/cn/job/job_list.html?planType=SH',
  browserFallback: true, browserWaitUntil: 'commit', browserWaitMs: 5000, keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => {
    const params = new URLSearchParams({
      CCB_IBSVersion: 'V5', isAjaxRequest: 'true', SERVLET_NAME: 'WCCMainPlatV5', TXCODE: 'NHR104',
      keyWord: keyword, viewFffectivePost: '1', planType: 'SH', orgId: '', planId: '', planPostId: '',
      PAGE_JUMP: String(page), REC_IN_PAGE: String(pageSize),
    });
    const url = `https://job3.ccb.com/tran/WCCMainPlatV5?${params}`;
    return { url, pageUrl: url, matchUrl: 'TXCODE=NHR104', method: 'GET', transport: 'curl' };
  },
  extractItems: (payload) => payload?.planPostList || [],
  createSeed: (item) => {
    const params = new URLSearchParams({
      planId: item.planId || '', planPost: item.planPost || '', planType: item.planType || 'SH',
      orgId: item.orgId || '', secondOrgId: item.secondOrgId || '',
    });
    return {
      detailUrl: `https://job3.ccb.com/cn/job/job_detail.html?${params}`,
      jobId: `${item.planId || ''}-${item.planPost || ''}-${item.secondOrgId || ''}`,
      metadata: { title: item.planPostName, raw_item: item },
      detailText: [
        `职位名称：${item.planPostName || ''}`, `招聘机构：${item.secondOName || item.orgName || ''}`,
        `工作地点：${item.workPlace || ''}`, `招聘类型：社会招聘`,
        `报名截止：${item.endDate || ''}`, `列表原始信息：${JSON.stringify(item)}`,
      ].join('\n'),
    };
  },
});
