#!/usr/bin/env node
import { runBrowserDomCrawler } from '../common/providers/index.mjs';

process.exitCode = await runBrowserDomCrawler({
  sourceName: '浪潮', sourceDomain: 'inspur.hcmcloud.cn', allowedDomains: ['inspur.hcmcloud.cn'],
  defaultReferer: 'https://inspur.hcmcloud.cn/recruit#/portal_job_list',
  pageUrl: 'https://inspur.hcmcloud.cn/recruit#/portal_job_list?job_class=_HB5_c29j!WFs&filter_dict=_HB5_eyJf!m9iX2NsYXNzIjoic29j!WFsIiwic2VsZWN0X2RlcGFydCI6bnVsbH0%253D',
  detailLinkSelector: 'a[href*="portal_job_detail"], a[href*="job_detail"]',
  jobCardSelector: '.flex-content .table-body .table-row[hcm-key]',
  cardDetailUrlTemplate: 'https://inspur.hcmcloud.cn/recruit#/portal_job_detail?id={job_id_hcm}',
  filterDomText: true, fetchDomDetails: true,
  dismissSelector: '.tip-btn', browserWaitMs: 3000, browserDismissWaitMs: 6000,
  browserNavigationTimeoutMs: 30000, browserDismissTimeoutMs: 10000,
  browserUseDefaultUserAgent: true,
  browserWaitUntil: 'domcontentloaded',
  contentReadySelector: '.flex-content .table-body .table-row[hcm-key]',
  browserContentReadyTimeoutMs: 30000,
  searchInputSelector: '#job-input-filter', browserSearchWaitMs: 6000,
  browserDetailWaitMs: 5000,
  browserMaxCandidates: 1,
  keywordAliases: {},
});
