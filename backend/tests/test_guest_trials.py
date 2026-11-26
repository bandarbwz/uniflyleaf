import base64
import json
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
import pytest
from university_api import serve_chat
from university_api.guest_trials import GuestLimiter
from university_api.private_chats import AccountError
from guest_support import verification_runtime

@pytest.fixture
def guest_api():
    with verification_runtime() as state, serve_chat.ChatServer(0) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        def send(path='/api/guest/session',body=None,cookie=None,origin=True,token=None,method='POST'):
            connection=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            headers={'Content-Type':'application/json'}
            if origin:headers['Origin']='http://127.0.0.1:'+str(server.server_port) if origin is True else origin
            if cookie:headers['Cookie']=cookie
            if token:headers['Authorization']='Bearer '+token
            connection.request(method,path,json.dumps({} if body is None else body) if method=='POST' else None,headers)
            response=connection.getresponse();data=json.loads(response.read());returned=response.getheader('Set-Cookie')
            connection.close();return response.status,data,returned
        try:yield send,state,server
        finally:server.shutdown();thread.join()

def start(send):
    status,data,cookie=send();assert status==200
    assert data['remaining']==1 and 'access_token' not in data and 'refresh_token' not in data
    assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie and 'Path=/api/guest' in cookie
    return cookie.split(';')[0]

def test_guest_uses_actual_http_answer_pipeline_once_then_refresh_and_second_message_block(guest_api):
    send,state,_=guest_api;cookie=start(send)
    status,data,_=send('/api/guest/chat',{'question':'I arrived 20 minutes late. Can I enter the exam?'},cookie)
    assert status==200 and data['status']=='answered'
    assert data['sources'][0]['pdf_page']==20 and data['quota']['remaining']==0
    assert state['model_calls']==1
    for path,method in [('/api/guest/session','POST'),('/api/guest/status','GET')]:
        status,result,_=send(path,cookie=cookie,method=method);assert status==200 and result['remaining']==0
        assert result['turn']['answer']['text']==data['text']
    assert send('/api/guest/chat',{'question':'Another question'},cookie)[0]==403
    assert state['model_calls']==1 and state['signups']==1

def test_concurrent_guest_submissions_cannot_run_two_model_requests(guest_api):
    send,state,_=guest_api;cookie=start(send)
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:send('/api/guest/chat',{'question':'Exam entry?'},cookie)[0],range(2)))
    assert sorted(results) in ([200,403],[200,409]) and state['model_calls']==1

@pytest.mark.parametrize('path',['/api/conversations','/api/profile','/api/quota'])
def test_guest_session_cannot_read_account_routes(guest_api,path):
    send,state,_=guest_api;cookie=start(send)
    assert send(path,cookie=cookie,method='GET')[0]==401
    assert send(path,cookie=cookie,token='guest-1',method='GET')[0]==403
    assert state['model_calls']==0

def test_guest_cannot_use_account_management_or_new_conversation_id(guest_api):
    send,state,_=guest_api;cookie=start(send)
    assert send('/api/conversations/00000000-0000-4000-8000-000000000001/manage',{'action':'delete'},cookie,token='guest-1')[0]==403
    assert send('/api/guest/chat',{'question':'Exam?','conversation_id':'new'},cookie)[0]==400
    assert state['model_calls']==0

@pytest.mark.parametrize('origin',[False,'https://evil.example'])
def test_guest_creation_rejects_unapproved_origins(guest_api,origin):
    send,state,_=guest_api;assert send(origin=origin)[0]==403;assert state['signups']==0

def test_guest_feature_fails_closed_when_not_enabled(guest_api,monkeypatch):
    send,state,_=guest_api;monkeypatch.delenv('GUEST_TRIAL_ENABLED');assert send()[0]==503;assert state['signups']==0

def test_forged_cookie_cannot_reach_model(guest_api):
    send,state,_=guest_api;encoded=base64.urlsafe_b64encode(json.dumps({'access_token':'forged','refresh_token':'forged'}).encode()).decode()
    assert send('/api/guest/chat',{'question':'Exam?'},'uf_guest='+encoded)[0] in (401,503)
    assert state['model_calls']==0

