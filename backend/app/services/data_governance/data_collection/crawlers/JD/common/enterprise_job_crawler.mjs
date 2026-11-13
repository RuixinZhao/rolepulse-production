#!/usr/bin/env node

import path from 'node:path';
import { createDecipheriv } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from './runtime/cli.mjs';
import { buildKeywordQueryPlan } from './runtime/keywords.mjs';
import { appendRawBlock, writeRawBlocks } from './runtime/output.mjs';

const DEFAULT_USER_AGENT =
  'JobGraphKGResearchBot/0.1 (educational research; contact: configure-before-production)';

export async function runCrawler(config) {
  const args = parseArgs(process.argv.slice(2), DEFAULT_USER_AGENT);
  const keywords = args.keyword.length ? args.keyword : [];
  const issues = [];
  const seeds = [];

  collection:
  for (const { requestedKeyword, queryKeyword } of buildKeywordQueryPlan(config, keywords)) {
    for (let page = 1; page <= args.pages; page += 1) {
      try {
        const found = await discoverSeeds(config, queryKeyword, page, args);
        seeds.push(...found.map((seed) => ({
          ...seed,
          metadata: {
            ...(seed.metadata || {}),
            requested_keyword: requestedKeyword,
            query_keyword: queryKeyword,
          },
        })));
        if (args.limit && dedupeSeeds(seeds).length >= args.limit) {
          break collection;
        }
      } catch (error) {
        if (queryKeyword !== requestedKeyword || isExpectedKeywordNoResult(error)) {
          const reason = error instanceof Error ? error.message : String(error);
          console.error(
            `[crawler-debug] ${config.sourceName} optional keyword attempt skipped: `
            + `requested=${requestedKeyword}, query=${queryKeyword}, page=${page}, reason=${reason}`,
          );
          continue;
        }
        issues.push({
          url: `${config.sourceDomain}:${queryKeyword}:${page}`,
          error: error instanceof Error ? error.message : String(error),
        });
      }
    }
  }

  for (const detailUrl of args.detailUrl) {
    if (isAllowedUrl(detailUrl, config.allowedDomains)) {
      seeds.push({
        detailUrl,
        jobId: pickJobId(detailUrl),
        metadata: { input_type: 'detail_url' },
        detailText: '',
      });
    }
  }

  const deduped = dedupeSeeds(seeds).slice(0, args.limit || undefined);
  if (!deduped.length) {
    await writeRawBlocks(args.output, [], issues, config);
    for (const issue of issues) {
      console.error(`Warning: discovery failed for ${issue.url}: ${issue.error}`);
    }
    const emptyMessage = 'No public JD detail URLs found for the requested keywords.';
    console.error(issues.length ? emptyMessage : `[crawler-debug] ${emptyMessage}`);
    return 2;
  }

  await writeRawBlocks(args.output, [], [], config);
  const records = [];
  for (const [index, seed] of deduped.entries()) {
    try {
      let detailText = seed.detailText || '';
      if (!detailText && seed.detailRequest) {
        await sleep(args.delay, args.jitter);
        const detailResponse = await fetchText(seed.detailRequest.url, {
          userAgent: args.userAgent,
          referer: config.defaultReferer,
          method: seed.detailRequest.method || 'POST',
          headers: seed.detailRequest.headers || { 'Content-Type': 'application/json' },
          body: seed.detailRequest.body,
          transport: seed.detailRequest.transport,
        });
        const rawDetailPayload = parseJsonResponse(detailResponse, seed.detailRequest.url);
        if (seed.detailRequest.parser === 'mihoyo-ats') {
          const detail = rawDetailPayload?.data || {};
          detailText = [
            `职位名称：${detail.title || seed.metadata?.title || ''}`,
            `工作地点：${(detail.addressDetailList || []).map((item) => item.addressDetail).filter(Boolean).join('、')}`,
            `职位类别：${detail.competencyType || ''}`,
            `岗位职责：${detail.description || ''}`,
            `任职要求：${detail.jobRequire || ''}`,
          ].join('\n');
        } else if (seed.detailRequest.parser === 'byd-portal') {
          const detail = rawDetailPayload?.data || {};
          const sections = Array.isArray(detail.tagDetailList)
            ? detail.tagDetailList.map((item) => `${item.name || ''}：${item.detail || ''}`)
            : [];
          detailText = [
            `职位名称：${detail.positionName || seed.metadata?.title || ''}`,
            `工作地点：${[detail.province, detail.city].filter(Boolean).join('-')}`,
            `部门：${detail.orgName || detail.fatherOrgName || ''}`,
            ...sections,
          ].join('\n');
        } else {
          const detailPayload = decryptMokaPayload(rawDetailPayload, seed.detailRequest.aesIv);
          detailText = extractText(JSON.stringify(detailPayload.data || detailPayload));
        }
      }
      if (!detailText && seed.detailUrl) {
        if (args.strictRobots && !(await canFetch(seed.detailUrl, args.userAgent))) {
          issues.push({ url: seed.detailUrl, error: 'Blocked by robots.txt' });
          continue;
        }
        await sleep(args.delay, args.jitter);
        const detailResponse = await fetchText(seed.detailFetchUrl || seed.detailUrl, {
          userAgent: args.userAgent,
          referer: config.defaultReferer,
          accept: 'text/html,application/json,*/*;q=0.8',
        });
        detailText = extractText(detailResponse.text);
      }
      records.push({
        record_type: 'enterprise_job_detail_raw',
        source_name: config.sourceName,
        source_domain: new URL(seed.detailUrl).host || config.sourceDomain,
        detail_url: seed.detailUrl,
        job_id: seed.jobId || pickJobId(seed.detailUrl),
        crawled_at: new Date().toISOString(),
        list_item_raw: seed.metadata || {},
        detail_jd_text_raw: detailText,
      });
      await appendRawBlock(args.output, records.at(-1), records.length);
      console.log(`[${index + 1}/${deduped.length}] collected raw page ${seed.jobId || seed.detailUrl}`);
    } catch (error) {
      issues.push({
        url: seed.detailUrl,
        error: error instanceof Error ? error.message : String(error),
      });
      console.error(`[${index + 1}/${deduped.length}] failed ${seed.detailUrl}: ${issues.at(-1).error}`);
    }
  }

  await writeRawBlocks(args.output, records, issues, config);
  console.log(`Saved ${records.length} raw records to ${args.output}`);
  if (issues.length) console.error(`${issues.length} issues were recorded in the output file.`);
  return records.length ? 0 : 2;
}

function isExpectedKeywordNoResult(error) {
  const message = error instanceof Error ? error.message : String(error);
  return message.includes('Rendered JD candidates did not match keyword')
    || message.includes('Official static recruitment page returned no roles matching keyword');
}

