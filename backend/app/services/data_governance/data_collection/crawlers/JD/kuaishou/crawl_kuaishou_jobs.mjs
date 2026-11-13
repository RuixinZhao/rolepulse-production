#!/usr/bin/env node
import { runKuaishouCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '快手',
  sourceDomain: 'zhaopin.kuaishou.cn',
  allowedDomains: ['zhaopin.kuaishou.cn'],
  defaultReferer: 'https://zhaopin.kuaishou.cn/recruit/e/#/official/social/',
  apiBase: 'https://zhaopin.kuaishou.cn/recruit/e',
  detailUrlTemplate: 'https://zhaopin.kuaishou.cn/recruit/e/#/official/social/job/{job_id}',
};

process.exitCode = await runKuaishouCrawler(config);
