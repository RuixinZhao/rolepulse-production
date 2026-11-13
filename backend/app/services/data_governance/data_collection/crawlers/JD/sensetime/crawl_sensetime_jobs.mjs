#!/usr/bin/env node
import { runStaticRolePageCrawler } from '../common/providers/index.mjs';

process.exitCode = await runStaticRolePageCrawler({
  sourceName: '商汤科技',
  sourceDomain: 'hr.sensetime.com',
  allowedDomains: ['hr.sensetime.com'],
  defaultReferer: 'https://hr.sensetime.com/top-talent',
  pageUrl: 'https://hr.sensetime.com/top-talent',
  keywordAliases: {},
});
