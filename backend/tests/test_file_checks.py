from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

URL = "/api/v1/insights/file-check"
HEADERS = {"Content-Type": "application/octet-stream"}


@pytest.fixture()
def signed_in(client: TestClient) -> TestClient:
    client.get("/api/v1/auth/callback", params={"code": "mock:student:测试用户:user"})
    return client


def test_file_check_requires_login(client: TestClient) -> None:
    assert client.post(f"{URL}/pdf", content=b"example", headers=HEADERS).status_code == 401


def test_counts_pdf_pages(signed_in: TestClient) -> None:
    pdf = PdfWriter()
    pdf.add_blank_page(width=200, height=300)
    pdf.add_blank_page(width=200, height=300)
    stream = BytesIO()
    pdf.write(stream)
    response = signed_in.post(f"{URL}/pdf", content=stream.getvalue(), headers=HEADERS)
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {"pages": 2}


def test_inspects_zip_without_returning_file_names(signed_in: TestClient) -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.mkdir("src/")
        archive.writestr("src/solution.py", "print(2)")
        archive.writestr("src/test.PY", "print(3)")
        archive.writestr("__MACOSX/._report.pdf", b"metadata")
    response = signed_in.post(f"{URL}/zip", content=stream.getvalue(), headers=HEADERS)
    assert response.json() == {"count": 2, "extensions": ["py"]}


@pytest.mark.parametrize("kind", ["zip", "pdf"])
def test_wrong_format_is_unreadable(signed_in: TestClient, kind: str) -> None:
    response = signed_in.post(f"{URL}/{kind}", content=b"wrong format", headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["code"] == "UNREADABLE_FILE"


def test_oversize_file_is_rejected_before_parsing(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.modules.qa.file_checks.MAX_BYTES", 2)
    response = signed_in.post(f"{URL}/pdf", content=b"abc", headers=HEADERS)
    assert response.status_code == 413
