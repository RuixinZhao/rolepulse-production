#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';
process.exitCode = await runFeishuAtsCrawler({ sourceName: '库洛游戏', sourceDomain: 'kurogame.jobs.feishu.cn', allowedDomains: ['kurogame.jobs.feishu.cn'], defaultReferer: 'https://kurogame.jobs.feishu.cn/index/', pageUrl: 'https://kurogame.jobs.feishu.cn/index/position/list?keywords={keyword}', detailUrlTemplate: 'https://kurogame.jobs.feishu.cn/index/position/{job_id}/detail', websitePath: 'index', portalType: 2 });
