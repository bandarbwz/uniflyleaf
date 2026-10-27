import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { Workbook } from '@oai/artifact-tool';

// Reproduce only the user-approved first correction batch. No model fitting.
const root = fileURLToPath(new URL('../..', import.meta.url));
const work = path.join(root, 'work/data-correction-v1');
const inputPath = path.join(root, 'references/student_inquiries_dataset.csv');
const outputPath = path.join(root, 'data/processed/student_inquiries_v1.csv');
const ledgerPath = path.join(root, 'data/review/corrections_v1.csv');
const expectedSourceHash = '764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef';
const hash = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const sourceBytes = await fs.readFile(inputPath);
assert.equal(hash(sourceBytes), expectedSourceHash, 'Source differs from reviewed original');
const source = await Workbook.fromCSV(sourceBytes.toString('utf8').replace(/^\uFEFF/, ''), { sheetName: 'Original' });
const sourceSheet = source.worksheets.getItem('Original');
const matrix = sourceSheet.getRange('A1:D1084').values;
const headers = ['id', 'question', 'category', 'source_section'];
assert.deepEqual(matrix[0], headers);
const originals = matrix.slice(1).map(values => Object.fromEntries(headers.map((key, i) => [key, String(values[i])])));
assert.equal(originals.length, 1083);
assert.deepEqual(originals.map(row => Number(row.id)), Array.from({ length: 1083 }, (_, i) => i + 1));

function previewFormat(sheet, lastRow) {
  sheet.getRange(`A1:D${lastRow}`).format.font = { name: 'Arial', size: 11 };
  sheet.getRange(`A1:D${lastRow}`).format.wrapText = true;
  sheet.getRange(`A1:D${lastRow}`).format.verticalAlignment = 'top';
  sheet.getRange(`A1:D${lastRow}`).format.rowHeightPx = 72;
  for (const [column, width] of [['A', 65], ['B', 650], ['C', 210], ['D', 365]]) {
    sheet.getRange(`${column}1:${column}${lastRow}`).format.columnWidthPx = width;
  }
  sheet.getRange('A1:D1').format.rowHeightPx = 30;
  sheet.getRange('A1:D1').format.font.bold = true;
}

if (process.argv.includes('--preview-source')) {
  previewFormat(sourceSheet, 5);
  const image = await source.render({ sheetName: 'Original', range: 'A1:D5', scale: 1, format: 'png' });
  await fs.writeFile(path.join(work, 'source-preview.png'), new Uint8Array(await image.arrayBuffer()));
  console.log(JSON.stringify({ sourceRows: originals.length, sourceHash: expectedSourceHash, preview: 'source-preview.png' }));
  process.exit(0);
}

const records = new Map(originals.map(row => [row.id, { ...row }]));
const ledger = [];
const sourceFile = 'references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf';
const ledgerHeaders = ['original_id', 'action', 'field', 'old_value', 'new_value', 'retained_id', 'reason', 'source_file', 'source_page', 'rule_id', 'approval_date'];

function edit(id, field, expected, value, reason, page, rule) {
  const row = records.get(String(id));
  assert.ok(row, `Missing record ${id}`);
  assert.equal(row[field], expected, `Unexpected original value for ${id}.${field}`);
  assert.notEqual(expected, value);
  ledger.push([String(id), 'edit', field, expected, value, '', reason, sourceFile, String(page), rule, '2026-10-27']);
  row[field] = value;
}

for (const id of [387, 388, 391]) {
  edit(id, 'category', 'Attendance', 'Visa / Student Pass',
    'The primary intent concerns holding or renewing a student pass, rather than a standalone attendance requirement.',
    id === 391 ? 18 : 17, 'L01');
}
for (const id of [334, 335]) {
  edit(id, 'category', 'Grading', 'Examination',
    'The primary intent concerns sitting or missing a final examination. Exam absence consequences use the Examination label.',
    8, 'L02');
}
edit(433, 'category', 'Examination', 'Grading',
  'Conversion of accumulated numerical scores to letter grades is a Grading intent.', 8, 'L03');

edit(615, 'question', 'What CGPA is required for Student Pass renewal?',
  'What GPA is required for Student Pass renewal?',
  'The renewal passage specifies GPA 2.0, not CGPA. No other renewal wording is changed in this batch.', 18, 'Q01');
