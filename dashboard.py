"""Mentor/PO overview with live usage data and a manually scored benchmark."""

import json
import re
from datetime import date, datetime, timedelta, timezone
from html import escape
from math import ceil
from pathlib import Path
from unicodedata import normalize

import streamlit as st

from services.api_client import AskApiError, get_stats


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid count")
    return value


def _number(value):
    return f"{value:,}".replace(",", ".")


def _metric(icon, label, value, note):
    return f"""
        <article class="stats-panel stats-metric">
            <div>{label}<span class="stats-icon" aria-hidden="true">{icon}</span></div>
            <strong>{value}</strong><small>{note}</small>
        </article>"""


def _daily_chart(rows):
    # Sort actual dates before formatting. Never display raw fields from /stats.
    try:
        days = sorted((date.fromisoformat(row["date"]), _count(row["count"])) for row in rows)
    except (KeyError, TypeError, ValueError):
        return '<p class="stats-placeholder">Dữ liệu theo ngày không hợp lệ.</p>'

    if not days or not any(count for _, count in days):
        return '<p class="stats-placeholder">Chưa có câu hỏi theo ngày.</p>'

    step = ceil(max(count for _, count in days) / 4)
    ticks = "".join(
        f'<span>{_number(i * step)}</span>' for i in range(4, -1, -1)
    )
    bars = []
    # Keep every bar, thinning labels for longer periods.
    label_limit = 5 if step >= 250 else 7
    stride = ceil(len(days) / label_limit)
    for i, (day, count) in enumerate(days):
        height = 100 * count / (4 * step)
        label = f"{day:%d/%m/%Y} · {_number(count)} câu hỏi"
        tip = f"{day:%d/%m/%Y} – {_number(count)} lượt hỏi"
        visible = (len(days) - 1 - i) % stride == 0
        bars.append(f"""
            <li tabindex="0" aria-label="{label}" data-tip="{tip}">
                <div style="height:{height:.3f}%">
                    <b>{_number(count) if visible else ""}</b>
                </div>
                <time datetime="{day.isoformat()}">{day.strftime("%d/%m") if visible else ""}</time>
            </li>""")
    dense = " stats-dense" if stride > 1 else ""
    return f"""
        <div class="stats-plot{dense}">
            <div class="stats-axis" aria-hidden="true">{ticks}</div>
            <ol aria-label="Lượt hỏi theo ngày">{"".join(bars)}</ol>
            <span class="stats-tip" aria-hidden="true" hidden></span>
        </div>"""


def _feedback_chart(helpful, negative, rated, rate, percentage):
    if rate is None:
        return '<p class="stats-placeholder">Chưa có đánh giá</p>'

    def legend(label, count):
        attrs = ""
        if count:
            share = f"{count / rated:.1%}".replace(".", ",")
            tip = f"{label}: {_number(count)}/{_number(rated)} ({share})"
            attrs = f' tabindex="0" aria-label="{tip}"'
        return f'<div{attrs}>{label}<b>{_number(count)}</b></div>'

    return f"""
        <div class="stats-feedback">
            <div class="stats-ring" style="--share:{rate * 100:.4f}%">
                <div><strong>{percentage}</strong>Hữu ích</div>
            </div>
            <div class="stats-legend">
                {legend("Hữu ích", helpful)}
                {legend("Chưa hữu ích", negative)}
            </div>
            <span class="stats-tip" role="tooltip" hidden></span>
        </div>"""


_VIETNAM = timezone(timedelta(hours=7))
# Defense in depth for free text. The API must still protect confidential data.
_SENSITIVE = re.compile(
    r"@|https?://|www\.|(?:\d[ .()\-]*){9}|"
    r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b|"
    r"\b(?:private|confidential|request[_ -]?id|api[_ -]?key|password|bearer|"
    r"token|secret|mật khẩu|cccd|cmnd|mssv|mã sinh viên|số tài khoản|họ và tên|"
    r"ngày sinh|địa chỉ nhà|tên (?:em|tôi|mình) là)(?:\b|_)|"
    r"\b(?:sk-|ghp_|github_pat_|AIza)[\w-]{16,}",
    re.IGNORECASE,
)


def _preview(value, request_id):
    if not isinstance(value, str) or not value.strip():
        return "—"
    check = normalize("NFKC", value)
    identifier = request_id.casefold() if isinstance(request_id, str) else ""
    if _SENSITIVE.search(check) or (identifier and identifier in check.casefold()):
        return "Đã ẩn nội dung nhạy cảm"
    return escape(value.strip(), quote=True)


