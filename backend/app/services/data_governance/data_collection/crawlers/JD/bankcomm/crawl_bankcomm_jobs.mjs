#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const envelope = (body) => new URLSearchParams({ REQ_MESSAGE: JSON.stringify({
  REQ_HEAD: { TRAN_PROCESS: '', TRAN_ID: '', ACCESS_TOKEN: '', REFRESH_TOKEN: '' },
  REQ_BODY: body,
}) }).toString();

process.exitCode = await runJsonApiCrawler({
  sourceName: '交通银行', sourceDomain: 'job.bankcomm.com', allowedDomains: ['job.bankcomm.com'],
  defaultReferer: 'https://job.bankcomm.com/#/social/main',
  collectionMethod: 'bankcomm_official_portal_api', keywordAliases: {}, browserFallback: true,
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://job.bankcomm.com/api/GTMS.GTMS-PORTAL.V-1.0/querySocietyRecruitInfo.do',
    matchUrl: 'querySocietyRecruitInfo.do', replaceBrowserRequest: true,
    pageUrl: 'https://job.bankcomm.com/#/social/main',
    method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: envelope({ params: { businessPara: { workPlace: '', pubName: keyword, positionId: '', engageType: 3 },
      pagePara: { pageNum: page, pageSize } }, unnessaryLogin: false }),
  }),
  extractItems: (payload) => payload?.RSP_BODY?.results?.policyList || [],
  createSeed: (item) => ({
    detailUrl: `https://job.bankcomm.com/#/social/recruitmentInfo?positionId=${encodeURIComponent(item.positionId)}`,
    jobId: String(item.positionId || ''), metadata: { title: item.pubName, raw_item: item },
    detailText: [`职位名称：${item.pubName || ''}`, `招聘机构：${item.bankName || ''}`,
      `所属部门：${item.deptName || ''}`, `工作地点：${item.workPlace || ''}`,
      `招聘项目：${item.projectName || ''}`, `截止日期：${item.endDate || ''}`].join('\n'),
  }),
});
