#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';

process.exitCode = await runMokaCrawler({
  sourceName: '寒武纪', sourceDomain: 'app.mokahr.com',
  allowedDomains: ['app.mokahr.com'], orgId: 'cambricon', siteId: '1113',
  defaultReferer: 'https://app.mokahr.com/apply/cambricon/1113?locale=zh-CN',
  pageUrl: 'https://app.mokahr.com/apply/cambricon/1113?locale=zh-CN',
  keywordAliases: {
    '前端': ['Web', '客户端', '软件开发'],
    '后端': ['服务端', 'C++', 'Python', '软件开发'],
    '数据挖掘': ['算法', '机器学习', '深度学习', '人工智能'],
  },
});