async function discoverSeeds(config, keyword, page, args) {
  if (config.kind === 'xiaomi-careers') {
    return discoverXiaomiCareerSeeds(config, keyword, page, args);
  }
  if (config.kind === 'byd-careers') {
    return discoverBydCareerSeeds(config, keyword, page, args);
  }
  if (config.kind === 'moka-careers') {
    return discoverMokaCareerSeeds(config, keyword, page, args);
  }
  if (config.kind === 'lenovo-careers') {
    return discoverLenovoCareerSeeds(config, keyword, page, args);
  }
  if (config.kind === 'sf-careers') {
    return discoverSfCareerSeeds(config, keyword, page, args);
  }
  if (config.kind === 'feishu-ats') {
    return discoverFeishuAtsSeeds(config, keyword, page, args);
  }
  if (config.kind === 'kuaishou') {
    return discoverKuaishouSeeds(config, keyword, page, args);
  }
  if (config.kind === 'alibaba-browser') {
    return discoverAlibabaSeeds(config, keyword, page, args);
  }
  if (config.kind === 'json-api') {
    return discoverJsonApiSeeds(config, keyword, page, args);
  }
  if (config.kind === 'browser-json-api') {
    return discoverBrowserJsonApiSeeds(config, keyword, page, args);
  }
  if (config.kind === 'browser-dom') {
    return discoverBrowserDomSeeds(config, keyword, page, args);
  }
  if (config.kind === 'static-page') {
    return discoverStaticPageSeeds(config, keyword, page, args);
  }
  if (config.kind === 'static-role-page') {
    return discoverStaticRolePageSeeds(config, keyword, page, args);
  }
  throw new Error(`Unsupported crawler kind: ${config.kind}`);
}

async function discoverMokaCareerSeeds(config, keyword, page, args) {
  const apiUrl = new URL('/api/outer/ats-apply/website/jobs/v2', config.pageUrl).toString();
  const detailApiUrl = new URL('/api/outer/ats-apply/website/job', config.pageUrl).toString();
  const aesIv = config.aesIv || await discoverMokaAesIv(config, args.userAgent);
  const limit = Math.max(1, Number(args.limit || 20));
  const response = await fetchText(apiUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: {
      orgId: config.orgId,
      siteId: String(config.siteId),
      limit,
      offset: (page - 1) * limit,
      keyword,
      needStat: true,
      locale: 'zh-CN',
    },
  });
  const payload = decryptMokaPayload(parseJsonResponse(response, apiUrl), aesIv);
  const jobs = payload?.data?.jobs || [];
  return jobs.map((job) => {
    const jobId = String(job.id || '');
    const detailUrl = `${config.pageUrl.split('?')[0]}#/job/${jobId}`;
    return {
      detailUrl,
      jobId,
      metadata: {
        title: job.title,
        locations: job.locations,
        function: job.zhineng,
        raw_item: job,
        collection_method: 'moka_official_public_api',
      },
      detailRequest: {
        url: detailApiUrl,
        aesIv,
        body: {
          orgId: config.orgId,
          siteId: String(config.siteId),
          jobId,
          locale: 'zh-CN',
        },
      },
    };
  });
}

async function discoverMokaAesIv(config, userAgent) {
  const headers = {
    'User-Agent': userAgent || DEFAULT_USER_AGENT,
    Accept: 'text/html,application/xhtml+xml',
    'Accept-Language': 'zh-CN,zh;q=0.9',
  };
  const first = await fetch(config.pageUrl, { headers, redirect: 'manual' });
  const cookie = (first.headers.get('set-cookie') || '')
    .split(/,(?=\s*[^;,]+=)/)
    .map((part) => part.split(';', 1)[0].trim())
    .filter(Boolean)
    .join('; ');
  const second = await fetch(config.pageUrl, {
    headers: { ...headers, ...(cookie ? { Cookie: cookie } : {}) },
    redirect: 'manual',
  });
  const html = await second.text();
  const match = html.match(/id="init-data"[^>]*value="([\s\S]*?)"/i);
  if (!match) throw new Error(`Moka init-data was not found at ${config.pageUrl}.`);
  const decoded = match[1]
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&');
  const initData = JSON.parse(decoded);
  if (!initData.aesIv) throw new Error(`Moka aesIv was not found at ${config.pageUrl}.`);
  return initData.aesIv;
}

function decryptMokaPayload(payload, aesIv) {
  if (!payload?.necromancer || !payload?.data) return payload;
  const decipher = createDecipheriv(
    'aes-128-cbc',
    Buffer.from(payload.necromancer, 'utf8'),
    Buffer.from(aesIv, 'utf8'),
  );
  const plaintext = Buffer.concat([
    decipher.update(Buffer.from(payload.data, 'base64')),
    decipher.final(),
  ]).toString('utf8');
  return JSON.parse(plaintext);
}

async function discoverLenovoCareerSeeds(config, keyword, page, args) {
  const params = new URLSearchParams({
    projectType: '1',
    pageSize: String(Math.max(100, args.pageSize)),
    pageNum: String(page),
  });
  const apiUrl = `${config.apiUrl}?${params}`;
  const response = await fetchText(apiUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'application/json,text/plain,*/*',
    headers: { 'portal-type': 'PC' },
  });
  const payload = parseJsonResponse(response, apiUrl);
  const rows = payload?.result?.rows;
  if (!Array.isArray(rows)) throw new Error('Lenovo careers API did not return result.rows.');
  const normalizedKeyword = keyword.toLocaleLowerCase('zh-CN');
  return rows
    .filter((item) => [item.jobName, item.jobDuties, item.jobRequirement, item.typeName]
      .filter(Boolean)
      .join(' ')
      .toLocaleLowerCase('zh-CN')
      .includes(normalizedKeyword))
    .map((item) => {
      const jobId = String(item.id || item.jobId || '');
      return {
        detailUrl: `${config.pageUrl.split('?')[0]}/detail?id=${encodeURIComponent(jobId)}`,
        jobId,
        metadata: {
          collection_method: 'lenovo_official_public_api',
          title: item.jobName,
          raw_item: item,
        },
        detailText: [
          `职位名称：${item.jobName || ''}`,
          `工作地点：${item.workPlace || ''}`,
          `职位类别：${item.typeName || ''}`,
          `岗位职责：${extractText(String(item.jobDuties || ''))}`,
          `任职要求：${extractText(String(item.jobRequirement || ''))}`,
        ].join('\n'),
      };
    });
}

