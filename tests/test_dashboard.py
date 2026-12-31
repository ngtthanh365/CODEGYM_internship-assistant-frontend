"""Public statistics and navigation with all HTTP requests mocked."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

import dashboard
from services import api_client


APP = Path(__file__).resolve().parents[1] / "app.py"
BASE = "http://127.0.0.1:1"
PRIVATE = {
    "question": "PRIVATE_QUESTION",
    "answer": "PRIVATE_ANSWER",
    "request_id": "PRIVATE_ID",
}
FULL = {
    "total_questions": 80,
    "answered_count": 63,
    "no_information_count": 17,
    "rated_count": 40,
    "helpful_count": 33,
    "not_helpful_count": 7,
    "helpful_rate": 0.825,
    "questions_by_day": [
        {"date": "2026-01-02", "count": 18},
        {"date": "2025-12-31", "count": 51},
        {"date": "2026-01-01", "count": 11},
    ],
    "not_helpful_questions": [PRIVATE],
    "unanswered_questions": [PRIVATE],
    "request_id": "PRIVATE_ID",
}


def response(payload, code=200):
    result = Mock(ok=code == 200, status_code=code)
    result.json.return_value = payload
    return result


@pytest.fixture
def http(monkeypatch):
    get = Mock(return_value=response(FULL))
    post = Mock(side_effect=AssertionError("Unexpected POST"))
    monkeypatch.setattr(api_client, "BACKEND_BASE_URL", BASE)
    monkeypatch.setattr(api_client.requests, "get", get)
    monkeypatch.setattr(api_client.requests, "post", post)
    return get, post


def open_dashboard():
    app = AppTest.from_file(str(APP)).run()
    app.radio(key="user_role").set_value("Mentor / PO").run()
    assert not app.exception
    assert not app.text_area
    return app


def markup(app):
    return "\n".join(element.value for element in app.get("html"))


@pytest.fixture
def benchmark_file(tmp_path, monkeypatch):
    path = tmp_path / "benchmark_results.json"
    monkeypatch.setattr(dashboard, "_BENCHMARK_FILE", path)
    return path


def test_public_overview_shows_kpis_without_private_data(http, benchmark_file):
    get, post = http
    app = open_dashboard()
    content = markup(app)
    get.assert_called_once_with(BASE + "/stats", timeout=api_client.REQUEST_TIMEOUT_SECONDS)
    post.assert_not_called()
    for value in ("80", "63", "40", "82,5%"):
        assert f"<strong>{value}</strong>" in content
    assert "17 chưa có thông tin" in content
    assert "Hữu ích<b>33</b>" in content
    assert "Chưa hữu ích<b>7</b>" in content
    assert "Dữ liệu chi tiết cần quyền truy cập Mentor/PO" not in content
    assert "Chưa có kết quả đo" in content
    for forbidden in ("PRIVATE_", "request_id", "Độ chính xác", "19/25", "42/50", "84%"):
        assert forbidden not in content
    assert "PRIVATE_" not in str(app.main)


def test_manual_benchmark_uses_only_valid_questions(http, benchmark_file):
    get, post = http
    get.return_value = response(dict(FULL, benchmark_results={"correct": 0}))
    result = dict(total=50, correct=41, partial=2, incorrect=3, errors=4)
    benchmark_file.write_text(json.dumps(result), encoding="utf-8")
    app = open_dashboard()
    content = markup(app)
    assert "50 câu" in content and "89,1%" in content and "46 câu hợp lệ" in content
    assert "41/46 câu đúng" in content and 'style="width:89.1%"' in content
    assert "Tỷ lệ đúng được tính trên 46 câu hợp lệ; 4 lỗi hệ thống được thống kê riêng." in content
    assert "Kết quả đo do nhóm cập nhật thủ công." in content
    for label, value in (("Đúng", 41), ("Đúng một phần", 2), ("Sai", 3), ("Lỗi hệ thống", 4)):
        assert f"{label}<strong>{value}</strong>" in content

    benchmark_file.write_text(json.dumps(dict(result, correct=23, partial=20)), encoding="utf-8")
    app.button(key="refresh_stats").click().run()
    assert "50,0%" in markup(app) and "23/46 câu đúng" in markup(app)
    assert 'style="width:50.0%"' in markup(app)
    assert "89,1%" not in markup(app)
    assert get.call_count == 2
    post.assert_not_called()


@pytest.mark.parametrize("raw", [
    "{", "[]", '{"total": 50}',
    '{"total": 4, "correct": 1, "partial": 0, "incorrect": 0, "errors": 1}',
    '{"total": 1, "correct": true, "partial": 0, "incorrect": 0, "errors": 0}',
    '{"total": 1, "correct": 1.0, "partial": 0, "incorrect": 0, "errors": 0}',
    '{"total": 1, "correct": 2, "partial": -1, "incorrect": 0, "errors": 0}',
])
def test_bad_benchmark_keeps_live_dashboard_available(http, benchmark_file, raw):
    benchmark_file.write_text(raw, encoding="utf-8")
    content = markup(open_dashboard())
    assert "Dữ liệu kết quả đo không hợp lệ." in content
    assert "82,5%" in content and "Câu hỏi cần xem lại" in content


@pytest.mark.parametrize("total", [0, 4])
def test_benchmark_without_valid_questions(http, benchmark_file, total):
    result = dict(total=total, correct=0, partial=0, incorrect=0, errors=total)
    benchmark_file.write_text(json.dumps(result), encoding="utf-8")
    content = markup(open_dashboard())
    card = content.split('class="stats-panel stats-benchmark">')[1].split("</section>")[0]
    assert "%" not in card and "benchmark-track" not in card
    if total:
        assert "Không có câu hợp lệ" in card and "Lỗi hệ thống<strong>4</strong>" in card
    else:
        assert "Chưa có câu hỏi trong bộ đo" in card


def test_detail_groups_use_vietnam_time_and_only_supplied_answers(http):
    get, post = http
    get.return_value = response(dict(
        FULL,
        not_helpful_questions=[dict(question="Nộp báo cáo ở đâu?", answer="Trên lớp học.",
                                    created_at="2025-12-31T17:10:00Z", request_id="id-omit")],
        unanswered_questions=[
            dict(question="Lịch tham quan?", created_at="2026-01-01T09:30:00+09:00"),
            dict(question="Lịch mới?", answer="Phản hồi từ API", created_at="invalid"),
        ],
    ))
    content = markup(open_dashboard())
    negative, missing = content.split('<table class="stats-missing"')
    assert "Nộp báo cáo ở đâu?" in negative and "Trên lớp học." in negative
    assert "<span>Chưa hữu ích</span>" in negative and "00:10 · 01/01/2026" in negative
    assert "Lịch tham quan?" in missing and "07:30 · 01/01/2026" in missing
    assert "<span>Không tìm thấy thông tin</span>" in missing
    assert "<td>—</td>" in missing.split("</tr>")[1]
    assert "Phản hồi từ API" in missing and "invalid" not in missing
    assert "id-omit" not in content
    assert get.call_count == 1
    post.assert_not_called()


@pytest.mark.parametrize("negative, missing", [([], []), ([{"question": "A?"}], []),
                                               ([], [{"question": "B?"}])])
def test_empty_detail_groups(http, negative, missing):
    get, _ = http
    get.return_value = response(dict(
        FULL, not_helpful_questions=negative, unanswered_questions=missing,
    ))
    content = markup(open_dashboard())
    assert content.count("Chưa có câu hỏi trong nhóm này.") == (not negative) + (not missing)
    assert ("A?" in content) == bool(negative)
    assert ("B?" in content) == bool(missing)
    assert "<strong>82,5%</strong>" in content


def test_detail_html_is_escaped_and_sensitive_fields_stay_off_client(http):
    get, post = http
    long_text = "x" * 2000
    get.return_value = response(dict(
        FULL,
        not_helpful_questions=[
            dict(question=long_text + '<img src="x"> &', answer="<script>'a'</script>",
                 created_at="<unsafe>", internal="internal-omit", request_id="id-omit"),
            dict(question="Liên hệ demo@example.invalid", answer="SĐT 090 000 0000"),
        ],
        unanswered_questions=[
            dict(question="Xem id-omit", request_id="id-omit", answer="Mật khẩu: test-omit"),
            None,
        ],
    ))
    app = open_dashboard()
    content = markup(app)
    assert long_text + "&lt;img src=&quot;x&quot;&gt; &amp;" in content
    assert "&lt;script&gt;&#x27;a&#x27;&lt;/script&gt;" in content
    for unsafe in ("<unsafe>", '<img src="x">', "<script>'a'", "internal-omit", "id-omit",
                   "demo@example.invalid", "090 000 0000", "test-omit"):
        assert unsafe not in content and unsafe not in str(app.main)
    post.assert_not_called()


def test_daily_counts_are_sorted_across_years(http):
    content = markup(open_dashboard())
    labels = ["31/12/2025 · 51", "01/01/2026 · 11", "02/01/2026 · 18"]
    positions = [content.index(label) for label in labels]
    assert positions == sorted(positions)


def test_empty_stats_and_refresh(http):
    get, post = http
    get.side_effect = [response({}), response(FULL)]
    app = open_dashboard()
    content = markup(app)
    assert "Chưa có dữ liệu thống kê" in content
    assert "Chưa có đánh giá" in content
    assert "Chưa có câu hỏi theo ngày" in content
    assert "stats-ring" not in content
    app.button(key="refresh_stats").click().run()
    assert not app.exception
    assert "82,5%" in markup(app)
    assert "Chưa có dữ liệu thống kê" not in markup(app)
    assert get.call_count == 2
    post.assert_not_called()


@pytest.mark.parametrize("rated", [0, 5])
def test_zero_helpfulness_is_distinct_from_no_ratings(http, rated):
    get, _ = http
    get.return_value = response(dict(
        FULL, rated_count=rated, helpful_count=0, not_helpful_count=rated, helpful_rate=0,
    ))
    content = markup(open_dashboard())
    assert ("<strong>0%</strong>" in content) == bool(rated)
    assert ("Chưa có đánh giá" in content) == (rated == 0)
    assert ("stats-ring" in content) == bool(rated)


def test_service_error_never_exposes_backend_message(http):
    get, post = http
    get.side_effect = [
        response({"detail": "PRIVATE_ERROR", "request_id": "PRIVATE_ID"}, 503),
        response(FULL),
    ]
    app = open_dashboard()
    content = markup(app)
    assert "Dịch vụ thống kê tạm thời không khả dụng" in content
    assert "PRIVATE_" not in content
    assert "stats-metrics" not in content
    app.button(key="refresh_stats").click().run()
    assert "stats-metrics" in markup(app)
    assert get.call_count == 2
    post.assert_not_called()


def test_invalid_day_is_not_interpolated(http):
    get, _ = http
    get.return_value = response(dict(
        FULL, questions_by_day=[{"date": "PRIVATE_INVALID_DATE", "count": 2}],
    ))
    content = markup(open_dashboard())
    assert "Dữ liệu theo ngày không hợp lệ" in content
    assert "PRIVATE_" not in content


def test_switching_roles_preserves_chat_without_reposting(http):
    get, post = http
    post.side_effect = [
        response(dict(status="answered", answer="PRIVATE_CHAT", request_id="PRIVATE_ID",
                      sources=[{"title": "PRIVATE_SOURCE", "page": 5}])),
        response({"status": "saved"}),
    ]
    app = AppTest.from_file(str(APP)).run()
    app.button(key="sample_question_0").click().run()
    turn_id = app.session_state["turns"][0]["id"]
    app.button(key=f"feedback_helpful_{turn_id}").click().run()
    get.assert_not_called()
    app.radio(key="user_role").set_value("Mentor / PO").run()
    app.button(key="refresh_stats").click().run()
    assert "PRIVATE_" not in markup(app)
    assert not app.text_area
    app.radio(key="user_role").set_value("Thực tập sinh").run()
    assert not app.exception
    assert app.session_state["turns"][0]["id"] == turn_id
    assert "PRIVATE_CHAT" in markup(app) and "PRIVATE_SOURCE" in markup(app)
    assert "Đã ghi nhận, cảm ơn bạn!" in markup(app)
    assert get.call_count == 2
    assert [c.args[0] for c in post.call_args_list] == [BASE + "/ask", BASE + "/feedback"]


@pytest.mark.parametrize("size", [0, 1, 10, 11, 20, 21])
def test_review_pages_are_newest_first_and_bounded(http, size):
    get, post = http
    items = [dict(question=f"Câu {day}", created_at=f"2026-01-{day:02}T09:00:00Z")
             for day in range(1, size + 1)]
    get.return_value = response(dict(FULL, not_helpful_questions=items, unanswered_questions=[]))
    content = markup(open_dashboard())
    assert "Câu hỏi cần xem lại" in content and "Chi tiết câu hỏi" not in content
    count = min(size, 20)
    assert ("20 câu gần nhất" in content) == (count == 20)
    pages = content.split('<tbody data-range="')[1:]
    assert len(pages) == (count + 9) // 10
    for i, page in enumerate(pages):
        start, end = i * 10, min(count, i * 10 + 10)
        attrs, rows = page.split("</tbody>")[0].split(">", 1)
        assert attrs == f'{start + 1}–{end} / {count} câu"' + (" hidden" if i else "")
        assert rows.count("<tr>") == end - start
        questions = [row.split("</td>")[0] for row in rows.split("<td>Câu ")[1:]]
        assert questions == [str(size - j) for j in range(start, end)]
    assert get.call_count == 1
    post.assert_not_called()


def test_review_sort_compares_instants_and_puts_missing_times_last(http):
    get, _ = http
    get.return_value = response(dict(FULL, unanswered_questions=[
        dict(question="Thiếu giờ"),
        dict(question="Trước", created_at="2026-01-01T01:00:00+07:00"),
        dict(question="Sau", created_at="2025-12-31T19:00:00Z"),
    ]))
    content = markup(open_dashboard())
    assert content.index("<td>Sau") < content.index("<td>Trước") < content.index("<td>Thiếu giờ")


@pytest.mark.parametrize("helpful, negative", [(25, 18), (0, 0), (0, 4), (4, 0)])
def test_donut_tooltip_values_only_for_nonempty_segments(http, helpful, negative):
    get, _ = http
    total = helpful + negative
    get.return_value = response(dict(
        FULL, helpful_count=helpful, not_helpful_count=negative, rated_count=total,
        helpful_rate=round(helpful / total, 4) if total else 0,
    ))
    content = markup(open_dashboard())
    assert ('role="tooltip"' in content) == bool(total)
    for label, value in (("Hữu ích", helpful), ("Chưa hữu ích", negative)):
        if value:
            rate = f"{value / total:.1%}".replace(".", ",")
            assert f'aria-label="{label}: {value}/{total} ({rate})"' in content
        else:
            assert f'aria-label="{label}:' not in content