def _local_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.astimezone(_VIETNAM) if stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


_PAGE_SIZE = 10
_PREVIEW_LIMIT = 20


def _recent_questions(items):
    dated = [(_local_time(item.get("created_at")), item) for item in items if isinstance(item, dict)]
    oldest = datetime.min.replace(tzinfo=_VIETNAM)
    dated.sort(key=lambda pair: pair[0] or oldest, reverse=True)
    return dated[:_PREVIEW_LIMIT]


def _question_table(items, label, group):
    rows = []
    for local, item in items:
        request_id = item.get("request_id")
        time = f'<time datetime="{local.isoformat()}">{local:%H:%M · %d/%m/%Y}</time>' if local else "—"
        rows.append(f"""
            <tr>
                <td>{_preview(item.get("question"), request_id)}</td>
                <td>{_preview(item.get("answer"), request_id)}</td>
                <td><span>{label}</span></td>
                <td>{time}</td>
            </tr>""")
    if not rows:
        return f'<div class="stats-{group} details-empty">Chưa có câu hỏi trong nhóm này.</div>'
    pages = []
    for start in range(0, len(rows), _PAGE_SIZE):
        page = rows[start:start + _PAGE_SIZE]
        summary = f"{start + 1}–{start + len(page)} / {len(rows)} câu"
        hidden = " hidden" if start else ""
        pages.append(f'<tbody data-range="{summary}"{hidden}>{"".join(page)}</tbody>')
    return f"""
        <table class="stats-{group}" aria-label="{label}">
            <thead><tr>
                <th scope="col">Câu hỏi</th><th scope="col">Câu trả lời</th>
                <th scope="col">Trạng thái</th><th scope="col">Thời gian (GMT+7)</th>
            </tr></thead>
            {"".join(pages)}
        </table>"""


def _question_details(stats):
    negative = _recent_questions(stats["not_helpful_questions"])
    missing = _recent_questions(stats["unanswered_questions"])
    show_missing = not negative and bool(missing)
    limit = ""
    if max(len(negative), len(missing)) == _PREVIEW_LIMIT:
        limit = f'<small>Tối đa {_PREVIEW_LIMIT} câu gần nhất mỗi nhóm</small>'
    # Native controls switch between the two previews without rerunning Streamlit.
    return f"""
        <section class="stats-panel stats-details">
            <div class="details-heading"><h2>Câu hỏi cần xem lại</h2>{limit}</div>
            <div class="details-toolbar">
                <div class="details-filters" role="radiogroup" aria-label="Lọc câu hỏi">
                    <label><input type="radio" name="stats-group" value="negative"
                        {"" if show_missing else "checked"}>Chưa hữu ích</label>
                    <label><input type="radio" name="stats-group" value="missing"
                        {"checked" if show_missing else ""}>Không tìm thấy thông tin</label>
                </div>
                <nav class="details-pages" aria-label="Phân trang câu hỏi" hidden>
                    <span aria-live="polite"></span>
                    <button type="button" disabled>Trước</button>
                    <strong></strong>
                    <button type="button" disabled>Sau</button>
                </nav>
            </div>
            {_question_table(negative, "Chưa hữu ích", "negative")}
            {_question_table(missing, "Không tìm thấy thông tin", "missing")}
        </section>"""


_BENCHMARK_FILE = Path(__file__).resolve().parent / "assets" / "benchmark_results.json"


