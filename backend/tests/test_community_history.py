"""Publication windows from the public index, sitemap and article metadata."""

import datetime as dt
from collections.abc import Iterator

import httpx
import pytest

from app.modules.campus_adapter import community_history as history
from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.runner import reset_runner

TODAY = dt.datetime.now(SHANGHAI_TZ).date()
HOST = "https://f.yourtj.de"


def _timestamp(days_ago: int) -> str:
    day = TODAY - dt.timedelta(days=days_ago)
    # Midnight in Shanghai belongs to the previous UTC date.
    return dt.datetime.combine(day, dt.time(0, 5), SHANGHAI_TZ).astimezone(dt.UTC).isoformat()


def _title(i: int) -> str:
    return f"- [主题 {i}]({HOST}/p/posts/{i}.md): Categories: 课程讨论, 闲聊茶馆. 摘要"


class _PublicFeed:
    def __init__(self) -> None:
        self.publication = {100 - n: n for n in (0, 6, 7, 8, 13, 14, 29, 30, 59, 60, 68)}
        self.bumped: set[int] = set()
        self.missing: set[int] = set()
        self.requests: list[httpx.Request] = []
        self.timeouts: dict[str, int] = {}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.method == "GET" and req.url.host == "f.yourtj.de"
        self.requests.append(req)
        if self.timeouts.get(req.url.path, 0):
            self.timeouts[req.url.path] -= 1
            raise httpx.ReadTimeout("timeout", request=req)
        if req.url.path == "/llms.txt":
            return httpx.Response(
                200, text="## Topics\n" + "\n".join(map(_title, self.publication))
            )
        if req.url.path == "/sitemap.xml":
            items = "".join(
                f"<url><loc>{HOST}/p/post/{topic}</loc>"
                f"<lastmod>{_timestamp(0 if topic in self.bumped else age)}</lastmod></url>"
                for topic, age in self.publication.items()
            )
            return httpx.Response(200, text=f'<urlset xmlns="urn:sitemap">{items}</urlset>')
        assert req.url.path.startswith("/p/post/")
        topic = int(req.url.path.rsplit("/", 1)[-1])
        stamp = _timestamp(self.publication[topic])
        meta = f'<meta property="article:published_time" content="{stamp}">'
        if topic in self.missing:
            return httpx.Response(200, text=f"<head></head><body>{meta}</body>")
        return httpx.Response(200, text=f"<head>{meta}</head>")


@pytest.fixture()
def feed(monkeypatch: pytest.MonkeyPatch) -> Iterator[_PublicFeed]:
    site = _PublicFeed()
    with httpx.Client(transport=httpx.MockTransport(site), base_url=HOST) as client:
        monkeypatch.setattr(history, "_CLIENT", client)
        yield site
    history._publication_date.cache_clear()
    history._daily_hints.cache_clear()


def test_publication_boundaries_use_the_first_post_date_not_the_last_reply(
    feed: _PublicFeed,
) -> None:
    feed.bumped = {93, 92, 86, 70, 40}
    data = history.read_community_history()
    week, month = data.windows
    assert week.start_date == TODAY - dt.timedelta(days=6) and week.end_date == TODAY
    assert week.previous_start_date == TODAY - dt.timedelta(days=13)
    assert not week.partial and not month.partial
    assert [row.id for row in week.current] == ["100", "94"]
    assert week.previous and [row.id for row in week.previous] == ["93", "92", "87"]
    assert [row.id for row in month.current] == ["100", "94", "93", "92", "87", "86", "71"]
    assert month.previous and [row.id for row in month.previous] == ["70", "41"]
    assert week.current[0] == history.HistoryTopic("100", "主题 100", "课程讨论")
    assert "摘要" not in repr(data)


