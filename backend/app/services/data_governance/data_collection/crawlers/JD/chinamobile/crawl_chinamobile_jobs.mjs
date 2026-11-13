#!/usr/bin/env node
import { constants, createHash, publicEncrypt, randomBytes } from 'node:crypto';
import { runJsonApiCrawler } from '../common/providers/index.mjs';

const publicKeyBody = 'MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAhbieIVi00W3W1i9hYVs1EY6iYLF936QV71fmFNtsATK3m7iEbgDNo222M2uRJ1fVFyt00OkwyJ/EzvLL7M2iWK7d3fs8OAwsJd0/tBGhFvJU9YUzGibvko3KfOiUr+CMLwrGY4cXyPUs/DHiwqVb+/JhvffKTzzpZxnmOZDY5G7q6FfLFmGueQI7h9NyqyTst1jrfJRq2QG2uDDuMNlYEjWNSHI7fg9F91xLhyNNKIO1a3dcpLi8HZEtm4mgs1+i2xH49EzVjLyFjep91nqNUrauXVr22DMGfuggeAzuRxlqo1bVNg9pC1EtcTg4GkWURf4FWngXo4ntHpGcd+hecwIDAQAB';
const publicKey = `-----BEGIN PUBLIC KEY-----\n${publicKeyBody.match(/.{1,64}/g).join('\n')}\n-----END PUBLIC KEY-----`;

function signedHeader() {
  const timestamp = Date.now();
  const secret = randomBytes(8).toString('base64url').slice(0, 10);
  const md5 = createHash('md5').update(`${timestamp}${secret}`).digest('hex');
  const encrypted = publicEncrypt({ key: publicKey, padding: constants.RSA_PKCS1_PADDING }, Buffer.from(secret)).toString('base64');
  const date = new Date(timestamp);
  const stamp = [date.getFullYear(), date.getMonth() + 1, date.getDate(), date.getHours(), date.getMinutes(), date.getSeconds()]
    .map((part, index) => String(part).padStart(index === 0 ? 4 : 2, '0')).join('') + String(date.getMilliseconds()).padStart(3, '0');
  const seed = `${timestamp},https://job.10086.cn/personal/job/?code=115,Netscape,5.0,Mozilla/5.0`;
  const random = String(parseInt(createHash('md5').update(seed).digest('hex').slice(25, 32), 16)).padStart(6, '0').slice(-6);
  return { version: '1.0', timestamp, digest: `${Buffer.from(md5).toString('base64')};${encrypted}`, conversationId: stamp + random };
}

process.exitCode = await runJsonApiCrawler({
  sourceName: '中国移动', sourceDomain: 'job.10086.cn', allowedDomains: ['job.10086.cn'],
  defaultReferer: 'https://job.10086.cn/personal/job/?code=115',
  keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://job.10086.cn/job-app/job/searchJobs.do', method: 'POST', transport: 'curl',
    headers: { 'Content-Type': 'application/json' },
    body: {
      serviceName: 'searchJobs', header: signedHeader(),
      data: { pageNo: page, pageSize, key: keyword, workYear: '', companyId: '', degree: '', publishTime: '', workType: '', type: '', category: '', subCategory: '', workCity: '', workProvince: '' },
    },
  }),
  extractItems: (payload) => payload?.data?.jobList || [],
  createSeed: (item) => ({
    detailUrl: `https://job.10086.cn/personal/job/detail.html?id=${encodeURIComponent(item.id || '')}${String(item.type) === '1' ? '&typess=1' : ''}`,
    jobId: String(item.id || ''), metadata: { title: item.name, raw_item: item },
    detailText: [
      `职位名称：${item.name || ''}`, `招聘单位：${item.companyShortName || item.company || ''}`,
      `工作地点：${[item.province, item.city, item.address].filter(Boolean).join('-')}`,
      `职位类别：${item.categoryName || item.subCategoryName || ''}`, `列表原始信息：${JSON.stringify(item)}`,
    ].join('\n'),
  }),
});
