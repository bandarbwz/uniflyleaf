"""Review labels are display-only and require current KB read access to the exact version."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from university_api.pilot_access import PilotError
from university_api.pilot_knowledge import warning_scopes


def example(state, targets, labels=None):
    return {"confirmed": state, "legacy": False, "targets": targets, "labels": labels or []}


def bind(source, version, targets):
    return {"source_id":source, "source_version":version, "academic_targets":targets}


def scoped_store(responses, calls):
    def rpc(name, university, **params):
        assert name=="pilot_knowledge_audience_scope" and university=="same-authorized-tenant"
        assert params["p_audience"] is None and params["p_revision"] is None and params["p_targets"] is None
        key=params["p_id"],params["p_version"]
        calls.append(key)
        value=responses[key]
        if isinstance(value, PilotError):
            raise value
        return value
    return SimpleNamespace(university="same-authorized-tenant",rpc=rpc)


def test_review_resolves_only_immutable_source_scope_and_keeps_fingerprint_input_intact():
    ids=["faculty-id","programme-id","intake-id"]
    types=["faculty","programme","intake"]
    labels=[{"id":id,"kind":kind,"name":name}
            for id,kind,name in zip(ids,types,["Engineering","Robotics","2028 cohort"],strict=True)]
    verification={("registered",1):example(True,[]),("registered",2):example(True,ids,labels),
                  ("legacy",1):{"confirmed":False,"legacy":True,"targets":[],"labels":[]}}
    flags=[bind("registered",1,[]),bind("registered",2,ids),bind("registered",2,ids),bind("legacy",1,[])]
    snapshot=deepcopy(flags)
    calls=[]
    enriched=warning_scopes(scoped_store(verification,calls),flags)
    assert flags==snapshot
    assert calls==[("registered",1),("registered",2),("legacy",1)]
    assert enriched[0]["academic_scope"]==enriched[3]["academic_scope"]=={"state":"university_wide"}
    assert enriched[1]["academic_scope"]==enriched[2]["academic_scope"]=={
        "state":"named", "labels":[{key:row[key] for key in ("kind","name")} for row in labels]
    }


@pytest.mark.parametrize("resolution",[
    example(True,["foreign"],[{"id":"foreign","kind":"faculty","name":"Unrelated faculty"}]),
    example(True,["expected"],[{"id":"foreign","kind":"faculty","name":"Unrelated faculty"}]),
    example(True,["expected"],[]),
    PilotError(404,"knowledge_unavailable","Scope unavailable"),
])
def test_scoped_label_mismatch_or_unavailable_never_discloses_names(resolution):
    store=scoped_store({("versioned",1):resolution},[])
    result=warning_scopes(store,[bind("versioned",1,["expected"])])
    assert result[0]["academic_scope"]=={"state":"protected","known_scoped":True}
    assert "Unrelated faculty" not in repr(result)


@pytest.mark.parametrize("status",[401,403])
def test_label_request_authorization_loss_is_not_rendered_as_a_presentation_fallback(status):
    failure=PilotError(status,"forbidden","Scope access was revoked")
    store=scoped_store({("versioned",1):failure},[])
    with pytest.raises(PilotError) as exc:
        warning_scopes(store,[bind("versioned",1,["expected"])])
    assert exc.value is failure
