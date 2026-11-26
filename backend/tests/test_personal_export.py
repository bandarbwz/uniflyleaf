"""HTTP and serialization boundaries; no production accounts or providers."""
import json
from copy import deepcopy
from http.client import HTTPConnection
from threading import Thread, Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
import requests
from university_api import private_chats, personal_export, serve_chat

OWNER='00000000-0000-4000-8000-000000000001'
TICKET='00000000-0000-4000-8000-000000000010'

def payload():
    return {'format':'uniflyleaf.personal-data.v1','complete':True,'exported_at':'2026-11-20T00:00:00Z',
            'account':{'id':OWNER,'email':'fixture@example.test','created_at':'2026-11-20T00:00:00Z','email_confirmed_at':None,'providers':['email','google']},
            'profile':None,'conversations':[],'messages':[],'feedback':[],
            'university_submissions':[],'usage':[],'guest_trial':None}

@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL','https://fixture.invalid')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY','public-fixture')
    state={'data':payload(),'status':200,'rpc':[],'raw':None,'interrupt':False,'pause':None}
    def identity(method,url,headers,**kwargs):
        assert url.endswith('/auth/v1/user')
        token=headers.get('Authorization','').removeprefix('Bearer ')
        status=200 if token in ('owner','guest') else 401
        response=Mock(status_code=status,content=b'{}')
        response.json.return_value={'id':OWNER,'is_anonymous':token=='guest','raw_user_meta_data':{'access_token':'AUTH_SECRET'}}
        return response
    class Response:
        def __init__(self,path):self.status_code=state['status'];self.path=path
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def iter_content(self,size):
            if state['pause']:
                entered,release=state['pause'];entered.set()
                assert release.wait(5), 'Fixture export was not released'
            data=({'challenge_id':TICKET,'expires_at':'2099-01-01T00:00:00Z','methods':{'password':True,'google':True}}
                  if self.path.endswith('begin_handbook_export') else state['data'])
            raw=state['raw'] if state['raw'] is not None else json.dumps(data).encode()
            for start in range(0,len(raw),size):
                yield raw[start:start+size]
                if state['interrupt']:raise requests.ConnectionError('PRIVATE_UPSTREAM_SECRET')
    def rpc(url,headers,**kwargs):
        assert headers['apikey']=='public-fixture' and headers['Authorization']=='Bearer owner'
        assert kwargs['allow_redirects'] is False and kwargs['stream'] is True
        state['rpc'].append((url,kwargs['json']))
        return Response(url)
    monkeypatch.setattr(private_chats.requests,'request',identity)
    monkeypatch.setattr(personal_export.requests,'post',rpc)
    with serve_chat.ChatServer(0) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        def send(body=None,user='owner',start=False,ctype='application/json',raw=None,path=None):
            connection=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            path=path or '/api/account/export'+('/start' if start else '')
            headers={'Content-Type':ctype}
            if user:headers['Authorization']='Bearer '+user
            connection.request('POST',path,raw if raw is not None else json.dumps({'challenge_id':TICKET} if body is None else body),headers)
            response=connection.getresponse();data=json.loads(response.read());result=(response.status,data,dict(response.getheaders()));connection.close();return result
        try:yield send,state
        finally:server.shutdown();thread.join()

def test_authorized_complete_export_and_secure_headers(api,caplog):
    send,state=api
    status,data,headers=send()
    assert status==200 and data==payload()
    assert headers['Cache-Control']=='no-store, private'
    assert headers['Content-Disposition']=='attachment; filename="uniflyleaf-my-data.json"'
    assert headers['X-Content-Type-Options']=='nosniff'
    assert headers['Referrer-Policy']=='no-referrer'
    assert 'AUTH_SECRET' not in json.dumps(data) and 'fixture@example.test' not in caplog.text
    assert state['rpc'][0][1]=={'challenge_id':TICKET}

def test_start_returns_only_verification_state(api):
    send,state=api
    status,data,headers=send({},start=True)
    assert status==200 and set(data)=={'challenge_id','expires_at','methods'}
    assert 'Content-Disposition' not in headers

@pytest.mark.parametrize('user,status',[(None,401),('forged',401),('guest',403)])
def test_unvalidated_and_guest_sessions_never_reach_export_rpc(api,user,status):
    send,state=api
    code,data,headers=send(user=user)
    assert code==status and not state['rpc'] and headers['Cache-Control']=='no-store'

@pytest.mark.parametrize('body',[{'user_id':'other','challenge_id':TICKET},{'challenge_id':'bad'}, {}, {'challenge_id':TICKET,'owner_id':'other'}])
def test_client_cannot_choose_export_owner(api,body):
    send,state=api
    assert send(body)[0]==400 and not state['rpc']