edit(557, 'question', 'Does changing programme require approval from the School?',
  'Does transferring relevant grades from my previous programme require School approval when changing programme?',
  'School approval in the source applies to transferring relevant previous-programme grades, rather than explicitly to the programme change itself.',
  16, 'Q02');

for (let id = 424; id <= 458; id++) {
  edit(id, 'source_section', 'Examination Rules and Regulations',
    'Performance Evaluation for Undergraduate Program',
    'The assessment and grade provisions supporting this question appear in section 6 on page 8, rather than the examination conduct rules.',
    8, 'S01');
}

for (const [removed, retained, rule, page] of [[943, 265, 'L04', 28], [945, 267, 'L04', 28], [336, 429, 'L02', 8]]) {
  const old = records.get(String(removed));
  const keep = records.get(String(retained));
  assert.equal(old.question.trim().toLowerCase(), keep.question.trim().toLowerCase());
  const reason = rule === 'L04'
    ? `Exact duplicate of ${retained}. Refund-calculation questions use Fees & Payment; this label decision does not resolve interpretation of the refund policy.`
    : `Exact duplicate of ${retained}. Consequences of missing an examination use Examination, including the resulting incomplete status.`;
  ledger.push([String(removed), 'exclude_duplicate', 'record', JSON.stringify(old), '', String(retained), reason, sourceFile, String(page), rule, '2026-10-27']);
  records.delete(String(removed));
}

const rows = [...records.values()];
assert.equal(rows.length, 1080);
assert.equal(new Set(rows.map(row => row.category)).size, 18);
assert.equal(new Set(rows.map(row => row.question.trim().toLowerCase())).size, 1080, 'A duplicate was introduced');
assert.ok(rows.every(row => headers.every(key => row[key].trim().length > 0)));
assert.equal(ledger.length, 46);
assert.equal(new Set(ledger.filter(row => row[1] === 'edit').map(row => row[0])).size, 42);
ledger.sort((a, b) => Number(a[0]) - Number(b[0]) || a[2].localeCompare(b[2]));

const derived = Workbook.create();
const derivedSheet = derived.worksheets.add('Data');
derivedSheet.getRange(`A1:D${rows.length + 1}`).values = [headers, ...rows.map(row => headers.map(key => row[key]))];
derived.recalculate();
const audit = Workbook.create();
const auditSheet = audit.worksheets.add('Corrections');
auditSheet.getRange(`A1:K${ledger.length + 1}`).values = [ledgerHeaders, ...ledger];
audit.recalculate();

// CSV is the requested ML dataset format. Serialize the authored cell values
// with RFC 4180 quoting, without adding workbook formatting or index columns.
function toCsv(values) {
  return values.map(row => row.map(value => {
    const text = value == null ? '' : String(value);
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }).join(',')).join('\r\n') + '\r\n';
}
const dataCsv = toCsv(derivedSheet.getRange(`A1:D${rows.length + 1}`).values);
const auditCsv = toCsv(auditSheet.getRange(`A1:K${ledger.length + 1}`).values);
for (const [target, content] of [[outputPath, dataCsv], [ledgerPath, auditCsv]]) {
  await fs.mkdir(path.dirname(target), { recursive: true });
  try {
    const existing = await fs.readFile(target, 'utf8');
    assert.equal(existing, content, `Refusing to overwrite an existing different file: ${target}`);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    await fs.writeFile(target, content, { flag: 'wx' });
  }
}
assert.equal(hash(await fs.readFile(inputPath)), expectedSourceHash, 'Original file changed');

const preview = Workbook.create();
const previewSheet = preview.worksheets.add('Corrected samples');
const sampleIds = ['265', '334', '387', '391', '429', '433', '557', '615'];
previewSheet.getRange('A1:D9').values = [headers, ...sampleIds.map(id => headers.map(key => records.get(id)[key]))];
previewFormat(previewSheet, 9);
preview.recalculate();
const image = await preview.render({ sheetName: 'Corrected samples', range: 'A1:D9', scale: 1, format: 'png' });
await fs.writeFile(path.join(work, 'corrected-preview.png'), new Uint8Array(await image.arrayBuffer()));
console.log(JSON.stringify({ outputRows: rows.length, categories: 18, modifiedRecords: 42, fieldEdits: 43, exclusions: 3, ledgerRows: ledger.length, outputHash: hash(Buffer.from(dataCsv)), sourceUnchanged: true }));
