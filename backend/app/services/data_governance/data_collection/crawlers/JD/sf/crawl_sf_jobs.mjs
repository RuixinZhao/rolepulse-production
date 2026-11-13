#!/usr/bin/env node
import { runSfCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '顺丰',
  sourceDomain: 'crs-pub.sf-express.com',
  allowedDomains: ['crs-pub.sf-express.com', 'hr.sf-express.com'],
  defaultReferer: 'https://crs-pub.sf-express.com/recruitcenter/?role=3',
  pageUrl: 'https://crs-pub.sf-express.com/recruitcenter/?role=3',
  apiUrl: 'https://crs-pub.sf-express.com/api2/recruitcenter/job/jobList',
  keywordAliases: {
    '前端': ['客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '大数据'],
  },
};

process.exitCode = await runSfCrawler(config);
