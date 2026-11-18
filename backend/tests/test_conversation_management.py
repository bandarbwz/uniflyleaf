"""Focused HTTP-boundary checks; all identities and Supabase responses are disposable fixtures."""
import json
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import Mock

import pytest

from university_api import private_chats, serve_chat

CID = '00000000-0000-4000-8000-000000000010'

@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://storage.example.test')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'public-test-placeholder')
    row = {'id': CID, 'title': 'Late Exam Arrival', 'owner_id': 'owner', 'pinned': False, 'title_custom': False}
    state = {'row': row, 'calls': [], 'fail': False}

    def remote(method, url, headers, **kwargs):
        state['calls'].append((method, url, kwargs))
        user = headers.get('Authorization', '').removeprefix('Bearer ')
        status, data = 200, None
        if url.endswith('/auth/v1/user'):
            status, data = (200, {'id': user}) if user in ('owner', 'other') else (401, {})
        elif method == 'GET' and url.endswith('/handbook_chats'):
            data = [state['row']] if state['row'] and user == 'owner' else []
        elif url.endswith('/rpc/manage_handbook_chat'):
            if state['fail']:
                status, data = 503, {}
            else:
                body = kwargs['json']
                assert body['cid'] == CID
                action = body['action']
                if action == 'delete':
                    state['row'] = None
                    data = {'deleted': CID}
                else:
                    if action == 'rename':
                        state['row'].update(title=body['new_title'], title_custom=True)
                    else:
                        state['row']['pinned'] = action == 'pin'
                    data = {'conversation': dict(state['row'])}
        else:
            raise AssertionError('Unexpected external request: ' + url)
        response = Mock(status_code=status, content=json.dumps(data).encode())
        response.json.return_value = data
        return response

    monkeypatch.setattr(private_chats.requests, 'request', remote)
    with serve_chat.ChatServer(0) as server:
        server.accounts = True
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def send(body=None, user='owner', path=f'/api/conversations/{CID}/manage', method='POST'):
            connection = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            headers = {'Content-Type': 'application/json'}
            if user is not None:
                headers['Authorization'] = 'Bearer ' + user
            connection.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            result = response.status, json.loads(response.read())
            connection.close()
            return result
        try:
            yield send, state
        finally:
            server.shutdown()
            thread.join()

@pytest.mark.parametrize('action', ['pin', 'unpin', 'rename', 'delete'])
def test_management_http_success_and_no_chat_quota_calls(api, action):
    send, state = api
    status, data = send({'action': action, **({'title': '  My exam notes  '} if action == 'rename' else {})})
    assert status == 200
    if action == 'delete':
        assert data == {'deleted': CID}
        assert state['row'] is None
    else:
        assert data['conversation']['pinned'] == (action == 'pin')
        if action == 'rename':
            assert data['conversation']['title'] == 'My exam notes'
            assert data['conversation']['title_custom'] is True
    assert len(state['calls']) == 3  # Validate identity, RLS-protected ownership read, mutation RPC.
    assert not any('quota' in call[1] or 'save_handbook_turn' in call[1] for call in state['calls'])

@pytest.mark.parametrize('action', ['pin', 'unpin', 'rename', 'delete'])
def test_other_student_cannot_manage_conversation(api, action):
    send, state = api
    status, data = send({'action': action, **({'title': 'Hijacked'} if action == 'rename' else {})}, user='other')
    assert status == 404
    assert state['row']['title'] == 'Late Exam Arrival'
    assert not any('/rpc/' in call[1] for call in state['calls'])

@pytest.mark.parametrize('body', [[], {}, {'action': []}, {'action': 'unknown'}, {'action': 'rename', 'title': ''}, {'action': 'rename', 'title': 'x'*81}, {'action': 'rename', 'title': 'a\nb'}, {'action': 'delete', 'title': 'unexpected'}])
def test_bad_management_requests_are_rejected(api, body):
    send, state = api
    assert send(body)[0] == 400
    assert state['row'] is not None
    assert not any('/rpc/' in call[1] for call in state['calls'])

def test_management_requires_authentication(api):
    send, state = api
    assert send({'action': 'delete'}, user=None)[0] == 401
    assert state['calls'] == []

def test_invalid_uuid_and_storage_failure_do_not_claim_deletion(api):
    send, state = api
    assert send({'action': 'delete'}, path='/api/conversations/not-a-uuid/manage')[0] == 400
    state['fail'] = True
    assert send({'action': 'delete'})[0] == 503
    assert state['row'] is not None

def test_history_selects_persistent_metadata_with_pinned_order(api):
    send, state = api
    status, data = send(path='/api/conversations', method='GET')
    assert status == 200 and data['conversations'][0]['id'] == CID
    params = state['calls'][-1][2]['params']
    assert params['order'] == 'pinned.desc,updated_at.desc,id.asc'
    assert all(key in params['select'] for key in ['pinned', 'title_custom'])
