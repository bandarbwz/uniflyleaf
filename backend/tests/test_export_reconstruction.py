"""Synthetic JSON files only. Never reads actual downloaded account data."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

PATH=Path(__file__).resolve().parents[2]/'scripts/reconstruct-personal-export.py'
spec=importlib.util.spec_from_file_location('reconstruct_export',PATH)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
ID='00000000-0000-4000-8000-000000000001'

def fixture(folder,duplicate=False):
    records={'account':{'id':ID,'email':None,'created_at':'2026-11-20','email_confirmed_at':None,'providers':[]},'profile':None,'guest_trial':None}
    entries=[]
    for section,value in records.items():
        raw=json.dumps(value).encode();entries.append({'section':section,'record_id':section,'encoding':'utf8-json-base64','offset':0,'total_bytes':len(raw),'data':base64.b64encode(raw).decode()})
    if duplicate:entries.append(entries[0])
    payload=json.dumps(entries);digest=hashlib.sha256(payload.encode()).hexdigest();chain=hashlib.sha256(('0'*64+'1:'+digest).encode()).hexdigest()
    part={'format':'uniflyleaf.personal-data.part.v1','export_id':ID,'part_number':1,'payload_json':payload,'sha256':digest,'chain_sha256':chain}
    manifest={'format':'uniflyleaf.personal-data.manifest.v1','complete':True,'export_id':ID,'exported_at':'2026-11-20','part_count':1,'filename_pattern':f'uniflyleaf-{ID}-part-{{number}}.json','chain_sha256':chain,'record_counts':{s:int(s in records) for s in module.SECTIONS}}
    (folder/f'uniflyleaf-{ID}-part-1.json').write_text(json.dumps(part));path=folder/'manifest.json';path.write_text(json.dumps(manifest));return path,manifest

def test_empty_account_reconstruction_and_existing_output_preserved(tmp_path):
    manifest,_=fixture(tmp_path);output=tmp_path/'complete.json';module.reconstruct(manifest,output)
    assert json.loads(output.read_text())['complete'] is True
    original=output.read_bytes()
    with pytest.raises(ValueError):module.reconstruct(manifest,output)
    assert output.read_bytes()==original

@pytest.mark.parametrize('failure',['missing','duplicate','mixed','incomplete','unsafe_path'])
def test_incomplete_or_mixed_records_never_publish_a_complete_output(tmp_path,failure):
    path,manifest=fixture(tmp_path,duplicate=failure=='duplicate');part=tmp_path/f'uniflyleaf-{ID}-part-1.json'
    if failure=='missing':part.unlink()
    if failure=='mixed':
        value=json.loads(part.read_text());value['export_id']='other';part.write_text(json.dumps(value))
    if failure=='incomplete':manifest['complete']=False
    if failure=='unsafe_path':manifest['filename_pattern']='../../private-{number}.json'
    path.write_text(json.dumps(manifest));output=tmp_path/'must-not-exist.json'
    with pytest.raises(Exception):module.reconstruct(path,output)
    assert not output.exists()
