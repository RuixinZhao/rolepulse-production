#!/usr/bin/env node
import { runAlibabaCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '阿里巴巴集团',
  sourceDomain: 'talent-holding.alibaba.com',
  allowedDomains: ['talent-holding.alibaba.com'],
  defaultReferer: 'https://talent-holding.alibaba.com/off-campus',
  pageUrl: 'https://talent-holding.alibaba.com/off-campus/position-list?lang=zh&search={keyword}',
  detailUrlTemplate: 'https://talent-holding.alibaba.com/off-campus/position-detail?positionId={job_id}',
  detailPatterns: [
    'https?://talent-holding\\.alibaba\\.com/[^"\\\'<>\\\\\\s]+position-detail[^"\\\'<>\\\\\\s]+',
    '/off-campus/position-detail[^"\\\'<>\\\\\\s]+',
  ],
};

process.exitCode = await runAlibabaCrawler(config);
