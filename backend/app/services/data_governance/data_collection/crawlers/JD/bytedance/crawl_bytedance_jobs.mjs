#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '字节跳动',
  sourceDomain: 'jobs.bytedance.com',
  allowedDomains: ['jobs.bytedance.com'],
  defaultReferer: 'https://jobs.bytedance.com/experienced/position',
  pageUrl: 'https://jobs.bytedance.com/experienced/position?keywords={keyword}',
  detailUrlTemplate: 'https://jobs.bytedance.com/experienced/position/{job_id}',
  websitePath: 'society',
  portalType: 2,
};

process.exitCode = await runFeishuAtsCrawler(config);