def _benchmark():
    fields = ("total", "correct", "partial", "incorrect", "errors")
    try:
        data = json.loads(_BENCHMARK_FILE.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.keys() != set(fields):
            raise ValueError("Invalid benchmark fields")
        total, correct, partial, incorrect, errors = (_count(data[key]) for key in fields)
        if correct + partial + incorrect + errors != total:
            raise ValueError("Invalid benchmark total")
    except FileNotFoundError:
        return "<span>Chưa có kết quả đo</span>"
    except OSError:
        return "<span>Không thể đọc kết quả đo.</span>"
    except (ValueError, RecursionError):
        return "<span>Dữ liệu kết quả đo không hợp lệ.</span>"

    if not total:
        return "<span>Chưa có câu hỏi trong bộ đo.</span>"

    valid = total - errors
    if valid:
        percentage = f"{correct / valid:.1%}"
        score = f"""
            <div class="benchmark-rate">
                <div>Tỷ lệ đúng<span>{_number(valid)} câu hợp lệ</span></div>
                <strong>{percentage.replace(".", ",")}</strong>
                <div class="benchmark-track" aria-hidden="true">
                    <span style="width:{percentage}"></span>
                </div>
                <span>{_number(correct)}/{_number(valid)} câu đúng</span>
            </div>"""
        note = (f"Tỷ lệ đúng được tính trên {_number(valid)} câu hợp lệ; "
                f"{_number(errors)} lỗi hệ thống được thống kê riêng.")
    else:
        score = "<div>Tỷ lệ đúng<strong>—</strong></div>"
        note = "Không có câu hợp lệ để tính tỷ lệ đúng."

    return f"""
        <span class="benchmark-total">{_number(total)} câu</span>
        <div class="benchmark-scores">
            {score}
            <div>Đúng<strong>{_number(correct)}</strong></div>
            <div>Đúng một phần<strong>{_number(partial)}</strong></div>
            <div>Sai<strong>{_number(incorrect)}</strong></div>
            <div>Lỗi hệ thống<strong>{_number(errors)}</strong></div>
        </div>
        <small>{note} Kết quả đo do nhóm cập nhật thủ công.</small>"""


def _overview(stats):
    total = _count(stats["total_questions"])
    answered = _count(stats["answered_count"])
    missing = _count(stats["no_information_count"])
    rated = _count(stats["rated_count"])
    helpful = _count(stats["helpful_count"])
    negative = _count(stats["not_helpful_count"])
    rate = stats["helpful_rate"] if rated else None
    if rate is not None and (type(rate) not in (int, float) or not 0 <= rate <= 1):
        raise ValueError("Invalid helpful rate")

    percentage, note = "—", "Chưa có đánh giá"
    if rated:
        percentage = f"{rate * 100:.1f}".removesuffix(".0").replace(".", ",") + "%"
        note = f"{_number(helpful)} hữu ích / {_number(rated)} đánh giá"
    coverage = f"{_number(rated)} / {_number(total)} câu hỏi" if total else "Chưa có câu hỏi"
    metrics = [
        _metric("chat_bubble", "Tổng câu hỏi", _number(total), "Lượt hỏi đã xử lý"),
        _metric("task_alt", "Đã trả lời", _number(answered), f"{_number(missing)} chưa có thông tin"),
        _metric("thumb_up", "Lượt đánh giá", _number(rated), coverage),
        _metric("target", "Tỷ lệ hữu ích", percentage, note),
    ]
    empty = ""
    if not total:
        empty = '<div class="stats-notice" role="status">Chưa có dữ liệu thống kê.</div>'

    return f"""
        {empty}
        <div class="stats-metrics">{"".join(metrics)}</div>
        <div class="stats-charts">
            <section class="stats-panel">
                <h2>Câu hỏi theo ngày</h2>
                {_daily_chart(stats["questions_by_day"])}
            </section>
            <section class="stats-panel">
                <h2>Đánh giá hữu ích</h2>
                {_feedback_chart(helpful, negative, rated, rate, percentage)}
            </section>
        </div>
        <section class="stats-panel stats-benchmark">
            <h2>Kết quả đo bộ câu hỏi chuẩn</h2>
            {_benchmark()}
        </section>
        {_question_details(stats)}"""


def render_statistics():
    with st.container(key="dashboard"):
        with st.container(key="stats_toolbar"):
            st.html("<h2>Tổng quan</h2>")
            # A click reruns this view, issuing one fresh GET without caching details.
            st.button(":material/refresh: Làm mới", key="refresh_stats")

        content = st.empty()
        content.html('<div class="stats-notice lookup" role="status">Đang tải thống kê...</div>')
        try:
            overview = _overview(get_stats())
        except AskApiError as exc:
            # API error details can contain user text or identifiers.
            message = (
                "Dịch vụ thống kê tạm thời không khả dụng."
                if exc.status_code == 503 else "Không thể tải dữ liệu thống kê."
            )
        except (KeyError, TypeError, ValueError):
            message = "Dữ liệu thống kê không hợp lệ."
        else:
            content.html(overview)
            # Only static local code has script privileges, never the API markup.
            st.html(Path(__file__).parent / "assets" / "dashboard.html", unsafe_allow_javascript=True)
            return

        content.html(
            '<div class="stats-notice stats-error" role="alert">'
            f'{message} Nhấn “Làm mới” để thử lại.</div>'
        )