async function discoverSfCareerSeeds(config, keyword, page, args) {
  const params = new URLSearchParams({
    role: '3',
    pageNum: String(page),
    pageSize: String(Math.max(1, args.pageSize)),
    keyword,
  });
  const apiUrl = `${config.apiUrl}?${params}`;
  const response = await fetchText(apiUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'application/json,text/plain,*/*',
  });
  const payload = parseJsonResponse(response, apiUrl);
  const rows = payload?.result?.list;
  if (!Array.isArray(rows)) throw new Error('SF careers API did not return result.list.');
  return rows.map((item) => {
    const jobId = String(item.jobId || item.id || '');
    return {
      detailUrl: `${config.pageUrl.split('?')[0]}#/positionDetail/${encodeURIComponent(jobId)}`,
      jobId,
      metadata: {
        collection_method: 'sf_official_public_api',
        title: item.releaseName,
        raw_item: item,
      },
      detailText: [
        `职位名称：${item.releaseName || ''}`,
        `工作地点：${item.workAddress || item.detailAddress || ''}`,
        `业务部门：${item.businessDept || ''}`,
        `岗位职责：${item.mainDuty || ''}`,
        `任职要求：${item.jobRequirement || ''}`,
      ].join('\n'),
    };
  });
}

async function discoverBrowserDomSeeds(config, keyword, page, args) {
  const playwright = await loadPlaywright();
  const errors = [];
  const pageUrl = format(config.pageUrl, {
    keyword: encodeURIComponent(keyword),
    keywordRaw: keyword,
    keywordHcm: encodeHcmUrlValue(keyword),
    page,
  });
  const candidates = browserCandidates(playwright).slice(
    0,
    Math.max(1, Number(config.browserMaxCandidates || 2)),
  );
  for (const candidate of candidates) {
    let browser;
    try {
      browser = await candidate.browserType.launch({ headless: true, ...candidate.launchOptions });
      const browserPage = await browser.newPage(
        config.browserUseDefaultUserAgent ? {} : { userAgent: candidate.userAgent },
      );
      try {
        await browserPage.goto(pageUrl, {
          waitUntil: config.browserWaitUntil || 'commit',
          timeout: Number(config.browserNavigationTimeoutMs || 60000),
        });
      } catch (error) {
        const bodyText = await browserPage.locator('body').innerText({ timeout: 3000 }).catch(() => '');
        if (bodyText.trim().length < 100) throw error;
        console.error(
          `Warning: ${config.sourceName} navigation timed out after content became available; continuing DOM extraction.`
        );
      }
      await browserPage.waitForTimeout(Number(config.browserWaitMs || 10000));
      if (config.dismissSelector) {
        const dismiss = browserPage.locator(config.dismissSelector).first();
        await dismiss.click({ timeout: Number(config.browserDismissTimeoutMs || 10000) }).catch(() => {});
        await browserPage.waitForTimeout(Number(config.browserDismissWaitMs || 5000));
      }
      if (config.contentReadySelector) {
        await browserPage.locator(config.contentReadySelector).first().waitFor({
          state: 'visible',
          timeout: Number(config.browserContentReadyTimeoutMs || 20000),
        });
      }
      if (config.searchInputSelector) {
        const input = browserPage.locator(config.searchInputSelector).first();
        if (await input.count()) {
          await input.fill(keyword);
          if (config.searchPressEnter !== false) {
            await input.press('Enter');
          }
          if (config.searchSubmitSelector) {
            await browserPage.locator(config.searchSubmitSelector).first().click();
          }
          await browserPage.waitForTimeout(Number(config.browserSearchWaitMs || 6000));
        }
      }
      let rows = await browserPage.locator(config.detailLinkSelector).evaluateAll((links) =>
        links.map((link) => ({
          detailUrl: link.href,
          listText: (link.textContent || '')
            .replace(/\s+/g, ' ')
            .trim(),
        })),
      );
      const normalizedKeyword = keyword.toLocaleLowerCase('zh-CN');
      const hasUsableLinks = rows.some((row) => (
        row.detailUrl
        && isAllowedUrl(row.detailUrl, config.allowedDomains)
        && (!config.filterDomText || row.listText.toLocaleLowerCase('zh-CN').includes(normalizedKeyword))
      ));
      if (!hasUsableLinks && config.jobCardSelector) {
        const cardRows = await browserPage.locator(config.jobCardSelector).evaluateAll(
          (cards, context) => cards.map((card, index) => {
            const listText = (card.textContent || '').replace(/\s+/g, ' ').trim();
            return {
              detailUrl: `${context.pageUrl}#jobgraph-card-${index}-${encodeURIComponent(listText.slice(0, 40))}`,
              cardId: card.getAttribute('hcm-key') || '',
              listText,
              detailText: (card.innerText || card.textContent || '').replace(/\n{3,}/g, '\n\n').trim(),
              synthetic: true,
            };
          }),
          { pageUrl },
        );
        if (config.cardDetailUrlTemplate) {
          for (const row of cardRows) {
            if (!row.cardId) continue;
            row.detailUrl = format(config.cardDetailUrlTemplate, {
              job_id: encodeURIComponent(row.cardId),
              job_id_raw: row.cardId,
              job_id_hcm: encodeHcmUrlValue(row.cardId),
            });
            row.synthetic = false;
            row.detailText = '';
          }
        }
        rows = cardRows
          .filter((row) => row.listText.length >= Number(config.minimumJobCardTextLength || 20))
          .filter((row, index, values) => values.findIndex((item) => item.listText === row.listText) === index)
          .filter((row, _index, values) => !values.some((item) => (
            item !== row
            && item.listText.length >= Number(config.minimumJobCardTextLength || 20)
            && item.listText.length < row.listText.length
            && row.listText.includes(item.listText)
          )));
      }
      if (!rows.length) {
        const cardHint = config.jobCardSelector
          ? ` or cards matched ${config.jobCardSelector}`
          : '';
        throw new Error(`No rendered JD links matched ${config.detailLinkSelector}${cardHint}.`);
      }
      const filteredRows = rows
        .filter((row) => row.detailUrl && isAllowedUrl(row.detailUrl, config.allowedDomains))
        .filter((row) => !config.filterDomText || row.listText.toLocaleLowerCase('zh-CN')
          .includes(normalizedKeyword))
        .slice(0, Math.max(1, args.limit));
      if (!filteredRows.length) {
        throw new Error(`Rendered JD candidates did not match keyword ${keyword}.`);
      }
      if (config.fetchDomDetails) {
        for (const row of filteredRows) {
          let detailPage;
          try {
            if (row.synthetic) {
              row.detailText = row.detailText || row.listText;
              continue;
            }
            detailPage = await browser.newPage(
              config.browserUseDefaultUserAgent ? {} : { userAgent: candidate.userAgent },
            );
            await detailPage.goto(row.detailUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
            if (config.dismissSelector) {
              await detailPage.locator(config.dismissSelector).first().click({
                timeout: Number(config.browserDismissTimeoutMs || 10000),
              }).catch(() => {});
            }
            await detailPage.waitForTimeout(Number(config.browserDetailWaitMs || 4000));
            row.detailText = (await detailPage.locator('body').innerText()).replace(/\n{3,}/g, '\n\n').trim();
          } catch {
            row.detailText = row.listText;
          } finally {
            if (detailPage) {
              try { await detailPage.close(); } catch {}
            }
          }
        }
      }
      await browser.close();
      return filteredRows.map((row) => ({
        detailUrl: row.detailUrl,
        jobId: pickJobId(row.detailUrl),
        metadata: {
          list_text: row.listText,
          collection_method: row.synthetic ? 'rendered_job_card' : 'rendered_job_link',
        },
        detailText: row.detailText || row.listText,
      }));
    } catch (error) {
      errors.push(`${candidate.label}: ${error instanceof Error ? error.message : String(error)}`);
      if (browser) {
        try { await browser.close(); } catch {}
      }
    }
  }
  throw new Error(`${config.sourceName} DOM discovery failed: ${errors.join(' | ')}`);
}

async function discoverStaticRolePageSeeds(config, keyword, page, args) {
  if (page > 1) return [];
  const response = await fetchText(config.pageUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'text/html,application/xhtml+xml,*/*;q=0.8',
  });
  const sectionPattern = config.roleSectionPattern || new RegExp(
    '<div class="tt-dir[^"]*">[\\s\\S]*?'
    + '<h4[^>]*>([\\s\\S]*?)<\\/h4>[\\s\\S]*?'
    + '<div class="one">([\\s\\S]*?)<\\/div>[\\s\\S]*?'
    + '<ul[^>]*>([\\s\\S]*?)<\\/ul>[\\s\\S]*?'
    + '<div class="fit"><b>推荐岗位方向：<\\/b>([\\s\\S]*?)<\\/div>',
    'gi',
  );
  const sections = [...response.text.matchAll(sectionPattern)];
  const normalizedKeyword = keyword.toLocaleLowerCase('zh-CN');
  const seeds = [];
  for (const [sectionIndex, match] of sections.entries()) {
    const heading = extractText(match[1] || '');
    const summary = extractText(match[2] || '');
    const responsibility = extractText(match[3] || '');
    const roleText = extractText(match[4] || '');
    const roles = roleText.split(/[，、；;]/).map((role) => role.trim()).filter(Boolean);
    for (const [roleIndex, role] of roles.entries()) {
      const searchable = [role, heading, summary, responsibility].join(' ').toLocaleLowerCase('zh-CN');
      if (normalizedKeyword && !searchable.includes(normalizedKeyword)) continue;
      const jobId = `direction-${sectionIndex + 1}-role-${roleIndex + 1}`;
      seeds.push({
        detailUrl: `${config.pageUrl}#${jobId}`,
        jobId,
        metadata: {
          title: role,
          research_direction: heading,
          collection_method: 'official_static_recruitment_page',
          source_scope: 'recommended_role_direction',
        },
        detailText: [
          `推荐岗位方向：${role}`,
          `研究方向：${heading}`,
          summary ? `方向说明：${summary}` : '',
          responsibility ? `研究与建设内容：${responsibility}` : '',
          '说明：本记录来自商汤科技官方“顶尖人才招聘”页面的推荐岗位方向，不代表独立职位详情页。',
        ].filter(Boolean).join('\n'),
      });
    }
  }
  if (!seeds.length) {
    throw new Error(`Official static recruitment page returned no roles matching keyword ${keyword}.`);
  }
  return seeds;
}

