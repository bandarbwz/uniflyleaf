"""Actual local HTTP boundary with synthetic Auth/Admin transports; no live providers."""
import json
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import Mock

import pytest
import requests
from university_api import account_deletion, private_chats, serve_chat

OWNER="00000000-0000-4000-8000-000000000001"
OP="00000000-0000-4000-8000-000000000010"
FENCE="00000000-0000-4000-8000-000000000011"
SECRET="a"*64

@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL","https://fixture.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY","public-fixture")
    monkeypatch.setenv("SUPABASE_DELETION_ADMIN_KEY","ADMIN_FIXTURE_NOT_A_CREDENTIAL")
    monkeypatch.setenv("ACCOUNT_DELETION_ENABLED","true")
    state={"calls":[],"absent":False,"claim":"claimed","verify":200,"delete_error":False,"timeout":False,"finish":"completed","claim_owner":OWNER,"not_found_body":{"code":"user_not_found"}}
    class Response:
        def __init__(self,code,data):self.status_code=code;self.data=data;self.content=json.dumps(data).encode()
        def json(self):return self.data
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def iter_content(self,size):yield self.content
    def transport(method,url,headers,**kwargs):
        assert kwargs["allow_redirects"] is False
        path=url.removeprefix('https://fixture.invalid')
        admin=headers.get('apikey')=='ADMIN_FIXTURE_NOT_A_CREDENTIAL'
        state['calls'].append((method,path,admin,kwargs.get('json')))
        if path=='/auth/v1/user':
            token=headers.get('Authorization')
            return Response(200 if token in ('Bearer owner','Bearer guest') and not state['absent'] else 401,
                            {'id':OWNER,'is_anonymous':token=='Bearer guest'})
        if path.endswith('/begin_account_deletion'):
            assert not admin
            return Response(200,{'operation_id':OP,'expires_at':'2099-01-01T00:00:00Z','methods':{'password':True,'google':True}})
        if path.endswith('/confirm_account_deletion'):
            assert not admin
            return Response(state['verify'],{'status':'pending'} if state['verify']==200 else {'private':'DO_NOT_LOG'})
        assert admin and kwargs['stream'] is True
        if path.endswith('/account_deletion_status'):
            return Response(200,{'status':'completed' if state['absent'] else 'pending'})
        if path.endswith('/claim_account_deletion'):
            result={'status':state['claim']}
            if result['status']=='claimed':result.update(owner_id=state['claim_owner'],lease_id=FENCE)
            if result['status']=='blocked':result['reason']='storage_blocked'
            return Response(200,result)
        if path.endswith('/finish_account_deletion'):
            return Response(200,{'status':'pending' if kwargs['json'].get('failed') else state['finish']})
        assert path=='/auth/v1/admin/users/'+OWNER
        if method=='DELETE':
            if state['delete_error']:return Response(500,{'message':'PRIVATE_PROVIDER_SECRET'})
            state['absent']=True
            if state['timeout']:raise requests.Timeout('PRIVATE_SECRET')
            return Response(200,{'id':OWNER,'private':'DO_NOT_EXPOSE'})
        return Response(404,state['not_found_body']) if state['absent'] else Response(200,{'id':OWNER})
    monkeypatch.setattr(private_chats.requests,'request',transport)
    with serve_chat.ChatServer(0) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        def send(path='/api/account/delete/confirm',body=None,user='owner',origin='https://uniflyleaf.vercel.app',ctype='application/json',raw=None,method='POST'):
            connection=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            headers={'Content-Type':ctype}
            if user:headers['Authorization']='Bearer '+user
            if origin:headers['Origin']=origin
            connection.request(method,path,raw if raw is not None else json.dumps(body if body is not None else {'operation_id':OP,'receipt':SECRET,'confirmation':'DELETE'}),headers)
            response=connection.getresponse();result=(response.status,json.loads(response.read()),dict(response.getheaders()));connection.close();return result
        try:yield send,state
        finally:server.shutdown();thread.join()

def admin_calls(state):return [n for n in state['calls'] if n[2]]

def test_http_complete_deletion_only_after_auth_absence_and_database_verification(api,caplog):
    send,state=api
    status,data,headers=send()
    assert status==200 and data=={'status':'completed'}
    assert headers['Cache-Control']=='no-store' and headers['X-Content-Type-Options']=='nosniff'
    assert [n[0] for n in admin_calls(state)]==['POST','GET','DELETE','GET','POST']
    assert not any(secret in json.dumps(data)+caplog.text for secret in ('DO_NOT_EXPOSE','ADMIN_FIXTURE','PRIVATE_SECRET',OWNER,SECRET))
    connection=None
    assert state['absent']

def test_start_is_session_bound_and_no_admin_transport_is_created(api):
    send,state=api
    code,data,_=send('/api/account/delete/start',{})
    assert code==200 and set(data)=={'operation_id','expires_at','methods'} and not admin_calls(state)

@pytest.mark.parametrize('user,expected',[(None,401),('forged',401),('guest',403)])
def test_unauthenticated_and_guest_cannot_authorize_deletion(api,user,expected):
    send,state=api;assert send(user=user)[0]==expected and not admin_calls(state)

