#!/usr/bin/env node
import { runStaticPageCrawler } from '../common/providers/index.mjs';
process.exitCode = await runStaticPageCrawler({
  sourceName: '中国电信', sourceDomain: 'job.chinatelecom.com.cn', allowedDomains: ['job.chinatelecom.com.cn'],
  defaultReferer: 'https://job.chinatelecom.com.cn/wt/TELE/web/index/campus',
  pageUrl: 'https://job.chinatelecom.com.cn/wt/TELE/web/index/webPosition210!getPostListByConditionShowPic?positionType=0&brandCode=1&releaseTime=0&trademark=0&useForm=0&recruitType=1&keyWord={keyword}&columnId=1&orderInt=0&pc.currentPage={page}&pc.rowSize=10',
  detailPatterns: ['/wt/TELE/web/index/webPosition210!getOnePosition\\?[^"\\s<]+'],
  keywordAliases: {},
});
