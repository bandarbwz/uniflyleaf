#!/usr/bin/env python3
"""Offline JSON-only reconstruction. Private scratch space; no network or credentials."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from uuid import UUID

SECTIONS={'account','profile','guest_trial','conversations','messages','feedback','university_submissions','usage','attachments'}
ARRAYS=('conversations','messages','feedback','university_submissions','usage')
FIELDS={
 'account':{'id','email','created_at','email_confirmed_at','providers'},
 'profile':{'name','university','photo'},
 'guest_trial':{'completed_at','question','answer'},
 'conversations':{'id','title','revision','updated_at','pinned','title_custom'},
 'messages':{'conversation_id','turn','question','context_query','answer'},
 'feedback':{'id','conversation_id','note','created_at'},
 'university_submissions':{'id','name','status','created_at','handbook'},
 'usage':{'day','used'},
}


def require(condition,message):
    if not condition:
        raise ValueError(message)


def read_json(path,limit):
    with path.open('rb') as source:
        raw=source.read(limit+1)
    require(len(raw)<=limit,'JSON file exceeds its bounded size')
    return json.loads(raw)


def reconstruct(manifest_path,output):
    manifest_path,output=Path(manifest_path),Path(output)
    manifest=read_json(manifest_path,65536)
    export_id=str(UUID(manifest['export_id']))
    require(manifest['format']=='uniflyleaf.personal-data.manifest.v1' and manifest['complete'] is True,'Incomplete manifest')
    require(type(manifest['part_count']) is int and manifest['part_count']>0,'Invalid part count')
    require(set(manifest['record_counts'])==SECTIONS,'Invalid record counts')
    require(manifest['filename_pattern']==f'uniflyleaf-{export_id}-part-{{number}}.json','Unsafe filename pattern')
    require(not output.exists(),'Output already exists; choose a new filename')
    with tempfile.TemporaryDirectory(prefix='uf-json-reconstruction-') as scratch:
        db_path=Path(scratch)/'chunks.sqlite'
        db=sqlite3.connect(db_path);os.chmod(db_path,0o600)
        try:
            db.execute('create table chunks(section text,rid text,off integer,total integer,data blob,seq integer,primary key(section,rid,off))')
            chain='0'*64
            for number in range(1,manifest['part_count']+1):
                part=read_json(manifest_path.parent/f'uniflyleaf-{export_id}-part-{number}.json',786432)
                require(set(part)=={'format','export_id','part_number','payload_json','sha256','chain_sha256'},'Unexpected part fields')
                require(part['format']=='uniflyleaf.personal-data.part.v1' and part['export_id']==export_id and part['part_number']==number,'Mixed or misnumbered parts')
                digest=hashlib.sha256(part['payload_json'].encode()).hexdigest()
                require(digest==part['sha256'],'Part checksum mismatch')
                chain=hashlib.sha256((chain+str(number)+':'+digest).encode()).hexdigest()
                require(chain==part['chain_sha256'],'Part hash-chain mismatch')
                entries=json.loads(part['payload_json'])
                require(isinstance(entries,list) and 1<=len(entries)<=64,'Invalid entries')
                size=0
                for i,entry in enumerate(entries):
                    require(set(entry)=={'section','record_id','encoding','offset','total_bytes','data'},'Unexpected entry fields')
                    section=entry['section'];require(section in SECTIONS,'Unknown section')
                    require(entry['encoding']==('base64' if section=='attachments' else 'utf8-json-base64'),'Invalid entry encoding')
                    raw=base64.b64decode(entry['data'],validate=True);size+=len(raw)
                    require(type(entry['offset']) is int and type(entry['total_bytes']) is int and entry['offset']>=0 and 0<len(raw)<=131072 and entry['offset']+len(raw)<=entry['total_bytes'],'Invalid chunk bounds')
                    db.execute('insert into chunks values(?,?,?,?,?,?)',(section,entry['record_id'],entry['offset'],entry['total_bytes'],raw,number*64+i))
                require(size<=262144,'Part exceeds byte budget')
            require(chain==manifest['chain_sha256'],'Incomplete or altered export chain')
            counts={s:0 for s in SECTIONS}
            for section,rid in db.execute('select section,rid from chunks group by section,rid'):
                off=0;total=None
                for position,expected,raw in db.execute('select off,total,data from chunks where section=? and rid=? order by off',(section,rid)):
                    require(position==off and (total is None or expected==total),'Missing, overlapping or mixed chunks')
                    total=expected;off+=len(raw)
                require(off==total,'Truncated record or attachment');counts[section]+=1
            require(counts==manifest['record_counts'],'Missing or extra records')
            require(all(counts[s]==1 for s in ('account','profile','guest_trial')),'Missing singleton records')
            used=set()
            def record(section,rid):
                rows=db.execute('select data from chunks where section=? and rid=? order by off',(section,rid))
                # Binary attachments never enter this in-memory metadata buffer.
                data=bytearray()
                for (raw,) in rows:
                    data.extend(raw)
                    require(len(data)<=16777216,'Metadata record exceeds safe reconstruction size')
                value=json.loads(data)
                require((value is None and section in ('profile','guest_trial')) or isinstance(value,dict) and set(value)==FIELDS[section],'Unexpected record fields')
                if value and 'answer' in value:
                    a=value['answer'];require(set(a)=={'status','text','sources'},'Unexpected answer fields')
                    for source in a['sources']:
                        require(set(source)=={'id','title','pdf_page','quote','document'},'Unexpected citation fields')
                return value
            def write_record(target,section,rid):
                value=record(section,rid)
                binary_field='photo' if section=='profile' else 'handbook' if section=='university_submissions' else None
                binary=value.get(binary_field) if isinstance(value,dict) and binary_field else None
                if binary is None:
                    target.write(json.dumps(value,ensure_ascii=False));return
                require(set(binary)=={'encoding','media_type','attachment_id'} and binary['encoding']=='base64','Invalid binary reference')
                attachment=binary['attachment_id'];require(attachment not in used,'Duplicate attachment reference');used.add(attachment)
                require(db.execute("select 1 from chunks where section='attachments' and rid=?",(attachment,)).fetchone() is not None,'Missing attachment')
                del value[binary_field]
                prefix=json.dumps(value,ensure_ascii=False);target.write(prefix[:-1]+','+json.dumps(binary_field)+':'+json.dumps({'encoding':'base64','media_type':binary['media_type']})[:-1]+',"data":"')
                carry=b''
                for (raw,) in db.execute("select data from chunks where section='attachments' and rid=? order by off",(attachment,)):
                    raw=carry+raw;end=len(raw)//3*3
                    target.write(base64.b64encode(raw[:end]).decode());carry=raw[end:]
                target.write(base64.b64encode(carry).decode()+'"}}')
            # Create a private file beside the requested destination, publish only after full validation.
            temporary=None
            try:
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=output.parent,prefix='.uf-export-',delete=False) as target:
                    temporary=Path(target.name)
                    target.write('{"format":"uniflyleaf.personal-data.v1","complete":true,"exported_at":'+json.dumps(manifest['exported_at']))
                    for section in ('account','profile','guest_trial')+ARRAYS:
                        target.write(','+json.dumps(section)+':')
                        rows=db.execute('select rid,min(seq) first from chunks where section=? group by rid order by first',(section,))
                        if section in ARRAYS:target.write('[')
                        first=True
                        for rid,_ in rows:
                            if not first:target.write(',')
                            write_record(target,section,rid);first=False
                        if section in ARRAYS:target.write(']')
                    target.write('}')
                    require(len(used)==counts['attachments'],'Unreferenced attachments')
                    target.flush();os.fsync(target.fileno())
                os.link(temporary,output)  # Atomic, no overwrite of an existing output.
            finally:
                if temporary is not None:temporary.unlink(missing_ok=True)
        finally:
            db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args()
    try:
        reconstruct(args.manifest,args.output)
    except Exception as error:
        parser.exit(1,'Reconstruction failed; no complete file was published ('+type(error).__name__+'). Check the manifest and all numbered parts.\n')
    print('Complete JSON export reconstructed privately.')
