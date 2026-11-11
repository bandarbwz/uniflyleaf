import base64
from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image
from pypdf import PdfWriter

from university_api.private_chats import AccountError
from university_api.student_features import write_feature


def test_handbook_upload_requires_a_real_pdf():
    store = Mock()
    store.request.return_value = [{"id": "request", "status": "pending_review"}]
    pdf = PdfWriter()
    pdf.add_blank_page(width=100, height=100)
    buf = BytesIO()
    pdf.write(buf)
    body = {"name": "Example University", "handbook": base64.b64encode(buf.getvalue()).decode()}
    store.headers = {}
    assert write_feature(store, "/api/university-requests", body)[1]["status"] == "pending_review"
    body["handbook"] = base64.b64encode(b"%PDF-fake %%EOF").decode()
    with pytest.raises(AccountError):
        write_feature(store, "/api/university-requests", body)
    assert store.request.call_count == 1


def test_optional_photo_roundtrip_and_removal():
    store = Mock()
    store.headers = {}
    store.user_id = "test"
    buf = BytesIO()
    Image.new("RGB", (2, 2)).save(buf, format="PNG")
    photo = base64.b64encode(buf.getvalue()).decode()
    for image in (photo, None):
        stored = "\\x" + buf.getvalue().hex() if image else None
        store.request.side_effect = [None, [{"name": "Student", "photo": stored,
                                            "university": "City University Malaysia"}]]
        profile = write_feature(store, "/api/profile", {"name": "Student", "photo": image})[1]
        assert profile["photo"] == image