function encodeHcmUrlValue(value) {
  const base64 = Buffer.from(String(value), 'utf8').toString('base64')
    .replaceAll('a', '!')
    .replaceAll('5', 'a');
  return `_HB5_${base64}`;
}

async function discoverJsonApiSeeds(config, keyword, page, args) {
  const requestContext = await prepareJsonApiRequestContext(config, args);
  const request = config.buildSearchRequest({
    keyword,
    page,
    pageSize: args.pageSize,
    args,
    requestContext,
  });
  const payload = await executeJsonApiRequest(config, request, args);
  const seeds = annotateCollectionMethod(
    seedsFromApiPayload(config, payload, keyword, page, request),
    config.collectionMethod,
    keyword,
  );
  if (seeds.length || !config.buildEmptyResultFallbackRequest) return seeds;

  const fallbackRequest = config.buildEmptyResultFallbackRequest({
    keyword,
    page,
    pageSize: args.pageSize,
    args,
    requestContext,
  });
  const fallbackPayload = await executeJsonApiRequest(config, fallbackRequest, args);
  const fallbackConfig = {
    ...config,
    filterItem: config.fallbackFilterItem || config.filterItem,
  };
  return seedsFromApiPayload(fallbackConfig, fallbackPayload, keyword, page, fallbackRequest)
    .map((seed) => ({
      ...seed,
      metadata: {
        ...(seed.metadata || {}),
        collection_method: config.fallbackCollectionMethod || 'official_api_fulltext_fallback',
        query_keyword: keyword,
      },
    }));
}

function annotateCollectionMethod(seeds, collectionMethod, keyword) {
  if (!collectionMethod) return seeds;
  return seeds.map((seed) => ({
    ...seed,
    metadata: {
      ...(seed.metadata || {}),
      collection_method: collectionMethod,
      query_keyword: keyword,
    },
  }));
}

async function prepareJsonApiRequestContext(config, args) {
  if (!config.buildPreflightRequest) return {};
  if (config.requestContext) return config.requestContext;

  const request = config.buildPreflightRequest({ args });
  const payload = await executeJsonApiRequest(config, request, args, false);
  const requestContext = config.extractPreflightContext
    ? config.extractPreflightContext(payload)
    : payload;
  if (!requestContext || typeof requestContext !== 'object') {
    throw new Error(`${config.sourceName} API preflight did not return a request context.`);
  }
  config.requestContext = requestContext;
  return requestContext;
}

async function executeJsonApiRequest(config, request, args, allowBrowserFallback = true) {
  let payload;
  try {
    const response = await fetchText(request.url, {
      userAgent: args.userAgent,
      referer: request.referer || config.defaultReferer,
      accept: 'application/json,text/plain,*/*',
      method: request.method || 'GET',
      body: request.body,
      headers: request.headers,
      transport: request.transport,
    });
    payload = parseJsonResponse(response, request.url);
  } catch (error) {
    if (!allowBrowserFallback || !config.browserFallback) throw error;
    const payloads = await captureBrowserRequestJson(config, request);
    payload = payloads.at(-1);
  }
  return payload;
}

