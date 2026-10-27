"""Independent saved-file verification; no training or train/test partition."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

def read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def expand(text):
    result = set()
    for part in text.split(','):
        bounds = [int(x) for x in part.split('-')]
        result.update(range(bounds[0], bounds[-1]+1))
    return result

hashes = {
 'references/student_inquiries_dataset.csv':'764f851c9e76bdedbd0f056f7c19637e8074c41820fcd2123afed2ed3c9baaef',
 'references/GROUP ASSIGNMENT - NLP.docx':'8f6d0882af29895043623e97c62a2a5025d05bc9790f2fd598ba51337f342bf9',
 'references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf':'ef932fdd8cc0e9a014e3b6a5b8e1de25c7b24c940b253d760a8bb513cf0c9cd8',
 'references/FOIT_HOP_contacts.png':'901d51c2157954b7f7ba3287408f811e6c1ec05fe0b5687796276f2bcfd74e2e',
 'references/FOIT_add_drop_subject_request.png':'bc2e4ca7772c071f23a218a81e88a20065c2f29b980b0d34abffe524fae61983',
 'data/processed/student_inquiries_v1.csv':'e4d7918dd96753b8398b267871bdddcf79eb6399016180a194a74e4b68e9d4cd',
 'data/processed/student_inquiries_v2.csv':'97dd863990a26260f00c69303728819bd909d9c5e7065fb4e9679a597af16e03',
}
for path, expected in hashes.items():
    assert sha(path) == expected, path
before = read('data/processed/student_inquiries_v2.csv')
after = read('data/processed/student_inquiries_v3.csv')
core = read('data/processed/student_inquiries_core_v3.csv')
ledger = read('data/review/corrections_v3.csv')
reviews = read('data/review/record_review_v3.csv')
families = read('data/review/semantic_groups_v3.csv')
assert len(after) == len(before) == len(reviews) == 1080
assert len(core) == 1057 >= 1000
assert [r['id'] for r in after] == [r['id'] for r in before]
assert [r['id'] for r in reviews] == [r['id'] for r in after]
for data in [after,core]:
    assert all(set(r)=={'id','question','category','source_section'} for r in data)
    assert all(all(v and v.strip() for v in r.values()) for r in data)
    assert len({r['id'] for r in data}) == len(data)
    assert len({r['question'].strip().lower() for r in data}) == len(data)
    assert {r['category'] for r in data} == {r['category'] for r in before}
replay = {r['id']:dict(r) for r in before}
assert len(ledger) == len({(r['original_id'],r['field']) for r in ledger}) == 700
for c in ledger:
    assert c['action']=='edit'
    assert replay[c['original_id']][c['field']]==c['old_value']
    assert c['old_value'] != c['new_value']
    replay[c['original_id']][c['field']]=c['new_value']
assert list(replay.values()) == after
expected_categories = {211:'Grading',256:'Graduation',302:'Deferment',354:'Fees & Payment',834:'Change Programme',835:'Change Programme',962:'Hostel',963:'Hostel',1014:'Fees & Payment'}
assert {int(c['original_id']):c['new_value'] for c in ledger if c['field']=='category'} == expected_categories
assert {int(c['original_id']) for c in ledger if c['field']=='question'} == expand('1,3,29,76,114,115,198,218,226,227,232,233,254,295,375,407,558,562,575,585,586,591,592,686,691,807,813,929,977,1035,1071')
assert Counter(c['field'] for c in ledger)=={'question':31,'category':9,'source_section':660}
aux=expand('40-42,214,216,243,423,560,581,595,596,600-603,640-642,695,703,709,723,961')
assert core == [r for r in after if int(r['id']) not in aux]
family_by_id={r['family_id']:r for r in families}
assert len(family_by_id)==len(families)==167
seen=set()
for f in families:
    members=f['record_ids'].split(';')
    assert len(members)==int(f['record_count'])
    assert int(f['core_count'])==sum(int(i) not in aux for i in members)
    assert not seen.intersection(members)
    seen.update(members)
assert seen==set(replay)
for r in reviews:
    data=replay[r['id']]
    assert all(r[k]==data[k] for k in ['question','category','source_section'])
    assert r['label_status']=='label_reviewed' and r['answer_handling'] and r['source_page']
    f=family_by_id[r['family_id']]
    assert r['id'] in f['record_ids'].split(';')
    assert r['split_group']==f['split_group']
    assert (r['experiment_role']=='core') == (int(r['id']) not in aux)
    # Expanded semicolon/hyphen page notation stays inside the 59-page reference.
    assert all(1<=p<=59 for p in expand(r['source_page'].replace(';',',')))
groups=defaultdict(set)
for r in reviews:
    if r['experiment_role']=='core':groups[r['category']].add(r['split_group'])
assert min(map(len,groups.values()))==3
assert len({r['split_group']for r in reviews if r['experiment_role']=='core'})==157
screen=json.loads(Path('work/data-correction-v3/lexical-screen.json').read_text())
assert len(screen)==13 and all(p['disposition']=='keep_distinct' and p['reason'] for p in screen)
result={
 'status':'passed','all_references_and_prior_versions_unchanged':True,
 'reviewed_records':1080,'core_records':1057,'auxiliary_records':23,'categories':18,
 'field_edits':dict(Counter(c['field']for c in ledger)),
 'modified_records':len({c['original_id']for c in ledger}),
 'source_families':167,'core_split_groups':157,'cross_group_lexical_pairs_reviewed':13,
 'records_with_answerability_caveats':sum(r['answerability_status']!='supported_in_supplied_handbook'for r in reviews),
 'core_category_counts':dict(sorted(Counter(r['category']for r in core).items())),
 'core_groups_per_category':{c:len(g)for c,g in sorted(groups.items())},
 'file_hashes':{p:sha(p)for p in ['data/processed/student_inquiries_v3.csv','data/processed/student_inquiries_core_v3.csv','data/review/corrections_v3.csv','data/review/record_review_v3.csv','data/review/semantic_groups_v3.csv']},
 'classification_review_complete':True,'actual_split_and_training_performed':False,
 'current_policy_applicability_verified':False,
}
Path('work/data-correction-v3/validation.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
