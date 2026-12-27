"""The total and rows on the lecture wall use the same publication and expiry filters."""

import datetime as dt

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.public_portal import router
from app.persistence.models import EntryVersion, KnowledgeEntry, utcnow


def test_public_entry_pages_share_filtered_totals(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = utcnow()
    for i in range(26):
        entry = KnowledgeEntry(
            source_url=f"https://news.example.edu/{i:02d}",
            scene="notice" if i == 0 else "lecture",
            visibility="campus_only" if i == 1 else "public",
            publish_status="published",
            valid_until=now + dt.timedelta(minutes=i - 3) if i in (2, 4) else None,
        )
        db_session.add(entry)
        db_session.flush()
        version = EntryVersion(
            entry_id=entry.id,
            version_no=1,
            content_fingerprint=f"{i:064x}",
            title=f"讲座 {i}",
            source_published_at=now - dt.timedelta(days=i // 2),
            review_status="approved",
            index_status="pending" if i == 3 else "indexed",
        )
        db_session.add(version)
        db_session.flush()
        entry.current_version_id = version.id
    db_session.commit()

    url = "/api/v1/public/entries"
    assert client.get(url).headers["X-Total-Count"] == "23"
    params = {"scene": "lecture", "page_size": 5}
    titles = []
    for page in range(1, 7):
        result = client.get(url, params={**params, "page": page})
        assert result.headers["X-Total-Count"] == "22"
        titles.extend(row["title"] for row in result.json())
    assert titles == [f"讲座 {i}" for i in range(4, 26)]
    last = {**params, "page": 5}
    cached = client.get(url, params=last)
    assert cached.headers["X-Total-Count"] == "22"
    assert [item["title"] for item in cached.json()] == ["讲座 24", "讲座 25"]

    # An earlier item expires without a database write while the final page is cached.
    monkeypatch.setattr(router, "utcnow", lambda: now + dt.timedelta(minutes=2))
    shifted = client.get(url, params=last)
    assert shifted.headers["X-Total-Count"] == "21"
    assert [item["title"] for item in shifted.json()] == ["讲座 25"]

    # A private uncommitted change bypasses the shared projection.
    entry.publish_status = "withdrawn"
    db_session.flush()
    response = Response()
    assert router.get_public_entries(response, "lecture", 5, 5, db_session) == []
    assert response.headers["X-Total-Count"] == "20"