async function discoverBrowserJsonApiSeeds(config, keyword, page, args) {
  const request = config.buildSearchRequest({ keyword, page, pageSize: args.pageSize, args });
  const payloads = await captureBrowserRequestJson(config, request);
  return seedsFromApiPayload(config, payloads.at(-1), keyword, page, request);
}

function seedsFromApiPayload(config, payload, keyword, page, request) {
  const items = config.extractItems(payload);
  if (!Array.isArray(items)) {
    throw new Error(`${config.sourceName} API response does not contain a JD list.`);
  }
  return items
    .filter((item) => !config.filterItem || config.filterItem(item, keyword))
    .map((item) => config.createSeed
      ? config.createSeed(item, { keyword, page, request, config })
      : seedFromObject(item, config, request.url))
    .filter(Boolean);
}

async function captureBrowserRequestJson(config, request) {
  const playwright = await loadPlaywright();
  const errors = [];
  for (const candidate of browserCandidates(playwright)) {
    let browser;
    try {
      browser = await candidate.browserType.launch({ headless: true, ...candidate.launchOptions });
      const page = await browser.newPage({ userAgent: candidate.userAgent });
      const payloads = [];
      if (request.replaceBrowserRequest) {
        await page.route('**/*', async (route) => {
          const intercepted = route.request();
          if (!intercepted.url().includes(request.matchUrl || request.url)) {
            await route.continue();
            return;
          }
          const replacementBody = request.transformBrowserRequest
            ? request.transformBrowserRequest(intercepted.postData(), intercepted)
            : request.body == null
              ? intercepted.postData()
              : typeof request.body === 'string'
                ? request.body
                : JSON.stringify(request.body);
          await route.continue({
            method: request.method || intercepted.method(),
            postData: replacementBody,
            headers: {
              ...intercepted.headers(),
              'content-type': 'application/json',
              ...(request.headers || {}),
            },
          });
        });
      }
      page.on('response', async (response) => {
        if (!response.url().includes(request.matchUrl || request.url)) return;
        try {
          const body = await response.text();
          if (response.status() === 200) {
            let payload = JSON.parse(body);
            if (typeof payload === 'string') payload = JSON.parse(payload);
            payloads.push(payload);
          }
        } catch {
          // Ignore a partial response and keep waiting for a complete JSON payload.
        }
      });
      await page.goto(request.pageUrl || config.pageUrl || config.defaultReferer, {
        waitUntil: config.browserWaitUntil || 'domcontentloaded',
        timeout: Number(config.browserNavigationTimeoutMs || 60000),
      });
      await page.waitForTimeout(Number(config.browserWaitMs || 12000));
      await browser.close();
      if (payloads.length) return payloads;
      throw new Error('No matching JSON response was received.');
    } catch (error) {
      errors.push(`${candidate.label}: ${error instanceof Error ? error.message : String(error)}`);
      if (browser) {
        try { await browser.close(); } catch {}
      }
    }
  }
  throw new Error(`${config.sourceName} browser API fallback failed: ${errors.join(' | ')}`);
}

async function discoverXiaomiCareerSeeds(config, keyword, page, args) {
  const params = new URLSearchParams({
    keyword,
    cityZhNames: '',
    pageSize: String(args.pageSize),
    pageNum: String(page),
  });
  const apiUrl = `${config.apiBase}/api/agent/searchJobPage?${params}`;
  const response = await fetchText(apiUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'application/json,text/plain,*/*',
  });
  const payload = parseJsonResponse(response, apiUrl);
  if (payload?.code !== 0 || !payload?.data) {
    throw new Error(`Xiaomi careers API returned ${payload?.code}: ${payload?.message || 'unknown error'}`);
  }
  const items = payload.data.list || [];
  return Array.isArray(items)
    ? items.map((item) => seedFromObject(item, config, apiUrl)).filter(Boolean)
    : [];
}

async function discoverBydCareerSeeds(config, keyword, page, args) {
  const query = {
    positionTypeArr: [],
    positionProvinceArr: [],
    positionCityArr: [],
    positionOrgArr: [],
    vagueCondition: keyword,
    searchType: 1,
    zpType: '00251',
    pageNum: Math.max(0, page - 1) * Math.max(1, args.pageSize),
    pageSize: Math.max(1, args.pageSize),
  };
  const response = await fetchText(config.apiUrl, {
    userAgent: config.requestUserAgent || args.userAgent,
    referer: config.defaultReferer,
    accept: 'application/json,text/plain,*/*',
    method: 'POST',
    body: query,
    headers: {
      'Content-Type': 'application/json; charset=UTF-8',
      'Accept-Language': 'zh-CN,zh;q=0.9',
      Connection: 'close',
    },
    timeoutMs: Number(config.apiTimeoutMs || 120000),
    attempts: Number(config.apiAttempts || 2),
  });
  const payload = parseJsonResponse(response, config.apiUrl);
  if (payload?.code !== 0 || !Array.isArray(payload?.data?.data)) {
    throw new Error(`BYD careers API returned ${payload?.code || 'invalid response'}.`);
  }
  return payload.data.data.map((item) => {
    const jobId = String(item.id || '');
    const title = String(item.positionName || '').trim();
    const detailUrl = `${config.pageUrl}?id=${encodeURIComponent(jobId)}`;
    return {
      detailUrl,
      jobId,
      metadata: {
        collection_method: 'byd_official_public_api',
        query_keyword: keyword,
        list_text: [title, item.province, item.city, item.orgName].filter(Boolean).join(' '),
        raw_item: item,
      },
      detailRequest: {
        url: config.detailApiUrl,
        parser: 'byd-portal',
        body: { id: jobId },
      },
    };
  });
}

async function discoverFeishuAtsSeeds(config, keyword, page, args) {
  const pageUrl = format(config.pageUrl, { keyword: encodeURIComponent(keyword), keywordRaw: keyword, page });
  const pageResponse = await fetchText(pageUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'text/html,*/*;q=0.8',
  });
  const websiteInfo = extractWebsiteInfo(pageResponse.text);
  const websitePath = websiteInfo?.website_info?.path || config.websitePath || '';
  const params = new URLSearchParams({
    keyword,
    limit: String(args.pageSize),
    offset: String(Math.max(0, page - 1) * Math.max(1, args.pageSize)),
    job_hot_flag: '',
    job_category_id_list: '',
    tag_id_list: '',
    location_code_list: '',
    subject_id_list: '',
    recruitment_id_list: '',
    portal_type: String(config.portalType || 2),
    job_function_id_list: '',
    storefront_id_list: '',
  });
  const apiUrl = `${config.apiBase || new URL(pageUrl).origin}/api/v1/search/job/posts?${params}`;
  let payload;
  try {
    const response = await fetchText(apiUrl, {
      userAgent: args.userAgent,
      referer: pageUrl,
      accept: 'application/json,text/plain,*/*',
      headers: {
        'website-path': websitePath,
        'Portal-Channel': 'saas-career',
        'Portal-Platform': 'pc',
        'accept-language': 'zh-CN',
      },
    });
    payload = parseJsonResponse(response, apiUrl);
  } catch (error) {
    if (config.browserFallback === false) throw error;
    payload = await fetchFeishuAtsWithBrowser(config, pageUrl);
  }
  const items = payload?.data?.job_post_list || payload?.data?.list || payload?.job_post_list || [];
  if (!Array.isArray(items) || !items.length) {
    throw new Error(`No JD records in Feishu ATS response from ${apiUrl}`);
  }
  return items
    .map((item) => seedFromObject(item, config, apiUrl))
    .filter(Boolean);
}