@pytest.mark.parametrize('status',[403,409,413,429,500])
def test_provider_error_never_becomes_a_download(api,status):
    send,state=api;state['status']=status;state['data']={'message':'PRIVATE_DATABASE_ERROR'}
    code,data,headers=send()
    assert code==(503 if status==500 else status)
    assert 'Content-Disposition' not in headers and 'PRIVATE_DATABASE_ERROR' not in json.dumps(data)

@pytest.mark.parametrize('fault',['missing','secret','cross_user','false_complete','malformed','interrupt','oversize'])
def test_invalid_or_partial_export_cannot_create_complete_file(api,fault,caplog):
    send,state=api
    if fault=='missing':state['data'].pop('messages')
    if fault=='secret':state['data']['account']['access_token']='PRIVATE_SECRET'
    if fault=='cross_user':state['data']['account']['id']='other'
    if fault=='false_complete':state['data']['complete']=False
    if fault=='malformed':state['raw']=b'{"incomplete":'
    if fault=='interrupt':state['interrupt']=True
    if fault=='oversize':state['raw']=b'x'*(personal_export.MAX_EXPORT+1)
    code,data,headers=send()
    assert code==(413 if fault=='oversize' else 503)
    assert 'Content-Disposition' not in headers and 'No file' in data['error']
    assert 'PRIVATE_SECRET' not in caplog.text and 'PRIVATE_UPSTREAM_SECRET' not in caplog.text

def test_export_rate_limit_and_content_type(api):
    send,state=api
    assert send(ctype='text/plain')[0]==415
    assert send(raw='x'*1025)[0]==413
    for _ in range(4):assert send()[0]==200
    assert send()[0]==429 and len(state['rpc'])==4

def test_recursive_allowlist_rejects_nested_secrets():
    data=payload()
    data['messages']=[{'conversation_id':'fixture','turn':1,'question':'fixture','context_query':'fixture',
                      'answer':{'status':'answered','text':'fixture','sources':[], 'refresh_token':'SECRET'}}]
    with pytest.raises(ValueError):personal_export.validate_export(data)


def test_export_concurrency_is_bounded_separately_from_chat_capacity(api):
    send,state=api;entered,release=Event(),Event();state['pause']=(entered,release)
    with ThreadPoolExecutor(1) as pool:
        first=pool.submit(send)
        try:
            assert entered.wait(3)
            status,data,headers=send()
            assert status==503 and 'No file was created' in data['error']
            assert 'Content-Disposition' not in headers
        finally:
            release.set()
        assert first.result()[0]==200


def multipart_payload():
    import base64,hashlib
    raw=json.dumps([{'section':'account','record_id':'account','encoding':'utf8-json-base64','offset':0,'total_bytes':2,'data':base64.b64encode(b'{}').decode()}])
    digest=hashlib.sha256(raw.encode()).hexdigest()
    return {'format':'uniflyleaf.personal-data.part.v1','export_id':TICKET,'part_number':1,'payload_json':raw,'sha256':digest,
            'chain_sha256':hashlib.sha256(('0'*64+'1:'+digest).encode()).hexdigest(),'next_token':'a'*72,'data_complete':True,'expires_at':'2099-01-01T00:00:00Z'}

def test_multipart_transport_accepts_bounded_verified_json_and_preserves_headers(api):
    send,state=api;state['data']=multipart_payload()
    status,data,headers=send({'export_id':TICKET,'continuation':'b'*72},path='/api/account/export/part')
    assert status==200 and data==state['data'] and headers['Cache-Control']=='no-store, private'
    assert state['rpc'][0][1]=={'export_id':TICKET,'continuation':'b'*72}

@pytest.mark.parametrize('fault',['checksum','size','cross_export','token','unexpected','wrong_format'])
def test_multipart_invalid_response_or_request_never_becomes_a_file(api,fault):
    send,state=api;state['data']=multipart_payload();body={'export_id':TICKET,'continuation':'b'*72}
    if fault=='checksum':state['data']['payload_json']+=' '
    if fault=='size':state['raw']=b'x'*786433
    if fault=='cross_export':state['data']['export_id']='00000000-0000-4000-8000-000000000099'
    if fault=='token':body['continuation']='tampered'
    if fault=='unexpected':state['data']['access_token']='SHOULD_NOT_LEAK'
    if fault=='wrong_format':state['data']=payload()
    status,data,headers=send(body,path='/api/account/export/part')
    assert status==(400 if fault=='token' else 413 if fault=='size' else 503)
    assert 'Content-Disposition' not in headers and 'SHOULD_NOT_LEAK' not in json.dumps(data)

def test_multipart_part_rate_budget_does_not_block_after_four_valid_parts(api):
    send,state=api;state['data']=multipart_payload()
    for _ in range(5):assert send({'export_id':TICKET,'continuation':'b'*72},path='/api/account/export/part')[0]==200
