"""Self-only JSON export. Secrets, identity proofs and snapshots never enter logs."""
import json
import base64
import hashlib
import time
from collections import OrderedDict
from threading import Lock
from uuid import UUID

import requests
from university_api.private_chats import AccountError, StudentChats

MAX_EXPORT = 8 * 1024 * 1024


SOURCE = {"id":(str,type(None)), "title":(str,type(None)), "pdf_page":(int,type(None)),
          "quote":(str,type(None)), "document":(str,type(None))}
ANSWER = {"status":(str,type(None)), "text":(str,type(None)), "sources":[SOURCE]}
BINARY = {"encoding":str, "media_type":str, "data":str}
PROFILE = {"name":str, "university":str, "photo":("nullable",BINARY)}
SCHEMA = {
 "format":str, "complete":bool, "exported_at":str,
 "account":{"id":str,"email":(str,type(None)),"created_at":str,"email_confirmed_at":(str,type(None)),"providers":[str]},
 "profile":("nullable",PROFILE),
 "conversations":[{"id":str,"title":str,"revision":int,"updated_at":str,"pinned":bool,"title_custom":bool}],
 "messages":[{"conversation_id":str,"turn":int,"question":str,"context_query":str,"answer":ANSWER}],
 "feedback":[{"id":str,"conversation_id":str,"note":str,"created_at":str}],
 "university_submissions":[{"id":str,"name":str,"status":str,"created_at":str,"handbook":BINARY}],
 "usage":[{"day":str,"used":int}],
 "guest_trial":("nullable",{"completed_at":str,"question":(str,type(None)),"answer":ANSWER}),
}


MULTIPART = {"format":str,"complete":bool,"export_id":str,"owner_id":str,"expires_at":str,
             "next_token":str,"next_part":int,"data_complete":bool,"finalized":bool}
PART = {"format":str,"export_id":str,"part_number":int,"payload_json":str,"sha256":str,
        "chain_sha256":str,"next_token":str,"data_complete":bool,"expires_at":str}
COUNTS = {key:int for key in ("account","profile","guest_trial","conversations","messages","feedback","university_submissions","usage","attachments")}
MANIFEST = {"format":str,"complete":bool,"export_id":str,"exported_at":str,"part_count":int,
            "part_format":str,"filename_pattern":str,"chain_sha256":str,"record_counts":COUNTS,"reconstruction":str}
ENTRY = {"section":str,"record_id":str,"encoding":str,"offset":int,"total_bytes":int,"data":str}


def validate_multipart(data, owner, expected_id=None):
    kind = data.get("format")
    schema = {"uniflyleaf.personal-data.multipart.v1":MULTIPART,
              "uniflyleaf.personal-data.part.v1":PART,
              "uniflyleaf.personal-data.manifest.v1":MANIFEST}.get(kind)
    if schema is None:
        raise ValueError()
    validate_export(data, schema)
    UUID(data['export_id'])
    if expected_id is not None and data['export_id'] != expected_id:
        raise ValueError()
    if kind == 'uniflyleaf.personal-data.multipart.v1':
        if data['owner_id'] != owner or data['complete'] or len(data['next_token']) != 72:
            raise ValueError()
    elif kind == 'uniflyleaf.personal-data.part.v1':
        if data['part_number'] < 1 or len(data['next_token']) != 72:
            raise ValueError()
        if hashlib.sha256(data['payload_json'].encode()).hexdigest() != data['sha256']:
            raise ValueError()
        entries = json.loads(data['payload_json'])
        if not isinstance(entries, list) or not 1 <= len(entries) <= 64:
            raise ValueError()
        size = 0
        for entry in entries:
            validate_export(entry, ENTRY)
            if entry['section'] not in COUNTS or entry['offset'] < 0:
                raise ValueError()
            expected = 'base64' if entry['section'] == 'attachments' else 'utf8-json-base64'
            raw = base64.b64decode(entry['data'], validate=True)
            if entry['encoding'] != expected or not 0 < len(raw) <= 131072 or entry['offset']+len(raw) > entry['total_bytes']:
                raise ValueError()
            size += len(raw)
        if size > 262144:
            raise ValueError()
    elif not data['complete'] or data['part_count'] < 1 or any(n < 0 for n in data['record_counts'].values()):
        raise ValueError()