@pytest.mark.parametrize('body',[{}, {'user_id':OWNER}, {'operation_id':OP,'receipt':SECRET,'confirmation':'yes'}, {'operation_id':OP,'receipt':SECRET,'confirmation':'DELETE','owner_id':OWNER}, {'operation_id':'bad','receipt':SECRET,'confirmation':'DELETE'}, {'operation_id':OP,'receipt':'bad','confirmation':'DELETE'}])
def test_invalid_confirmation_and_client_target_rejected_before_admin(api,body):
    send,state=api;assert send(body=body)[0]==400 and not admin_calls(state)

@pytest.mark.parametrize('origin',[None,'https://attacker.invalid','null'])
def test_csrf_origin_rejected(api,origin):
    send,state=api;assert send(origin=origin)[0]==403 and not state['calls']

@pytest.mark.parametrize('status',[401,403,409])
def test_failed_proof_never_reaches_admin_delete(api,status):
    send,state=api;state['verify']=status
    code,data,_=send();assert code in (401,409) and not admin_calls(state)
    assert 'DO_NOT_LOG' not in json.dumps(data)

def test_storage_dependency_blocked_not_success(api):
    send,state=api;state['claim']='blocked'
    assert send()[:2]==(409,{'status':'blocked','reason':'storage_blocked'})
    assert not any(n[0]=='DELETE' for n in state['calls'])

@pytest.mark.parametrize('failure',['delete_error','timeout'])
def test_failure_is_pending_and_explicit_resume_reconciles_without_blind_retry(api,failure):
    send,state=api;state[failure]=True
    assert send()[:2]==(202,{'status':'pending','reason':'retry'})
    assert sum(n[0]=='DELETE' for n in state['calls'])==1
    state[failure]=False
    result=send('/api/account/delete/resume',{'operation_id':OP,'receipt':SECRET},user=None)
    assert result[:2]==(200,{'status':'completed'})
    assert sum(n[0]=='DELETE' for n in state['calls'])==(1 if failure=='timeout' else 2)

def test_database_pending_never_reported_complete_and_busy_lease_not_retried(api):
    send,state=api;state['finish']='pending';assert send()[0]==202
    state['claim']='pending';before=len(state['calls']);assert send('/api/account/delete/resume',{'operation_id':OP,'receipt':SECRET},user=None)[0]==202
    assert [n[1] for n in state['calls'][before:]]==['/rest/v1/rpc/claim_account_deletion']

def test_malformed_claim_and_unconfigured_feature_fail_closed(api,monkeypatch):
    send,state=api;state['claim_owner']='not-a-uuid';assert send()[0]==503
    assert not any(n[0]=='DELETE' for n in state['calls'])
    monkeypatch.delenv('SUPABASE_DELETION_ADMIN_KEY');state['calls'].clear();assert send()[0]==503 and not state['calls']

def test_body_limits_content_type_and_local_rate_guard(api):
    send,state=api;assert send(ctype='text/plain')[0]==415
    assert send(raw='x'*1025)[0]==413
    for _ in range(4):assert send('/api/account/delete/start',{})[0]==200
    assert send('/api/account/delete/start',{})[0]==429


def test_status_is_read_only_receipt_scoped_and_old_jwt_cannot_use_profile(api):
    send,state=api
    assert send('/api/account/delete/status',{'operation_id':OP,'receipt':SECRET},user=None)[:2]==(202,{'status':'pending'})
    assert not any(n[0]=='DELETE' for n in state['calls'])
    assert send()[0]==200
    assert send('/api/account/delete/start',{})[0]==401
    assert send('/api/profile',{},method='GET')[0]==401
    assert send('/api/account/delete/status',{'operation_id':OP,'receipt':SECRET},user=None)[:2]==(200,{'status':'completed'})


@pytest.mark.parametrize('body',[{'code':'user_not_found'},{'code':404,'error_code':'user_not_found'},{'code':404,'msg':'User not found'}])
def test_auth_absence_requires_specific_provider_code_in_current_or_legacy_contract(api,body):
    send,state=api;state['not_found_body']=body
    result=send()
    expected='completed' if body.get('code')=='user_not_found' or body.get('error_code')=='user_not_found' else 'pending'
    assert result[1]['status']==expected
    assert result[0]==(200 if expected=='completed' else 202)


def test_emergency_disable_keeps_status_read_only_but_blocks_confirmation_and_execution(api,monkeypatch):
    send,state=api;monkeypatch.setenv('ACCOUNT_DELETION_ENABLED','false')
    assert send('/api/account/delete/start',{})[0]==503
    assert send()[0]==503
    assert send('/api/account/delete/resume',{'operation_id':OP,'receipt':SECRET},user=None)[0]==503
    assert send('/api/account/delete/status',{'operation_id':OP,'receipt':SECRET},user=None)[:2]==(202,{'status':'pending'})
    assert len(state['calls'])==1 and state['calls'][0][1]=='/rest/v1/rpc/account_deletion_status'


def test_public_deployment_identity_contains_no_keys_or_account_data(api):
    send,state=api
    code,data,headers=send('/api/deployment',{},user=None,method='GET')
    assert code==200 and data=={'environment':'production','project_ref':None}
    assert headers['Cache-Control']=='no-store' and not state['calls']