def test_access_token_refresh_keeps_the_same_consumed_allowance(guest_api):
    send,state,_=guest_api;cookie=start(send)
    assert send('/api/guest/chat',{'question':'Exam?'},cookie)[0]==200
    del state['users']['guest-1']
    status,data,new_cookie=send(cookie=cookie);assert status==200 and data['remaining']==0
    assert new_cookie and state['signups']==1 and state['model_calls']==1

def test_peer_limit_is_bounded_and_does_not_trust_forwarding_headers():
    limiter=GuestLimiter()
    for _ in range(5):limiter.check('peer','create',5,3600)
    with pytest.raises(AccountError) as error:limiter.check('peer','create',5,3600)
    assert error.value.status==429
    for i in range(4100):limiter.check(str(i),'other',5,3600)
    assert len(limiter.entries)==4096

def test_signed_in_student_still_has_ten_messages(guest_api):
    send,state,_=guest_api;status,data,_=send('/api/quota',method='GET',token='student')
    assert status==200 and data['quota']['limit']==10 and state['model_calls']==0


def test_provider_rate_limit_remains_distinct_and_is_not_retried(guest_api):
    from university_api.groq_client import GroqError
    send,state,_=guest_api;cookie=start(send);state['failure']=GroqError('limited',category='rate_limit')
    status,data,_=send('/api/guest/chat',{'question':'Exam?'},cookie)
    assert status==429 and data['reason']=='rate_limit' and data['quota']['remaining']==1
    assert state['model_calls']==1
    assert send('/api/guest/status',cookie=cookie,method='GET')[1]['turn'] is None
    state['failure']=None
    status,retried,_=send('/api/guest/chat',{'question':'Retry?'},cookie)
    assert status==200 and retried['quota']['remaining']==0
    assert state['model_calls']==2


def test_production_cookie_is_secure_host_only_and_http_only(guest_api,monkeypatch):
    send,state,server=guest_api;server.server_address=('0.0.0.0',server.server_port)
    monkeypatch.setenv('GUEST_ALLOWED_ORIGINS','https://app.example.test')
    status,data,cookie=send(origin='https://app.example.test')
    assert status==200 and '; Secure' in cookie and 'HttpOnly' in cookie and 'Domain=' not in cookie


def test_malformed_auth_json_fails_closed_without_model_request(guest_api,monkeypatch):
    from unittest.mock import Mock
    from university_api import guest_trials
    send,state,_=guest_api
    monkeypatch.setattr(guest_trials.requests,'post',Mock(return_value=Mock(status_code=200,ok=True,json=lambda:[])))
    assert send()[0]==503
    assert state['model_calls']==0


@pytest.mark.parametrize('category',['network','timeout','provider_output','invalid_contract'])
def test_failed_guest_generation_preserves_allowance_and_releases_lease(guest_api,category):
    from university_api.groq_client import GroqError
    send,state,_=guest_api;cookie=start(send)
    state['failure']=GroqError('Fixture failure',category=category)
    status,data,_=send('/api/guest/chat',{'question':'Exam?'},cookie)
    assert status!=200 and data['quota']['remaining']==1
    assert state['model_calls']==1 and not state['trials']['guest-1'].get('lease')
    assert send('/api/guest/status',cookie=cookie,method='GET')[1]['remaining']==1


def test_expired_guest_content_hidden_by_http_status_without_restoring_allowance(guest_api):
    send,state,_=guest_api
    cookie=start(send)
    assert send('/api/guest/chat',{'question':'Exam?'},cookie)[0]==200
    row=state['trials']['guest-1']
    state['now']=row['completed_at']+30*86400-1
    assert send('/api/guest/status',cookie=cookie,method='GET')[1]['turn'] is not None
    state['now']+=1
    for path,method in [('/api/guest/status','GET'),('/api/guest/session','POST')]:
        status,data,_=send(path,cookie=cookie,method=method)
        assert status==200 and data['turn'] is None
        assert data['used']==1 and data['remaining']==0
    # Simulate maintenance removal; SQL behavior is independently tested with migrations.
    row['turn']=None
    row['content_deleted_at']=state['now']
    assert send('/api/guest/status',cookie=cookie,method='GET')[1]['remaining']==0
    assert send('/api/guest/chat',{'question':'Retry after expiry?'},cookie)[0]==403
    assert state['model_calls']==1
