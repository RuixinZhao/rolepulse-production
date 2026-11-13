import fs from 'node:fs/promises';
import path from 'node:path';

function formatRawBlock(record, index) {
  const { detail_jd_text_raw: detailText, ...metadata } = record;
  const detail = String(detailText || '');
  return [`===== JD ${index} START =====\n`, 'metadata_and_list_item_raw:\n', JSON.stringify(metadata, null, 2),
    '\n\ndetail_jd_text_raw:\n', detail, detail.endsWith('\n') ? '' : '\n', `===== JD ${index} END =====\n\n`].join('');
}

export async function appendRawBlock(outputPath, record, index) {
  await fs.appendFile(outputPath, formatRawBlock(record, index), 'utf8');
}

export async function writeRawBlocks(outputPath, records, issues, config) {
  await fs.mkdir(path.dirname(outputPath), { recursive: true });
  const chunks = records.map((record, index) => formatRawBlock(record, index + 1));
  issues.forEach((issue, index) => {
    chunks.push(`===== CRAWL ISSUE ${index + 1} START =====\n`);
    chunks.push(JSON.stringify({ record_type: 'crawl_issue', source_name: config.sourceName,
      crawled_at: new Date().toISOString(), ...issue }, null, 2));
    chunks.push(`\n===== CRAWL ISSUE ${index + 1} END =====\n\n`);
  });
  await fs.writeFile(outputPath, chunks.join(''), 'utf8');
}
