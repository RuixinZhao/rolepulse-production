#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '荣耀', sourceDomain: 'career.honor.com', allowedDomains: ['career.honor.com'],
  defaultReferer: 'https://career.honor.com/SU5ff669649b0d78e6f4296c9a/pb/social.html',
  collectionMethod: 'honor_official_public_api', keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://career.honor.com/wecruit/positionInfo/listPosition/SU5ff669649b0d78e6f4296c9a?iSaJAx=isAjax&request_locale=zh_CN',
    method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
    body: new URLSearchParams({ isFrompb: 'true', recruitType: '2', pageSize: String(pageSize),
      currentPage: String(page), postKey: keyword }).toString(),
  }),
  extractItems: (payload) => payload?.data?.pageForm?.pageData || payload?.data?.positionList || [],
  createSeed: (item) => ({
    detailUrl: `https://career.honor.com/SU5ff669649b0d78e6f4296c9a/pb/social.html?postId=${encodeURIComponent(item.postId)}`,
    jobId: String(item.postId || ''), metadata: { title: item.postName, raw_item: item },
    detailText: [`职位名称：${item.postName || ''}`, `工作地点：${item.workPlaceStr || ''}`,
      `职位类别：${item.postTypeName || ''}`, `所属部门：${item.company || ''}`,
      `学历要求：${item.educationStr || ''}`, `工作类型：${item.workTypeStr || ''}`,
      `职位编号：${item.postCode || ''}`, `发布日期：${item.publishDate || ''}`].join('\n'),
  }),
});
