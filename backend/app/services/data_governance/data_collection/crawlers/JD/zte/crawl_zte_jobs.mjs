#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '中兴通讯',
  sourceDomain: 'app.mokahr.com',
  allowedDomains: ['app.mokahr.com', 'job.zte.com.cn'],
  orgId: 'zte',
  siteId: '47588',
  defaultReferer: 'https://app.mokahr.com/social-recruitment/zte/47588?locale=zh-CN',
  pageUrl: 'https://app.mokahr.com/social-recruitment/zte/47588?locale=zh-CN',
  keywordAliases: {
    '前端': ['客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '大数据'],
  },
};

process.exitCode = await runMokaCrawler(config);