async function fetchFeishuAtsWithBrowser(config, pageUrl) {
  const playwright = await loadPlaywright();
  const errors = [];
  for (const candidate of browserCandidates(playwright)) {
    let browser;
    try {
      browser = await candidate.browserType.launch({ headless: true, ...candidate.launchOptions });
      const page = await browser.newPage({
        userAgent: candidate.userAgent,
      });
      const responses = [];
      page.on('response', async (response) => {
        const url = response.url();
        if (!url.includes('/api/v1/search/job/posts')) return;
        try {
          const text = await response.text();
          if (response.status() === 200 && text.trim().startsWith('{')) {
            responses.push(JSON.parse(text));
          }
        } catch {
          // Ignore browser response parsing failures and continue waiting.
        }
      });
      await page.goto(pageUrl, {
        waitUntil: 'domcontentloaded',
        timeout: Number(config.browserNavigationTimeoutMs || 30000),
      });
      await page.waitForTimeout(Number(config.browserWaitMs || 5000));
      await browser.close();
      const payload = responses.find((item) => Array.isArray(item?.data?.job_post_list));
      if (payload) return payload;
      throw new Error(`Browser loaded ${pageUrl} but did not receive JD JSON.`);
    } catch (error) {
      errors.push(`${candidate.label}: ${error instanceof Error ? error.message : String(error)}`);
      if (browser) {
        try { await browser.close(); } catch {}
      }
    }
  }
  throw new Error(
    `Feishu ATS browser fallback failed for ${config.sourceName}: ${errors.join(' | ')}`
  );
}

async function loadPlaywright() {
  const currentDir = path.dirname(fileURLToPath(import.meta.url));
  // common/ is nested under backend/app/services/data_governance/
  // data_collection/crawlers/JD, so eight parent hops reach the repository root.
  const repoRoot = path.resolve(currentDir, '../../../../../../../../');
  const localModule = path.join(repoRoot, 'frontend', 'node_modules', '@playwright', 'test', 'index.mjs');
  try {
    return await import(pathToFileURL(localModule).href);
  } catch (localError) {
    const globalCandidates = [
      ...String(process.env.NODE_PATH || '')
        .split(path.delimiter)
        .filter(Boolean)
        .flatMap((root) => [
          path.join(root, 'playwright', 'index.mjs'),
          path.join(root, 'playwright', 'index.js'),
        ]),
      '/usr/local/lib/node_modules/playwright/index.mjs',
      '/usr/local/lib/node_modules/playwright/index.js',
    ];
    const globalErrors = [];
    for (const candidate of [...new Set(globalCandidates)]) {
      try {
        return await import(pathToFileURL(candidate).href);
      } catch (error) {
        globalErrors.push(`${candidate}: ${error instanceof Error ? error.message : String(error)}`);
      }
    }
    try {
      return await import('playwright');
    } catch (bareImportError) {
      globalErrors.push(`playwright: ${
        bareImportError instanceof Error ? bareImportError.message : String(bareImportError)
      }`);
    }
    throw new Error(
      `Playwright is required for browser-based JD collection. Local import ${localModule} failed: ${
        localError instanceof Error ? localError.message : String(localError)
      }; global imports failed: ${globalErrors.join(' | ')}`
    );
  }
}

async function discoverStaticPageSeeds(config, keyword, page, args) {
  const pageUrl = format(config.pageUrl, { keyword: encodeURIComponent(keyword), keywordRaw: keyword, page });
  const response = await fetchText(pageUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'text/html,*/*;q=0.8',
  });
  if (response.text.includes('baxia')) {
    throw new Error(`${config.sourceName} page loads Baxia risk-control script; anonymous collection is restricted.`);
  }
  const seeds = [];
  for (const pattern of config.detailPatterns || []) {
    const regex = new RegExp(pattern, 'g');
    for (const match of response.text.matchAll(regex)) {
      const detailUrl = new URL(match[0], pageUrl).href;
      if (isAllowedUrl(detailUrl, config.allowedDomains)) {
        seeds.push({ detailUrl, jobId: pickJobId(detailUrl), metadata: {}, detailText: '' });
      }
    }
  }
  return seeds;
}

async function discoverAlibabaSeeds(config, keyword, page, args) {
  const pageUrl = format(config.pageUrl, { keyword: encodeURIComponent(keyword), keywordRaw: keyword, page });
  const payloads = await captureBrowserJson(
    pageUrl,
    (url) => url.includes('/position/search'),
    10000,
  );
  const payload = payloads.find((item) => Array.isArray(item?.content?.datas));
  if (!payload) {
    throw new Error(`${config.sourceName} browser page did not receive position/search JSON.`);
  }
  return payload.content.datas
    .map((item) => seedFromObject(item, config, pageUrl))
    .filter(Boolean);
}

async function discoverKuaishouSeeds(config, keyword, page, args) {
  const params = new URLSearchParams({
    name: keyword,
    pageNum: String(page),
    pageSize: String(args.pageSize),
  });
  const apiUrl = `${config.apiBase}/api/v1/open/positions/simple?${params}`;
  const response = await fetchText(apiUrl, {
    userAgent: args.userAgent,
    referer: config.defaultReferer,
    accept: 'application/json,text/plain,*/*',
  });
  let payload;
  try {
    payload = parseJsonResponse(response, apiUrl);
  } catch (error) {
    const payloads = await captureBrowserJson(
      `${config.defaultReferer}?keyword=${encodeURIComponent(keyword)}`,
      (url) => url.includes('/api/v1/open/positions/simple'),
      10000,
    );
    payload = payloads.find((item) => Array.isArray(item?.result?.list));
  }
  if (payload?.code !== 0 && payload?.code !== 200) {
    const payloads = await captureBrowserJson(
      `${config.defaultReferer}?keyword=${encodeURIComponent(keyword)}`,
      (url) => url.includes('/api/v1/open/positions/simple'),
      10000,
    );
    payload = payloads.find((item) => Array.isArray(item?.result?.list));
  }
  if (!payload || (payload.code !== 0 && payload.code !== 200)) {
    throw new Error(`Kuaishou API returned ${payload?.code}: ${payload?.message || payload?.msg || 'unknown error'}`);
  }
  const items = payload?.result?.list || payload?.result?.data || payload?.data?.list || [];
  return Array.isArray(items)
    ? items.map((item) => seedFromObject(item, config, apiUrl)).filter(Boolean)
    : [];
}