def validate_export(value, schema=SCHEMA):
    """Reject incomplete or unexpected nested fields instead of serializing raw objects."""
    if isinstance(schema, dict):
        valid = isinstance(value, dict) and set(value) == set(schema)
        if valid:
            for key, child in schema.items():
                validate_export(value[key], child)
    elif isinstance(schema, list):
        valid = isinstance(value, list)
        if valid:
            for child in value:
                validate_export(child, schema[0])
    elif isinstance(schema, tuple) and schema[0] == "nullable":
        if value is None:
            return
        validate_export(value, schema[1])
        return
    else:
        valid = type(value) in (schema if isinstance(schema, tuple) else (schema,))
    if not valid:
        raise ValueError("Invalid export shape")


class ExportLimiter:
    """Supplementary bounded per-process guard; SQL also limits starts to three/hour."""
    def __init__(self):
        self.lock = Lock()
        self.entries = OrderedDict()

    def check(self, uid, multipart=False):
        now = time.monotonic()
        uid = (uid, multipart)
        with self.lock:
            attempts = [n for n in self.entries.pop(uid, []) if now-n < 60]
            if len(attempts) >= (60 if multipart else 4):
                self.entries[uid] = attempts
                raise AccountError(429, "Too many export requests. Please wait a minute.")
            self.entries[uid] = attempts + [now]
            while len(self.entries) > 1024:
                self.entries.popitem(last=False)


def export_request(authorization, path, body, limiter):
    store = StudentChats(authorization)
    part_route = path.endswith(('/part', '/manifest'))
    limiter.check(store.user_id, multipart=part_route)
    if not isinstance(body, dict):
        raise AccountError(400, "Invalid export request.")
    if path.endswith('/start'):
        if body:
            raise AccountError(400, "No export identity fields are accepted.")
        rpc, args = 'begin_handbook_export', {}
    elif part_route:
        if (set(body) not in ({'export_id', 'continuation'}, {'export_id', 'continuation', 'requested_part'})) or not isinstance(body['continuation'], str) or len(body['continuation']) != 72:
            raise AccountError(400, "Invalid export continuation.")
        try:
            expected_id = str(UUID(str(body['export_id'])))
        except (ValueError, TypeError, AttributeError):
            raise AccountError(400, "Invalid export identifier.") from None
        rpc = 'download_handbook_export_manifest' if path.endswith('/manifest') else 'download_handbook_export_part'
        args = {'export_id':expected_id, 'continuation':body['continuation']}
        if 'requested_part' in body:
            if path.endswith('/manifest') or type(body['requested_part']) is not int or body['requested_part'] < 1:
                raise AccountError(400, "Invalid requested part.")
            args['requested_part'] = body['requested_part']
    else:
        if set(body) != {'challenge_id'}:
            raise AccountError(400, "Only the export challenge is accepted.")
        try:
            challenge = str(UUID(str(body['challenge_id'])))
        except (ValueError, TypeError, AttributeError):
            raise AccountError(400, "Invalid export challenge.") from None
        rpc, args = 'download_handbook_export', {'challenge_id': challenge}
    try:
        # Bound the upstream response before JSON decoding. No redirects or automatic retries.
        with requests.post(store.base+'/rest/v1/rpc/'+rpc, headers=store.headers,
                           json=args, timeout=30, allow_redirects=False, stream=True) as response:
            raw = bytearray()
            for chunk in response.iter_content(65536):
                raw.extend(chunk)
                if len(raw) > (786432 if part_route else MAX_EXPORT):
                    raise AccountError(413, "Export exceeds the safe download size. No file was created. An authenticated multipart JSON export is required.")
            if response.status_code not in range(200, 300):
                status = response.status_code
                messages = {401:"Sign in again.", 403:"Verify your identity by signing in again to the same account.",
                            409:"Export changed or already downloaded. Start again.",
                            413:"Complete export exceeds the safe size. No file was created. An authenticated multipart JSON export is required.",
                            429:"Export limit reached. Please try again later."}
                raise AccountError(status if status in messages else 503,
                                   messages.get(status, "Export is unavailable. No file was created."))
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError()
            if rpc == 'download_handbook_export' and data.get('format') == 'uniflyleaf.personal-data.v1':
                validate_export(data)
                if data['complete'] is not True or data['account']['id'] != store.user_id:
                    raise ValueError()
            elif rpc != 'begin_handbook_export':
                expected_format = {'download_handbook_export':'uniflyleaf.personal-data.multipart.v1',
                                   'download_handbook_export_part':'uniflyleaf.personal-data.part.v1',
                                   'download_handbook_export_manifest':'uniflyleaf.personal-data.manifest.v1'}[rpc]
                if data.get('format') != expected_format:
                    raise ValueError()
                validate_multipart(data, store.user_id, expected_id if part_route else None)
            return data
    except (requests.RequestException, ValueError, UnicodeError):
        raise AccountError(503, "Export is unavailable or incomplete. No file was created.") from None
