"""Independent saved-file checks for the approved v1-to-v2 correction batch."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

def read(path):
    with open(path, encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

assert sha('references/student_inquiries_dataset.csv') == '764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef'
assert sha('data/processed/student_inquiries_v1.csv') == 'e4d7918dd96753b8398b267871bdddcf79eb6399016180a194a74e4b68e9d4cd'
before = read('data/processed/student_inquiries_v1.csv')
after = read('data/processed/student_inquiries_v2.csv')
ledger = read('data/review/corrections_v2.csv')
assert len(before) == len(after) == 1080
assert [r['id'] for r in before] == [r['id'] for r in after]
assert len({r['id'] for r in after}) == 1080
assert len({r['question'].strip().lower() for r in after}) == 1080
assert all(set(r) == {'id','question','category','source_section'} and all(v.strip() for v in r.values()) for r in after)
assert {r['category'] for r in before} == {r['category'] for r in after}
visa = {376,377,379,380,381,382,383,385,389,390,392,414,415,416,417,420,421}
fees = {938,939,940,941,942,944,946,947,948,949,950,951,952,953,954,955,956,957,958,959,960}
questions = {347,348,420,424,547,548,550,616,617,658,659,660,789,790,858,863,864,866,867}
expected = {(i,'category') for i in visa|fees|{616}} | {(i,'question') for i in questions} | {(616,'source_section')}
actual = {(int(a['id']),key) for a,b in zip(before,after) for key in a if a[key] != b[key]}
assert actual == expected
assert len(actual) == len(ledger) == 59
assert len({i for i,k in actual}) == 56
replay = {r['id']:dict(r) for r in before}
for change in ledger:
    assert change['action'] == 'edit'
    row = replay[change['original_id']]
    assert row[change['field']] == change['old_value']
    row[change['field']] = change['new_value']
assert list(replay.values()) == after
for row in after:
    i = int(row['id'])
    if i in visa: assert row['category'] == 'Visa / Student Pass'
    if i in fees: assert row['category'] == 'Fees & Payment'
    if i == 616: assert row['category'] == 'Grading' and row['source_section'] == 'Academic Standing'
for name,count in [('paraphrase_review_v2.csv',12),('answerability_review_v2.csv',15)]:
    review=read('data/review/'+name)
    assert len(review)==count
    for r in review:
        assert all(i in replay for i in r['record_ids'].split(';') if i)
result = dict(status='passed',records=1080,categories=18,modified_records=56,field_edits=59,
              field_counts=dict(Counter(c['field'] for c in ledger)),
              category_counts=dict(sorted(Counter(r['category'] for r in after).items())),
              output_sha256=sha('data/processed/student_inquiries_v2.csv'),
              original_and_v1_unchanged=True,ledger_replay_matches=True,training_ready=False)
Path('work/data-correction-v1/validation-v2.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