async function captureBrowserJson(pageUrl, urlPredicate, waitMs) {
  const playwright = await loadPlaywright();
  const errors = [];
  for (const candidate of browserCandidates(playwright)) {
    let browser;
    try {
      browser = await candidate.browserType.launch({ headless: true, ...candidate.launchOptions });
      const page = await browser.newPage({
        userAgent: candidate.userAgent,
      });
      const payloads = [];
      page.on('response', async (response) => {
        const url = response.url();
        if (!urlPredicate(url)) return;
        try {
          const text = await response.text();
          if (response.status() === 200 && text.trim().startsWith('{')) {
            payloads.push(JSON.parse(text));
          }
        } catch {
          // Ignore parse failures.
        }
      });
      await page.goto(pageUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await page.waitForTimeout(waitMs);
      await browser.close();
      if (payloads.length) return payloads;
      throw new Error(`Browser loaded ${pageUrl} but did not receive matching JSON.`);
    } catch (error) {
      errors.push(`${candidate.label}: ${error instanceof Error ? error.message : String(error)}`);
      if (browser) {
        try { await browser.close(); } catch {}
      }
    }
  }
  throw new Error(`Browser capture failed for ${pageUrl}: ${errors.join(' | ')}`);
}

function browserCandidates(playwright) {
  const chromiumUserAgent =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ' +
    '(KHTML, like Gecko) Chrome/120 Safari/537.36';
  const webkitUserAgent =
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 ' +
    '(KHTML, like Gecko) Version/17.4 Safari/605.1.15';
  const configuredChromium = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH?.trim();
  return [
    {
      label: configuredChromium ? 'configured-chromium' : 'playwright-chromium',
      browserType: playwright.chromium,
      launchOptions: configuredChromium ? { executablePath: configuredChromium } : {},
      userAgent: chromiumUserAgent,
    },
    {
      label: 'playwright-webkit-safari',
      browserType: playwright.webkit,
      launchOptions: {},
      userAgent: webkitUserAgent,
    },
  ];
}

function seedFromObject(item, config, baseUrl) {
  if (!item || typeof item !== 'object') return null;
  const title = firstValue(item, [
    'title',
    'name',
    'job_title',
    'jobTitle',
    'jobName',
    'publishName',
    'positionName',
    'positionNameOpen',
    'recruitPostName',
    'RecruitPostName',
  ]);
  const jobId = String(firstValue(item, [
    'jobId',
    'job_id',
    'positionId',
    'jobUnionId',
    'postId',
    'PostId',
    'recruitPostId',
    'RecruitPostId',
    'jdId',
    'jobAdId',
    'id',
  ]) || '');
  const urlValue = firstValue(item, ['url', 'detailUrl', 'detail_url', 'externalUrl', 'href', 'PostURL', 'positionUrl']);
  let detailUrl = '';
  if (typeof urlValue === 'string' && urlValue) {
    detailUrl = new URL(urlValue, baseUrl).href;
  } else if (jobId && config.detailUrlTemplate) {
    detailUrl = format(config.detailUrlTemplate, {
      job_id: encodeURIComponent(jobId),
      jobId: encodeURIComponent(jobId),
      job_id_raw: jobId,
    });
  }
  if (!title || !detailUrl || !isAllowedUrl(detailUrl, config.allowedDomains)) return null;
  return {
    detailUrl,
    jobId: jobId || pickJobId(detailUrl),
    metadata: item,
    detailText: config.preferDetailPage ? '' : extractJsonJobText(item),
  };
}

function extractJsonJobText(item) {
  const keys = [
    'title',
    'name',
    'job_title',
    'jobTitle',
    'jobName',
    'positionName',
    'RecruitPostName',
    'company',
    'companyName',
    'department',
    'city',
    'location',
    'LocationName',
    'BGName',
    'ProductName',
    'CategoryName',
    'publishDate',
    'LastUpdateTime',
    'description',
    'jobDescription',
    'jobDuty',
    'job_desc',
    'requirements',
    'jobQualification',
    'jobRequirement',
    'workRequire',
    'requirement',
    'Requirement',
    'workLocations',
    'categories',
    'degree',
    'experience',
    'publishTime',
    'modifyTime',
    'departmentName',
    'deptName',
    'requirement_org_name',
    'levelOneDeptName',
    'cityZhNames',
    'type',
    'larkJobCode',
    'positionDescription',
    'positionDescriptions',
    'positionRequirement',
    'responsibility',
    'Responsibility',
    'job_category',
    'job_location_list',
    'workArea',
    'workCityName',
    'workCity',
    'workLocation',
    'positionTypeName',
    'postCodeName',
    'pushTime',
    'ctime',
    'jobHighlights',
    'deptIntro',
    'refreshTime',
  ];
  return keys
    .filter((key) => item[key] != null && item[key] !== '')
    .map((key) => `${key}: ${typeof item[key] === 'object' ? JSON.stringify(item[key]) : item[key]}`)
    .join('\n');
}

function extractWebsiteInfo(html) {
  const marker = '<script id="js-websiteInfo" type="text/json">';
  const start = html.indexOf(marker);
  if (start === -1) return null;
  const bodyStart = start + marker.length;
  const end = html.indexOf('</script>', bodyStart);
  if (end === -1) return null;
  try {
    return JSON.parse(html.slice(bodyStart, end));
  } catch {
    return null;
  }
}

function parseJsonResponse(response, url) {
  const text = response.text.trim();
  if (!text.startsWith('{') && !text.startsWith('[') && !text.startsWith('"')) {
    throw new Error(`Expected JSON from ${url}, got ${response.contentType || 'unknown'}: ${text.slice(0, 80)}`);
  }
  const payload = JSON.parse(text);
  return typeof payload === 'string' ? JSON.parse(payload) : payload;
}

async function fetchText(url, options = {}) {
  if (options.transport === 'curl') return fetchTextWithCurl(url, options);
  const attempts = Math.max(1, Number(options.attempts || 3));
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), Number(options.timeoutMs || 30000));
    try {
      const response = await fetch(url, {
        method: options.method || 'GET',
        signal: controller.signal,
        headers: {
          'User-Agent': options.userAgent || DEFAULT_USER_AGENT,
          Accept: options.accept || 'application/json,text/html,*/*;q=0.8',
          ...(options.referer ? { Referer: options.referer } : {}),
          ...(options.headers || {}),
        },
        ...(options.body == null
          ? {}
          : { body: typeof options.body === 'string' ? options.body : JSON.stringify(options.body) }),
      });
      const text = await response.text();
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${text.slice(0, 200)}`);
      }
      return {
        text,
        contentType: response.headers.get('content-type') || '',
      };
    } catch (error) {
      lastError = error;
      if (attempt < attempts) {
        await new Promise((resolve) => setTimeout(resolve, 500 * (2 ** (attempt - 1))));
      }
    } finally {
      clearTimeout(timeout);
    }
  }
  const message = lastError instanceof Error ? lastError.message : String(lastError || 'unknown error');
  const cause = lastError && typeof lastError === 'object' && 'cause' in lastError
    ? lastError.cause
    : null;
  const causeMessage = cause && typeof cause === 'object' && 'message' in cause
    ? String(cause.message)
    : '';
  throw new Error(`Fetch failed after ${attempts} attempts for ${url}: ${message}${causeMessage ? ` (${causeMessage})` : ''}`);
}

async function fetchTextWithCurl(url, options = {}) {
  const args = [
    '--silent', '--show-error', '--location', '--http1.1', '--retry', '3',
    '--retry-all-errors', '--max-time', String(Math.ceil(Number(options.timeoutMs || 60000) / 1000)),
    '--request', options.method || 'GET', '--url', url,
  ];
  const headers = {
    'User-Agent': options.userAgent || DEFAULT_USER_AGENT,
    Accept: options.accept || 'application/json,text/html,*/*;q=0.8',
    ...(options.referer ? { Referer: options.referer } : {}),
    ...(options.headers || {}),
  };
  for (const [name, value] of Object.entries(headers)) args.push('--header', `${name}: ${value}`);
  const body = options.body == null
    ? ''
    : typeof options.body === 'string' ? options.body : JSON.stringify(options.body);
  if (body) args.push('--data-binary', '@-');
  return new Promise((resolve, reject) => {
    const child = spawn('curl', args, { stdio: ['pipe', 'pipe', 'pipe'] });
    const stdout = [];
    const stderr = [];
    child.stdout.on('data', (chunk) => stdout.push(chunk));
    child.stderr.on('data', (chunk) => stderr.push(chunk));
    child.on('error', reject);
    child.on('close', (code) => {
      const text = Buffer.concat(stdout).toString('utf8');
      const attempt = Number(options._curlAttempt || 1);
      if (code === 0 && !text.trim() && attempt < Number(options.attempts || 3)) {
        setTimeout(() => resolve(fetchTextWithCurl(url, { ...options, _curlAttempt: attempt + 1 })), 500 * attempt);
      } else if (code === 0) resolve({ text, contentType: '' });
      else reject(new Error(`curl exited ${code}: ${Buffer.concat(stderr).toString('utf8').trim()}`));
    });
    child.stdin.end(body);
  });
}


async function canFetch(url, userAgent) {
  try {
    const parsed = new URL(url);
    const robotsUrl = `${parsed.origin}/robots.txt`;
    const response = await fetch(robotsUrl, { headers: { 'User-Agent': userAgent } });
    if (response.status === 404) return true;
    if (!response.ok) return false;
    const text = await response.text();
    const rules = text.split(/\r?\n/).map((line) => line.trim());
    let applies = false;
    for (const line of rules) {
      const lower = line.toLowerCase();
      if (lower.startsWith('user-agent:')) {
        const value = line.split(':').slice(1).join(':').trim();
        applies = value === '*' || value === userAgent;
      }
      if (applies && lower.startsWith('disallow:')) {
        const value = line.split(':').slice(1).join(':').trim();
        if (value && parsed.pathname.startsWith(value)) return false;
      }
    }
    return true;
  } catch {
    return false;
  }
}

function extractText(value) {
  if (value.trim().startsWith('{') || value.trim().startsWith('[')) {
    return JSON.stringify(JSON.parse(value), null, 2);
  }
  return value
    .replace(/<script[\s\S]*?<\/script>/gi, '\n')
    .replace(/<style[\s\S]*?<\/style>/gi, '\n')
    .replace(/<[^>]+>/g, '\n')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .split(/\r?\n/)
    .map((line) => line.replace(/\s+/g, ' ').trim())
    .filter(Boolean)
    .join('\n');
}

function firstValue(item, keys) {
  const lowered = Object.fromEntries(Object.entries(item).map(([key, value]) => [key.toLowerCase(), value]));
  for (const key of keys) {
    if (item[key] != null && item[key] !== '') return item[key];
    const lowerValue = lowered[key.toLowerCase()];
    if (lowerValue != null && lowerValue !== '') return lowerValue;
  }
  return undefined;
}

function dedupeSeeds(seeds) {
  const seen = new Set();
  return seeds.filter((seed) => {
    if (seen.has(seed.detailUrl)) return false;
    seen.add(seed.detailUrl);
    return true;
  });
}

function isAllowedUrl(url, domains) {
  try {
    const parsed = new URL(url);
    return parsed.protocol.startsWith('http') && domains.some((domain) => parsed.hostname === domain || parsed.hostname.endsWith(`.${domain}`));
  } catch {
    return false;
  }
}

function pickJobId(url) {
  try {
    const parsed = new URL(url);
    const postId = parsed.searchParams.get('postId') || parsed.searchParams.get('postIdEnc') || parsed.searchParams.get('positionId') ||
      parsed.searchParams.get('jobId') || parsed.searchParams.get('id') || parsed.searchParams.get('jobUnionId');
    if (postId) return postId;
    const hashParams = new URLSearchParams(parsed.hash.split('?')[1] || '');
    const hashId = hashParams.get('id');
    if (hashId) return decodeHcmUrlValue(hashId) || hashId;
    const hashJobId = parsed.hash.match(/\/job\/([^/?#]+)/)?.[1];
    if (hashJobId) return hashJobId;
    return parsed.pathname.split('/').filter(Boolean).at(-1) || '';
  } catch {
    return '';
  }
}

function decodeHcmUrlValue(value) {
  if (!String(value).startsWith('_HB5_')) return '';
  try {
    const encoded = String(value).slice(5).replaceAll('a', '5').replaceAll('!', 'a');
    return Buffer.from(encoded, 'base64').toString('utf8');
  } catch {
    return '';
  }
}

function format(template, values) {
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (_, key) => values[key] ?? '');
}

function sleep(delay, jitter) {
  const ms = Math.max(0, delay) * 1000 + Math.random() * Math.max(0, jitter) * 1000;
  return new Promise((resolve) => setTimeout(resolve, ms));
}
