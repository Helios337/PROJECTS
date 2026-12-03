import re

from app import db
from conftest import application_data, form_token, submit

PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def test_valid_resume_is_saved_and_served_to_admin(client):
    response = submit(client, files={"resume": ("ada-cv.pdf", PDF, "application/pdf")})
    assert response.status_code == 303
    ref = re.search(r"ref=(APP-[A-Z0-9]{6})", response.headers["location"]).group(1)
    row = db.get_application(ref)
    assert row["resume_name"] == "ada-cv.pdf"
    assert row["resume_size"] == len(PDF)

    download = client.get(f"/admin/{ref}/resume", auth=("admin", "secret"))
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"
    assert download.content == PDF


def test_resume_with_wrong_type_is_rejected(client):
    response = submit(
        client,
        files={"resume": ("notes.txt", b"hello there", "text/plain")},
    )
    assert response.status_code == 422
    assert "PDF, DOC or DOCX" in response.text
    with db.db() as conn:
        assert conn.execute("SELECT count(*) FROM applications").fetchone()[0] == 0


def test_fake_pdf_is_rejected(client):
    response = submit(
        client,
        files={"resume": ("cv.pdf", b"not really a pdf", "application/pdf")},
    )
    assert response.status_code == 422
    assert "does not look like a real PDF" in response.text


def test_oversized_resume_is_rejected(client):
    big = b"%PDF" + (b"x" * (5 * 1024 * 1024))
    response = submit(client, files={"resume": ("big.pdf", big, "application/pdf")})
    assert response.status_code == 422
    assert "over 5 MB" in response.text
    with db.db() as conn:
        assert conn.execute("SELECT count(*) FROM applications").fetchone()[0] == 0


def test_resume_download_requires_auth_and_ownership(client):
    ref = re.search(
        r"ref=(APP-[A-Z0-9]{6})",
        submit(client, files={"resume": ("ada.pdf", PDF, "application/pdf")}).headers["location"],
    ).group(1)
    assert client.get(f"/admin/{ref}/resume").status_code == 401
    assert client.get("/admin/APP-NOPE99/resume", auth=("admin", "secret")).status_code == 404


def test_uploaded_file_is_not_in_a_public_path(client):
    ref = re.search(
        r"ref=(APP-[A-Z0-9]{6})",
        submit(client, files={"resume": ("ada.pdf", PDF, "application/pdf")}).headers["location"],
    ).group(1)
    row = db.get_application(ref)
    public = client.get(f"/static/{row['resume_path']}")
    assert public.status_code == 404


def test_fixture_token_is_still_usable_after_validation_errors(client):
    token = form_token(client)
    bad = client.post(
        "/apply",
        data=application_data(email="not-an-email") | {"token": token},
        follow_redirects=False,
    )
    assert bad.status_code == 422
    good = client.post(
        "/apply",
        data=application_data(email="ada@example.com") | {"token": token},
        follow_redirects=False,
    )
    assert good.status_code == 303
