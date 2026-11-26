"""Disposable verification doubles. NEVER imported by the deployed application."""
import json
import os
import time
from contextlib import contextmanager
from threading import Lock
from unittest.mock import Mock, patch
from university_api import guest_trials, private_chats, serve_chat

QUOTE = 'Students who arrive within the first thirty (30) minutes after the commencement of the examination will be allowed to take the examination. However, no additional time will be given to these students.'
ANSWER = 'You may enter within the first 30 minutes. No additional examination time is granted. [PDF p. 20]'

@contextmanager
def verification_runtime():
    state = {'users': {}, 'refresh': {}, 'trials': {}, 'signups': 0, 'model_calls': 0, 'failure': None, 'now': time.time()}
    lock = Lock()
    def response(status, data):
        result = Mock(status_code=status, ok=200<=status<300, content=json.dumps(data).encode())
        result.json.return_value = data
        return result
    def auth(url, json, **kwargs):
        if url.endswith('/signup'):
            state['signups'] += 1
            uid = 'guest-' + str(state['signups'])
            state['users'][uid] = uid
            state['refresh']['refresh-'+uid] = uid
            return response(200, {'access_token':uid,'refresh_token':'refresh-'+uid})
        uid = state['refresh'].get(json.get('refresh_token'))
        if uid:
            token=uid+'-refreshed';state['users'][token]=uid
            return response(200,{'access_token':token,'refresh_token':'refresh-'+uid})
        return response(401,{})
    def remote(method, url, headers, **kwargs):
        token=headers.get('Authorization','').removeprefix('Bearer ')
        uid=state['users'].get(token)
        if url.endswith('/auth/v1/user'):
            if token=='student':return response(200,{'id':'student','is_anonymous':False})
            return response(200,{'id':uid,'is_anonymous':True}) if uid else response(401,{})
        if token=='student' and url.endswith('/handbook_chats'):return response(200,[])
        if token=='student' and url.endswith('/handbook_quota'):return response(200,{'remaining':10,'used':0,'limit':10})
        if not uid:raise AssertionError('Unvalidated fixture identity')
        row=state['trials'].get(uid)
        if url.endswith('/guest_trial_status'):
            completed = bool(row and row.get('completed'))
            visible = completed and row.get('completed_at') is not None and row['completed_at'] > state['now'] - 30*86400 and not row.get('content_deleted_at')
            return response(200,{'limit':1,'used':int(completed),'remaining':int(not completed),'turn':row.get('turn') if visible else None})
        if url.endswith('/claim_guest_trial'):
            with lock:
                row=state['trials'].setdefault(uid,{})
                if row.get('completed'):return response(429,{'code':'PT429'})
                if row.get('lease'):return response(409,{'code':'PT409'})
                row['lease']=kwargs['json']['request_id']
            return response(200,None)
        if url.endswith('/release_guest_trial'):
            with lock:
                if row and row.get('lease')==kwargs['json']['request_id']:row.pop('lease')
            return response(200,None)
        if url.endswith('/finish_guest_trial'):
            with lock:
                if not row or row.get('lease')!=kwargs['json']['request_id']:return response(409,{'code':'PT409'})
                row['turn']={'question':kwargs['json']['question'],'answer':kwargs['json']['answer']}
                row['completed']=True
                row['completed_at']=state['now']
                row.pop('lease')
            return response(200,None)
        raise AssertionError('Unexpected fixture storage path')
    class Chat:
        def __init__(self,**kwargs):self.history=[];self.last_query='';self.last_trace={}
        def ask(self,question):
            state['model_calls']+=1
            if state['failure']:raise state['failure']
            return {'status':'answered','text':ANSWER,'sources':[{'pdf_page':20,'quote':QUOTE}]}
    with patch.dict(os.environ,{'SUPABASE_URL':'https://guest-fixture.invalid','SUPABASE_PUBLISHABLE_KEY':'public-fixture','GUEST_TRIAL_ENABLED':'true'}), patch.object(guest_trials.requests,'post',auth),patch.object(private_chats.requests,'request',remote),patch.object(serve_chat,'GroundedChat',Chat):
        yield state