def test_refresh_reloads_the_index_but_reuses_immutable_publication_dates(
    feed: _PublicFeed,
) -> None:
    initial = history.read_community_history()
    assert len(feed.requests) < len(feed.publication)
    feed.requests.clear()
    reset_runner()
    feed.publication = {101: 0, **feed.publication}
    fresh = history.read_community_history(refresh=True)
    for old, new in zip(initial.windows, fresh.windows, strict=True):
        assert new.current[0].id == "101"
        assert new.current[1:] == old.current
        assert new.previous == old.previous
    assert [r.url.path for r in feed.requests] == ["/llms.txt"]
    assert feed.requests[0].headers["Cache-Control"] == "no-cache"


def test_removing_a_boundary_post_checks_only_its_replacement(feed: _PublicFeed) -> None:
    history.read_community_history()
    feed.requests.clear()
    del feed.publication[93]
    week, _ = history.read_community_history(refresh=True).windows
    assert week.previous and [row.id for row in week.previous] == ["92", "87"]
    assert [r.url.path for r in feed.requests] == ["/llms.txt", "/p/post/92"]


def test_only_the_failed_boundary_read_is_retried_once(feed: _PublicFeed) -> None:
    feed.timeouts = {"/p/post/70": 1}
    week, month = history.read_community_history().windows
    assert week.previous and month.previous
    requested = [r.url.path for r in feed.requests]
    assert requested.count("/p/post/70") == 2
    assert len(requested) == len(set(requested)) + 1


def test_repeated_index_timeout_stops_after_one_retry(feed: _PublicFeed) -> None:
    feed.timeouts = {"/llms.txt": 3}
    with pytest.raises(history.CommunityHistoryUnavailable):
        history.read_community_history()
    assert [r.url.path for r in feed.requests].count("/llms.txt") == 2


def test_blank_title_and_category_keep_a_post_without_reusing_the_excerpt() -> None:
    (topic,) = history.parse_index(
        f"- [ ]({HOST}/p/posts/31.md): Categories:  . 这段摘要不进入统计"
    )
    assert topic == history.HistoryTopic("31", "#31", "未分类")


def test_truncated_index_reports_actual_coverage_not_zero_previous_posts(
    feed: _PublicFeed,
) -> None:
    feed.publication = {100: 0, 94: 6, 93: 7, 91: 9}
    week, month = history.read_community_history().windows
    assert not week.partial and week.previous is None
    assert month.partial and month.previous is None
    assert month.start_date == TODAY - dt.timedelta(days=9)
    assert [row.id for row in month.current] == ["100", "94", "93", "91"]


def test_previous_period_cut_off_on_its_first_day_is_also_incomplete(feed: _PublicFeed) -> None:
    del feed.publication[40], feed.publication[32]
    week, month = history.read_community_history().windows
    assert week.previous
    assert not month.partial and month.previous is None


def test_no_recent_posts_is_distinct_from_a_missing_index(feed: _PublicFeed) -> None:
    feed.publication = {91: 9, 85: 15, 30: 70}
    week, _ = history.read_community_history().windows
    assert week.current == () and not week.partial
    assert week.previous and week.previous[0].id == "91"
    feed.publication.clear()
    with pytest.raises(history.CommunityHistoryUnavailable):
        history.read_community_history()


def test_missing_article_metadata_omits_only_unverified_comparisons(feed: _PublicFeed) -> None:
    feed.missing = {86}
    week, month = history.read_community_history().windows
    assert week.previous is None and month.previous
    assert [r.url.path for r in feed.requests].count("/p/post/86") == 1
    feed.missing = {93, 70}
    history._publication_date.cache_clear()
    with pytest.raises(history.CommunityHistoryUnavailable):
        history.read_community_history()


@pytest.mark.parametrize("malformed", [_title(2), _title(3), "- [失效](https://invalid.test/)"])
def test_duplicate_pinned_or_external_rows_cannot_shift_cutoffs(malformed: str) -> None:
    with pytest.raises(history.CommunityHistoryUnavailable):
        history.parse_index(f"## Topics\n{_title(2)}\n{malformed}")
