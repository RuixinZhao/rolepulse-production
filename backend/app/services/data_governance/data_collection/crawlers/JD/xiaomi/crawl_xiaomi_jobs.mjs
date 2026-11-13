#!/usr/bin/env node
import { runXiaomiCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '小米',
  sourceDomain: 'hr.xiaomi.com',
  allowedDomains: ['hr.xiaomi.com', 'xiaomi.jobs.f.mioffice.cn'],
  defaultReferer: 'https://hr.xiaomi.com/website/opportunities.html',
  apiBase: 'https://hr.xiaomi.com/website',
};

process.exitCode = await runXiaomiCrawler(config);
