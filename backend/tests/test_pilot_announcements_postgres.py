"""Announcement lifecycle on real local PostgreSQL with synthetic Auth and AI."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from time import sleep
from uuid import uuid4


import pytest

from test_pilot_academic_postgres import confirm, model, send_accessor
from test_pilot_publications_postgres import FIELDS, QUESTION, poster_bytes
from test_pilot_knowledge_publication_postgres import plan, reviewed
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, MERANTI, ROOT_ROUTE, chat, claims, client, db, db_cluster, literal
)

ADMIN = ROOT_ROUTE + CITY + "/admin/announcements"
FEED = ROOT_ROUTE + CITY + "/announcements"
TITLE = "Robotics Badge Collection"
TEXT = "Collect the robotics badge at Cedar Desk."
POSTER = {"mime": "image/png", "original": b64encode(poster_bytes()).decode()}
WORKER = "synthetic-local-announcement-upload-worker"
DEFAULT = {"title": TITLE, "body": TEXT, "poster_text": "", "poster_verified": False, "targets": [],
           "remove_poster": False, "revision": None, "from_version": None}


@pytest.fixture(autouse=True)
def setup(db, monkeypatch):
    monkeypatch.setenv("PILOT_PUBLICATIONS_ENABLED", "true")
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", WORKER)
    db(f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    db(f"insert into pilot_private.knowledge_upload_config(worker_digest) values (sha256(convert_to('{WORKER}','UTF8')))")


def grant(db, *permissions):
    db("insert into pilot_private.knowledge_permissions(university_id,user_id,permission) "
       f"select '{CITY}','{CITY_ADMIN['id']}',permission from unnest({literal(list(permissions))}) grants(permission)")


def draft(send, document=None, account="city-owner", **fields):
    return send(ADMIN+("/"+document if document else ""), account, DEFAULT | fields)


def publish(send, document, revision, account="city-owner", **fields):
    return send(f"{ADMIN}/{document}/publish", account,
                {"revision": revision, "effective_at": None, "expires_at": None, "notify": False} | fields)


def save(send, **fields):
    status, result, _ = draft(send, **fields)
    assert status == 201, result
    return result["id"], result["revision"]


def scheduled_time(seconds=3600):
    return (datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat()


def test_roles_tenant_and_private_image_validation(client, db):
    send, _ = client
    for account in ("city", "city-admin", None):
        assert send(ADMIN, account)[0] in (401, 403)
        assert draft(send, account=account)[0] in (401, 403)
    grant(db, "announcement_read")
    assert send(ADMIN, "city-admin")[0] == 200
    assert draft(send, account="city-admin")[0] == 403
    grant(db, "announcement_write")
    assert draft(send, account="city-admin", file={"mime":"image/png","original":"aGVsbG8="})[0] == 400
    assert draft(send, account="city-admin", file=POSTER | {"original":"A"*2_796_208})[0] == 413
    document, revision = save(send, file=POSTER)
    assert send(f"{FEED}/{document}/0/poster")[0] == 404
    assert send(FEED, "meranti")[0] == 403
    assert send(ROOT_ROUTE+MERANTI+f"/announcements/{document}/1/poster", "meranti")[0] == 404
    code, data, headers = send(f"{ADMIN}/{document}/0/poster", "city-admin")
    assert (code, data, headers["Cache-Control"]) == (200, poster_bytes(), "private, no-store")
    assert publish(send, document, revision, "city-admin")[0] == 403
    grant(db, "announcement_publish")
    assert publish(send, document, revision, "city-admin")[0] == 200
    assert send(f"{ADMIN}/{document}/withdraw","city-admin",{"version":1})[0] == 403
    grant(db, "announcement_withdraw")
    assert send(f"{ADMIN}/{document}/withdraw","city-admin",{"version":1})[0] == 200
    assert send(f"{FEED}/{document}/1/poster")[0] == 404
    for table in ("announcement_drafts","announcement_dismissals","knowledge_audit"):
        denied=db(claims(CITY_STUDENT, f"select * from pilot_private.{table}"),check=False)
        assert denied.returncode != 0 and "permission denied" in denied.stderr
    assert db("select count(*) from pilot_private.knowledge_audit where action='announcement_withdrawn'")=="1"


def test_schedule_cancellation_expiry_and_concurrent_publish(client, db):
    send, _ = client
    document, revision = save(send)
    edited=draft(send,document,revision=revision,body="Collect the robotics badge at Iris Desk.")[1]
    assert edited["revision"] != revision
    assert publish(send,document,revision)[0]==409
    assert send(FEED)[1]["versions"]==[]
    with ThreadPoolExecutor(max_workers=2) as executor:
        result=list(executor.map(lambda _:publish(send,document,edited["revision"])[0],range(2)))
    assert sorted(result)==[200,409]
    second=draft(send,document,revision=0,from_version=1,body="Collect the robotics badge at Elm Desk.")[1]
    assert publish(send,document,second["revision"],effective_at=scheduled_time(),
                   expires_at=datetime.now(timezone.utc).isoformat())[0]==400
    assert publish(send,document,second["revision"],effective_at=scheduled_time(),notify=True)[0]==200
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[1]
    assert send(f"{ADMIN}/{document}/cancel-schedule","city-owner",{"version":2})[0]==200
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[1]
    third=draft(send,document,revision=0,from_version=1,body="Collect the robotics badge at Oak Desk.")[1]
    assert publish(send,document,third["revision"],effective_at=scheduled_time(4),expires_at=scheduled_time(8))[0]==200
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[1]
    sleep(4)
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[3]
    sleep(4)
    assert send(FEED)[1]["versions"]==[]
    statuses={row["version"]:row["status"] for row in send(ADMIN,"city-owner")[1]["versions"]}
    assert statuses=={1:"superseded",2:"schedule_cancelled",3:"expired"}
    assert chat(send,question="Where is Robotics Badge Collection?")[1]["status"]=="missing_evidence"


def test_dismissal_and_renotification_do_not_change_corpus(client, db):
    send, _ = client
    document,revision=save(send,file=POSTER)
    assert publish(send,document,revision)[0]==200
    peer=uuid4()
    db(f"insert into auth.users(id) values ('{peer}'); "
       f"insert into public.pilot_memberships(university_id,user_id,role) values ('{CITY}','{peer}','student')")
    dismiss=f"{FEED}/{document}/dismiss"
    for _ in range(2):
        assert send(dismiss,"city",{"version":1})[1]=={"dismissed":True}
    assert send(FEED)[1]["versions"]==[]
    assert db(claims({"id":str(peer)},f"select jsonb_array_length(public.pilot_announcement_feed('{CITY}',false,null)->'versions')"))=="1"
    answer=chat(send,question="Where is Robotics Badge Collection?")[1]
    assert answer["status"]=="answered" and TEXT in answer["text"],answer
    source=answer["sources"][0]
    assert source["version"]==1 and source["kind"]=="announcement"
    assert send(source["poster_url"])[1]==poster_bytes()
    second=draft(send,document,revision=0,from_version=1)[1]
    assert publish(send,document,second["revision"])[0]==200
    assert send(FEED)[1]["versions"]==[]
    third=draft(send,document,revision=0,from_version=2)[1]
    assert publish(send,document,third["revision"],notify=True,effective_at=scheduled_time(4))[0]==200
    assert send(FEED)[1]["versions"]==[]
    sleep(4)
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[3]
    assert send(dismiss,"city",{"version":2})[0]==404
    assert send(dismiss,"city",{"version":3})[0]==200
    assert send(FEED)[1]["versions"]==[]
    historical=send(source["source_url"])[1]
    assert historical["historical"] and historical["version"]==1
    assert send(historical["poster_url"])[1]==poster_bytes()
    assert send(source["source_url"],"city-admin")[0]==404
    assert send(source["poster_url"],"meranti")[0]==403
    same_conversation=send(ROOT_ROUTE+CITY+"/conversations/"+answer["conversation_id"])[1]
    assert same_conversation["turns"][0]["answer"]["sources"][0]["id"]==source["id"]
    db("update pilot_private.inference_control set student_daily=1")
    assert send(ROOT_ROUTE+CITY+"/usage")[1]["remaining"]==0
    lobby,rev=save(send,title="Office Hours",body="The help desk opens at 9:00.")
    assert publish(send,lobby,rev)[0]==200
    assert [row["title"] for row in send(FEED)[1]["versions"]]==["Office Hours"]


def test_academic_audiences_and_visual_only_publication(client, db, model):
    send, _ = client
    faculty,programme,intake,_,other,other_intake=model
    documents=[]
    for target in ([],[faculty],[programme],[intake]):
        document,revision=save(send,targets=target,file=POSTER,body="",poster_text="Unverified confidential-looking words.")
        assert publish(send,document,revision)[0]==200
        documents.append(document)
    feed=send(FEED)[1]["versions"]
    assert [item["document_id"] for item in feed]==documents[:1]
    assert feed[0]["poster_text"]==""
    assert send(f"{FEED}/{documents[1]}/1/poster")[0]==404
    assert db(f"select count(*) from public.pilot_source_chunks where document_id in ({','.join(map(literal, documents))})")=="0"
    assert chat(send,question="Where is Robotics Badge Collection?")[1]["status"]=="missing_evidence"
    assert confirm(send,programme,intake)[0]==200
    assert {row["document_id"] for row in send(FEED)[1]["versions"]}==set(documents)
    scoped=documents[-1]
    edit=draft(send,scoped,revision=0,from_version=1,targets=[intake],body="",
               poster_text=TEXT,poster_verified=True)[1]
    assert publish(send,scoped,edit["revision"])[0]==200
    answer=chat(send,question="Where is Robotics Badge Collection?")[1]
    assert answer["status"]=="answered" and TEXT in answer["text"],answer
    assert answer["sources"][0]["version"]==2
    assert send(f"{ADMIN}/{scoped}/withdraw","city-owner",{"version":2})[0]==200
    assert chat(send,question="Where is Robotics Badge Collection?")[1]["status"]=="missing_evidence"
    assert send(answer["sources"][0]["poster_url"])[0]==200
    assert confirm(send,other,other_intake)[0]==200
    assert {row["document_id"] for row in send(FEED)[1]["versions"]}=={documents[0]}
    assert send(answer["sources"][0]["poster_url"])[0]==404


def test_legacy_versions_keep_original_citation_and_poster(client):
    send, _ = client
    events=ROOT_ROUTE+CITY+"/admin/events"
    event=send(events,"city-owner",FIELDS)[1]["id"]
    assert send(f"{events}/{event}/poster","city-owner",POSTER)[0]==200
    assert send(f"{events}/{event}/publish","city-owner",{})[0]==200
    initial=chat(send,question=QUESTION)[1]
    original=initial["sources"][0]
    assert original["kind"]=="event"
    assert send(original["poster_url"])[1]==poster_bytes()
    assert send(FEED)[1]["versions"][0]["document_id"]==event
    edit=draft(send,event,revision=0,from_version=1,title=FIELDS["title"])[1]
    assert publish(send,event,edit["revision"])[0]==200
    assert send(f"{events}/{event}/cancel","city-owner",{})[0]==409
    assert send(ADMIN,"city-owner")[1]["versions"][1]["legacy"]
    # Previously returned raw source URLs are live-only. Saved conversations
    # reconstruct the historical citation with a conversation-bound URL.
    save_result=chat(send,question=QUESTION)[1]
    assert save_result["sources"][0]["version"]==2
    history=send(ROOT_ROUTE+CITY+"/conversations/"+initial["conversation_id"])[1]
    historical=history["turns"][0]["answer"]["sources"][0]
    assert historical["id"]==original["id"] and historical["historical"] and historical["version"]==1
    assert send(historical["poster_url"])[1]==poster_bytes()
    # A managed announcement participates in KB comparison without masquerading
    # as a second copy of the legacy event in the Knowledge Base list.
    catalogue=send(ROOT_ROUTE+CITY+"/admin/knowledge","city-owner")[1]
    assert not any(item["id"]==event and item.get("version")==2 for item in catalogue["sources"])
    source=reviewed(send,"Unrelated synthetic instruction",text="The fictional archive opens on Tuesday at noon.")
    assert plan(send,source)["fingerprint"]


def test_failed_activation_preserves_active_version(client, db):
    send, _ = client
    document,rev=save(send)
    assert publish(send,document,rev,expires_at=scheduled_time(300))[0]==200
    working=draft(send,document,revision=0,from_version=1)[1]
    assert publish(send,document,working["revision"],effective_at=scheduled_time())[1]["code"]=="validity_gap"
    db(f"""
        create function pilot_private.reject_demo_announcement() returns trigger language plpgsql as $body$
        begin raise check_violation using message='synthetic publication failure'; end $body$;
        create trigger reject_demo_announcement before insert on pilot_private.announcement_versions
        for each row when (new.document_id='{document}' and new.version=2)
        execute function pilot_private.reject_demo_announcement();
    """)
    failed=db(claims(CITY_OWNER,f"select public.pilot_announcement_publish('{CITY}','{document}',"
                   f"{working['revision']},null,null,false)"),check=False)
    assert failed.returncode!=0 and "synthetic publication failure" in failed.stderr
    assert [row["version"] for row in send(FEED)[1]["versions"]]==[1]
    assert db(f"select count(*) from public.pilot_source_versions where document_id='{document}'")=="1"
    assert send(ADMIN+"/"+document,"city-owner")[1]["drafts"][0]["revision"]==working["revision"]
    db("drop trigger reject_demo_announcement on pilot_private.announcement_versions; "
       "drop function pilot_private.reject_demo_announcement()")
