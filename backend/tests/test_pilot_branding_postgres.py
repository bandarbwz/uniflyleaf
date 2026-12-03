"""Branding HTTP contracts, isolation and real PostgreSQL publication checks."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from uuid import uuid4

from PIL import Image
import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, MERANTI, MERANTI_ADMIN, ROOT_ROUTE, chat, claims,
    client, db, db_cluster, literal,
)

CITY_BRAND = {"display_name": "City Campus",
              "light": {"primary": "#452553", "secondary": "#154f39"},
              "dark": {"primary": "#f5c8fd", "secondary": "#a4f2cd"}}
MERANTI_BRAND = {"display_name": "Meranti Campus",
                 "light": {"primary": "#193f38", "secondary": "#633007"},
                 "dark": {"primary": "#8df5dd", "secondary": "#ffd09a"}}
WORKER = "synthetic-branding-upload-validation-worker"


@pytest.fixture(autouse=True)
def configure(db, monkeypatch):
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", WORKER)
    db(f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner'),"
       f"('{MERANTI}','{MERANTI_ADMIN['id']}','owner'); "
       f"insert into pilot_private.knowledge_upload_config(worker_digest) values (sha256(convert_to('{WORKER}','UTF8')))")


def route(tenant, suffix):
    return ROOT_ROUTE+tenant+suffix


def admin(send, body=None, tenant=CITY, account="city-owner"):
    return send(route(tenant,"/admin/branding"),account,body)


def profile(send, tenant=CITY, account="city"):
    return send(route(tenant,"/branding"),account)


def logo(size=(28,12), mime="image/png"):
    buffer=BytesIO()
    Image.new("RGB",size,"#154f39").save(buffer,"PNG" if mime=="image/png" else "JPEG")
    return {"mime":mime,"original":b64encode(buffer.getvalue()).decode()},buffer.getvalue()


def save(revision=0, config=CITY_BRAND, file=None, logo_action="keep"):
    data={"action":"save","revision":revision,"config":config,"logo_action":logo_action}
    return data|({"file":file,"logo_action":"replace"} if file else {})


def publish(send, revision, **scope):
    return admin(send,{"revision":revision,"action":"publish"},**scope)


def test_name_colors_and_image_validation(client, db):
    send,_=client
    before=admin(send)[1]
    assert before["revision"]==0 and before["draft"] is None
    broken=({"display_name":"Campus\nName","error":"branding_name"},
            {"display_name":" ","error":"branding_name"},
            {"light":{"primary":"#ffffff","secondary":"#154f39"},"error":"branding_light_primary_contrast"},
            {"dark":{"primary":"#edf4fc","secondary":"#193153"},"error":"branding_dark_secondary_contrast"},
            {"dark":{"primary":"#fff","secondary":"red); display:none"},"error":"branding_color"})
    for case in broken:
        expected=case["error"]
        values={k:v for k,v in case.items() if k!="error"}
        status,result,_=admin(send,save(config=CITY_BRAND|values))
        assert status==400 and result["code"]==expected
    assert admin(send,save(file={"mime":"image/svg+xml","original":b64encode(b"<svg></svg>").decode()}))[0]==400
    assert admin(send,save(file={"mime":"image/png","original":b64encode(b"fake image bytes").decode()}))[0]==400
    assert admin(send,save(file=logo((4097,1))[0]))[1]["code"]=="invalid_logo_dimensions"
    assert admin(send,save(file={"mime":"image/png","original":"A"*2_796_208}))[0]==413
    direct=claims(CITY_OWNER,f"select public.pilot_branding_change('{CITY}',0,'save',"
                  f"{literal(json.dumps(CITY_BRAND))}::jsonb,'replace',{literal(json.dumps(logo()[0]))}::jsonb,null)")
    assert json.loads(db(direct))=={"error":"forbidden"}
    assert admin(send)[1]["revision"]==0
    assert db("select count(*) from pilot_private.branding_logos")=="0"


def test_permission_separation_and_private_logo_routes(client,db):
    send,_=client
    assert admin(send,account="city-admin")[0]==403
    assert admin(send,account="city")[0]==403
    assert profile(send,account=None)[0]==401
    db(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','branding_read')")
    assert admin(send,account="city-admin")[0]==200
    assert admin(send,save(),account="city-admin")[0]==403
    db(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','branding_write')")
    file,raw=logo(mime="image/jpeg")
    assert admin(send,save(file=file),account="city-admin")[0]==200
    assert publish(send,1,account="city-admin")[0]==403
    draft_path=route(CITY,"/admin/branding/1/logo")
    status,result,headers=send(draft_path,"city-admin")
    assert status==200 and result==raw and headers["Cache-Control"]=="private, no-store"
    assert headers["X-Content-Type-Options"]=="nosniff"
    assert send(draft_path,"city")[0]==403
    assert send(draft_path,"meranti-admin")[0]==403
    assert send(route(CITY,"/branding/1/logo"))[0]==404
    assert db(claims(CITY_STUDENT,"select original from pilot_private.branding_logos"),check=False).returncode!=0
    assert db(claims(CITY_ADMIN,"delete from pilot_private.knowledge_audit"),check=False).returncode!=0
    db(f"delete from pilot_private.knowledge_permissions where university_id='{CITY}' and permission='branding_write'; "
       f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','branding_publish')")
    assert admin(send,save(1),account="city-admin")[0]==403
    assert publish(send,1,account="city-admin")[0]==200
    assert send(route(CITY,"/branding/1/logo"))[1]==raw


def test_draft_discard_and_default_restore_require_publication(client,db):
    send,_=client
    default=profile(send)[1]
    tenant_row=db(f"select id,display_name,status from public.pilot_universities where id='{CITY}'")
    allowance=db(f"select rollout_seat_cap from public.pilot_entitlements where university_id='{CITY}'")
    first,raw=logo()
    assert admin(send,save(file=first))[1]=={"revision":1,"version":0}
    assert profile(send)[1]==default
    assert publish(send,1)[1]=={"revision":2,"version":1}
    assert profile(send)[1]==CITY_BRAND|{"version":1,"has_logo":True}
    new,raw_new=logo((12,28))
    assert admin(send,save(2, MERANTI_BRAND, new))[0]==200
    assert send(route(CITY,"/branding/1/logo"))[1]==raw
    assert admin(send,{"revision":3,"action":"discard"})[0]==200
    assert admin(send)[1]["draft"] is None
    assert send(route(CITY,"/admin/branding/3/logo"),"city-owner")[0]==404
    assert admin(send,save(4, MERANTI_BRAND, new))[0]==200
    assert publish(send,5)[0]==200
    assert send(route(CITY,"/branding/2/logo"))[1]==raw_new
    assert send(route(CITY,"/branding/1/logo"))[0]==404
    assert admin(send,{"revision":6,"action":"restore"})[0]==200
    restored=admin(send)[1]["draft"]
    assert restored["display_name"]==default["display_name"] and not restored["has_logo"]
    assert profile(send)[1]["version"]==2
    assert publish(send,7)[0]==200
    assert profile(send)[1]==default|{"version":3}
    assert send(route(CITY,"/branding/3/logo"))[0]==404
    assert [row["version"] for row in admin(send)[1]["history"]]==[3,2,1]
    assert db("select count(*) from pilot_private.branding_logos")=="2"
    assert db(f"select id,display_name,status from public.pilot_universities where id='{CITY}'")==tenant_row
    assert db(f"select rollout_seat_cap from public.pilot_entitlements where university_id='{CITY}'")==allowance
    audit=json.loads(db("select jsonb_agg(jsonb_build_object('action',action,'detail',detail,'actor',actor_id)) "
                        "from pilot_private.knowledge_audit where action like 'branding_%'"))
    assert {row["action"] for row in audit}=={"branding_save","branding_publish","branding_discard","branding_restore"}
    assert any(row["detail"]["after"]["logo"]["sha256"] for row in audit if row["action"]=="branding_save")
    assert "original" not in json.dumps(audit) and set(row["actor"] for row in audit)=={CITY_OWNER["id"]}


def test_concurrent_write_and_failed_publication_leave_current_version(client,db):
    send,_=client
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _:admin(send,save())[0],range(2)))==[200,409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _:publish(send,1)[0],range(2)))==[200,409]
    assert admin(send,save(2,MERANTI_BRAND))[0]==200
    db("""create function pilot_private.reject_demo_theme() returns trigger language plpgsql as $body$
        begin raise check_violation using message='synthetic publication failure'; end $body$;
        create trigger reject_demo_theme before insert on pilot_private.branding_versions
        for each row when (new.version=2) execute function pilot_private.reject_demo_theme();""")
    try:
        attempt=db(claims(CITY_OWNER,f"select public.pilot_branding_change('{CITY}',3,'publish',null,null,null,null)"),check=False)
        assert attempt.returncode and "synthetic publication failure" in attempt.stderr
        assert profile(send)[1]==CITY_BRAND|{"version":1,"has_logo":False}
        assert admin(send)[1]["revision"]==3 and admin(send)[1]["draft"]["display_name"]=="Meranti Campus"
        assert db("select count(*) from pilot_private.branding_versions")=="1"
    finally:
        db("drop trigger reject_demo_theme on pilot_private.branding_versions; drop function pilot_private.reject_demo_theme()")


def test_two_tenants_use_only_their_published_branding_even_with_usage_denied(client):
    send,_=client
    first,raw=logo()
    second,other_raw=logo((12,28))
    assert admin(send,save(file=first))[0]==200
    assert admin(send,save(config=MERANTI_BRAND,file=second),tenant=MERANTI,account="meranti-admin")[0]==200
    assert publish(send,1)[0]==200
    assert publish(send,1,tenant=MERANTI,account="meranti-admin")[0]==200
    assert profile(send,MERANTI,"city")[0]==403
    assert admin(send,save(2),tenant=MERANTI)[0]==403
    for tenant,account,config,expected in ((CITY,"city",CITY_BRAND,raw),(MERANTI,"meranti",MERANTI_BRAND,other_raw)):
        assert profile(send,tenant,account)[1]==config|{"version":1,"has_logo":True}
        assert send(route(tenant,"/branding/1/logo"),account)[1]==expected
    response=send(route(CITY,"/admin/students/limits"),"city-owner",{"limits":{"questions_day":0}})
    assert response[0]==200
    denied=chat(send,key=str(uuid4()))
    assert (denied[0],denied[1]["code"])==(429,"question_quota")
    assert profile(send)[1]["display_name"]=="City Campus"
    assert send(route(CITY,"/branding/1/logo"))[1]==raw
