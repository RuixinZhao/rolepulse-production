#!/usr/bin/env node
import { runAlibabaCrawler } from '../common/providers/index.mjs';
process.exitCode = await runAlibabaCrawler({
  sourceName: '高德地图', sourceDomain: 'talent.amap.com', allowedDomains: ['talent.amap.com'],
  defaultReferer: 'https://talent.amap.com/off-campus/home?lang=zh',
  pageUrl: 'https://talent.amap.com/off-campus/position-list?lang=zh&search={keyword}',
  detailUrlTemplate: 'https://talent.amap.com/off-campus/position-detail?positionId={job_id}',
  keywordAliases: {},
});
