"""Independent CSV-level verification of the approved first data correction batch."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'references/student_inquiries_dataset.csv'
DERIVED = ROOT / 'data/processed/student_inquiries_v1.csv'
LEDGER = ROOT / 'data/review/corrections_v1.csv'
FIELDS = ['id', 'question', 'category', 'source_section']


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        records = list(reader)
        return reader.fieldnames, records


source_fields, original = read_csv(SOURCE)
derived_fields, actual = read_csv(DERIVED)
ledger_fields, ledger = read_csv(LEDGER)
assert source_fields == derived_fields == FIELDS
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == '764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef'
assert len(original) == 1083 and len(actual) == 1080
assert all(set(row) == set(FIELDS) and all(row[field].strip() for field in FIELDS) for row in actual)
original_by_id = {row['id']: row for row in original}
actual_by_id = {row['id']: row for row in actual}
assert len(actual_by_id) == 1080
assert set(original_by_id) - set(actual_by_id) == {'336', '943', '945'}
assert set(actual_by_id) <= set(original_by_id)
assert [r['id'] for r in actual] == [r['id'] for r in original if r['id'] not in {'336', '943', '945'}]
assert len({row['question'].strip().lower() for row in actual}) == 1080
assert {row['category'] for row in actual} == {row['category'] for row in original}

expected_changes = {}
for record_id in ['387', '388', '391']:
    expected_changes[(record_id, 'category')] = 'Visa / Student Pass'
for record_id in ['334', '335']:
    expected_changes[(record_id, 'category')] = 'Examination'
expected_changes[('433', 'category')] = 'Grading'
expected_changes[('615', 'question')] = 'What GPA is required for Student Pass renewal?'
expected_changes[('557', 'question')] = 'Does transferring relevant grades from my previous programme require School approval when changing programme?'
for record_id in range(424, 459):
    expected_changes[(str(record_id), 'source_section')] = 'Performance Evaluation for Undergraduate Program'

observed_changes = {}
for row in actual:
    old = original_by_id[row['id']]
    for field in FIELDS:
        if row[field] != old[field]:
            observed_changes[(row['id'], field)] = row[field]
assert observed_changes == expected_changes, 'Unexpected or missing field changes'
assert Counter(field for _, field in observed_changes) == {'category': 6, 'question': 2, 'source_section': 35}
assert len({record_id for record_id, _ in observed_changes}) == 42

assert len(ledger) == 46
assert len({(r['original_id'], r['action'], r['field']) for r in ledger}) == 46
assert Counter(r['action'] for r in ledger) == {'edit': 43, 'exclude_duplicate': 3}
replayed = {key: dict(value) for key, value in original_by_id.items()}
expected_retained = {'336': '429', '943': '265', '945': '267'}
for entry in ledger:
    record_id = entry['original_id']
    assert entry['reason'] and entry['rule_id']
    assert entry['approval_date'] == '2026-10-27'
    assert entry['source_file'] == 'references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf'
    assert entry['source_page'] in {'8', '16', '17', '18', '28'}
    if entry['action'] == 'edit':
        field = entry['field']
        assert replayed[record_id][field] == entry['old_value']
        assert expected_changes[(record_id, field)] == entry['new_value']
        assert entry['retained_id'] == ''
        replayed[record_id][field] = entry['new_value']
    else:
        assert entry['action'] == 'exclude_duplicate'
        assert entry['field'] == 'record' and entry['new_value'] == ''
        assert entry['retained_id'] == expected_retained[record_id]
        assert json.loads(entry['old_value']) == replayed[record_id]
        kept = replayed[entry['retained_id']]
        assert kept['question'].strip().lower() == replayed[record_id]['question'].strip().lower()
        assert kept['category'] == ('Examination' if record_id == '336' else 'Fees & Payment')
        del replayed[record_id]
assert list(replayed.values()) == actual, 'Ledger replay does not reproduce version 1'

summary = {
    'source_rows': len(original), 'derived_rows': len(actual),
    'categories': len({r['category'] for r in actual}),
    'unique_normalized_questions': len({r['question'].strip().lower() for r in actual}),
    'modified_records': 42, 'field_edits': len(observed_changes),
    'excluded_ids': [336, 943, 945], 'ledger_entries': len(ledger),
    'ledger_replay_matches': True, 'only_approved_changes': True,
    'class_counts': dict(sorted(Counter(r['category'] for r in actual).items())),
    'source_hash': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    'derived_hash': hashlib.sha256(DERIVED.read_bytes()).hexdigest(),
}
(ROOT / 'work/data-correction-v1/validation.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
