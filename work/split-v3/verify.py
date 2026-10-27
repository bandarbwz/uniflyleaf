"""Verify saved holdout files independently, without fitting any model."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

def read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

base=Path('data/splits/v3')
summary=json.loads((base/'split-summary.json').read_text())
core=read('data/processed/student_inquiries_core_v3.csv')
review={r['id']:r for r in read('data/review/record_review_v3.csv')}
train,test,manifest=[read(base/name)for name in ['train.csv','test.csv','manifest.csv']]
assert len(core)==1057 and len(train)==843 and len(test)==214
assert sha('data/processed/student_inquiries_core_v3.csv')==summary['input_sha256']
assert sha('data/review/record_review_v3.csv')==summary['review_sha256']
assert sha('references/student_inquiries_dataset.csv')=='764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef'
assert sha('work/split-v3/build.mjs')==summary['builder_sha256']
for name,value in summary['output_sha256'].items():assert sha(base/name)==value
ids=lambda rows:{r['id']for r in rows}
ti,vi,ci=ids(train),ids(test),ids(core)
assert len(ti)==len(train) and len(vi)==len(test)
assert ti.isdisjoint(vi) and ti|vi==ci
assert train==[r for r in core if r['id']in ti]
assert test==[r for r in core if r['id']in vi]
assert len(manifest)==len(ids(manifest))==1057
assert [r['id']for r in manifest]==[r['id']for r in core]
tg={review[i]['split_group']for i in ti}
vg={review[i]['split_group']for i in vi}
assert tg.isdisjoint(vg) and len(tg)==111 and len(vg)==46
assert {review[i]['family_id']for i in ti}.isdisjoint({review[i]['family_id']for i in vi})
assert {r['question'].strip().lower()for r in train}.isdisjoint({r['question'].strip().lower()for r in test})
labels={r['category']for r in core}
assert len(labels)==18 and labels=={r['category']for r in train}=={r['category']for r in test}
lookup={r['id']:r for r in core}
for row in manifest:
    i=row['id']
    assert row['partition']==('train'if i in ti else 'test')
    assert row['category']==lookup[i]['category']
    assert row['split_group']==review[i]['split_group']
    assert review[i]['experiment_role']=='core'
for dist in summary['class_distribution']:
    c=dist['category']
    a=[r for r in train if r['category']==c]
    b=[r for r in test if r['category']==c]
    assert len(a)==dist['train'] and len(b)==dist['test']
    assert len({review[r['id']]['split_group']for r in a})==dist['train_groups']>=2
    assert len({review[r['id']]['split_group']for r in b})==dist['test_groups']>=1
result={'status':'passed','train_rows':843,'test_rows':214,'train_groups':111,'test_groups':46,
        'categories_in_each_partition':18,'id_overlap':0,'split_group_overlap':0,'family_overlap':0,
        'exact_question_overlap':0,'all_core_records_used_once':True,'auxiliary_records_included':0,
        'saved_rows_equal_source_rows':True,'hash_checks_passed':True,'training_performed':False}
(base/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
