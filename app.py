import base64
import html
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import streamlit as st

from services.api_client import (
    AskApiError,
    ask_question,
    submit_feedback,
    get_stats,
)
from config import BACKEND_BASE_URL


# =========================================
# PAGE CONFIG
# =========================================

st.set_page_config(
    page_title="InternHub QA – Hỏi đáp thực tập",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="auto",
)


# =========================================
# LOAD CSS
# =========================================

with open("assets/style.css", "r", encoding="utf-8") as css_file:
    st.markdown(
        f"<style>{css_file.read()}</style>",
        unsafe_allow_html=True,
    )


# =========================================
# SESSION STATE
# =========================================

defaults = {
    "turns": [],
    "question_input": "",
    "input_error": None,
    "ratings": {},
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


# Short labels keep the cards compact. Always submit the full question.
sample_questions = [
    (
        "Hành trình thực tập", "route",
        "Hành trình của thực tập sinh tại CodeGym sẽ làm những gì?",
    ),
    (
        "Đội ngũ đồng hành", "group",
        "Đội ngũ đồng hành và hướng dẫn trong giai đoạn thực tập gồm những ai?",
    ),
    (
        "Lịch và nhóm K17", "calendar_month",
        "Thời gian thực tập K17 bắt đầu và kết thúc khi nào, một nhóm dự án gồm bao nhiêu sinh viên?",
    ),
    (
        "Quy định dùng AI", "code",
        "Trong lúc làm dự án mình có được dùng AI hỗ trợ code không và cần lưu ý quy định gì?",
    ),
    (
        "Khóa học LMS", "menu_book",
        "Mình cần hoàn thành những khóa nào trên LMS trong đợt thực tập?",
    ),
]


def new_question():
    state = st.session_state
    state.turns = []
    state.question_input = ""
    state.input_error = None
    state.pop("pending_ask", None)
    state.pop("retry_question", None)


@st.cache_resource(show_spinner=False)
def ask_pool():
    # Only HTTP calls run in workers. All chat data belongs to the session.
    return ThreadPoolExecutor(thread_name_prefix="internhub-ask")


def queue_question(sample=None):
    state = st.session_state
    if "pending_ask" in state:
        return

    question = (state.question_input if sample is None else sample).strip()
    state.question_input = ""
    # Identify a fresh validation attempt even if the same error is repeated.
    state.input_error = None if question else uuid4().hex
    if not question:
        return

    turn = {
        "id": uuid4().hex,
        "question": question,
        "status": "loading",
        "answer": "",
        "sources": [],
        "request_id": None,
        "error": None,
        "rating": None,
        "feedback_error": None,
    }
    state.turns.append(turn)
    # A rerun (e.g. voting on a previous answer) reuses this same request.
    state.pending_ask = ask_pool().submit(ask_question, question)


def finish_question():
    state = st.session_state
    job = state.pending_ask
    turn = state.turns[-1]
    try:
        result = job.result()
    except AskApiError as exc:
        result = {"status": "error", "error": exc.user_message, "request_id": exc.request_id}
    except Exception:
        result = {
            "status": "error",
            "error": "Đã xảy ra lỗi không mong muốn. Vui lòng thử lại sau.",
        }

    # Ignore late responses after the user started a new conversation.
    if state.get("pending_ask") is not job:
        return
    for key in ("status", "answer", "sources", "request_id", "error"):
        if key in result:
            turn[key] = result[key]
    if turn["error"]:
        state.retry_question = turn["question"]
    else:
        turn["rating"] = state.ratings.get(turn["request_id"])
    del state.pending_ask
    st.rerun()


def rate_answer(turn, rating):
    state = st.session_state
    request_id = turn["request_id"]
    if request_id in state.ratings:
        return
    try:
        receipt = submit_feedback(request_id, rating)
    except AskApiError as exc:
        turn["feedback_error"] = exc.user_message
        return

    # HTTP 409 confirms an earlier vote but doesn't identify its value.
    saved = rating if receipt["status"] == "saved" else "already_rated"
    if receipt["status"] == "saved":
        turn["animate_feedback"] = True
    state.ratings[request_id] = saved
    for item in state.turns:
        if item["request_id"] == request_id:
            item["rating"] = saved
            item["feedback_error"] = None


# =========================================
# STATISTICS HELPERS
# =========================================

def _as_percent(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if 0 <= number <= 1:
        number *= 100

    return max(0, min(100, number))



# =========================================
# STATISTICS DASHBOARD
# =========================================


def render_statistics():

    import pandas as pd

    # PAGE HEADER
    st.markdown(
        """
        <div class="stats-header">
            <div class="stats-breadcrumb">
                InternHub <span>/</span> Thống kê sử dụng
            </div>
            <h1>Thống kê sử dụng</h1>
            <p>Theo dõi tình hình sử dụng trợ lý InternHub.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # LOAD STATISTICS
    try:
        with st.spinner("Đang tải dữ liệu thống kê..."):
            stats = get_stats()

    except AskApiError as exc:
        st.error(exc.user_message)
        return

    except Exception as exc:
        st.error("Không thể tải dữ liệu thống kê. Vui lòng thử lại.")
        st.exception(exc)
        return

    if not isinstance(stats, dict):
        st.warning("Dữ liệu thống kê không hợp lệ.")
        return

    # SUMMARY DATA
    total = stats.get("total_questions", 0) or 0
    rated = stats.get("rated_count", 0) or 0
    helpful = stats.get("helpful_count", 0) or 0
    not_helpful = stats.get("not_helpful_count", 0) or 0
    answered = stats.get("answered_count", 0) or 0

    helpful_rate = _as_percent(stats.get("helpful_rate"))
    accuracy_rate = _as_percent(stats.get("accuracy_rate"))

    helpful_display = (
        f"{helpful_rate:.0f}%"
        if helpful_rate is not None else "—"
    )

    accuracy_display = (
        f"{accuracy_rate:.0f}%"
        if accuracy_rate is not None else "—"
    )
    # SUMMARY CARDS
    cards_html = f"""
    <div class="stats-card-grid">

        <div class="stats-card">
            <div class="stats-card-top">
                <span>Tổng câu hỏi</span>
                <span class="stats-card-icon purple">▤</span>
            </div>
            <div class="stats-card-value">{total:,}</div>
            <div class="stats-card-note">Tổng lượt câu hỏi</div>
        </div>

        <div class="stats-card">
            <div class="stats-card-top">
                <span>Lượt đánh giá</span>
                <span class="stats-card-icon purple">♧</span>
            </div>
            <div class="stats-card-value">{rated:,}</div>
            <div class="stats-card-note">
                {rated:,} / {total:,} câu hỏi
            </div>
        </div>

        <div class="stats-card">
            <div class="stats-card-top">
                <span>Tỷ lệ hữu ích</span>
                <span class="stats-card-icon orange">◎</span>
            </div>
            <div class="stats-card-value">{helpful_display}</div>
            <div class="stats-card-note">
                {helpful:,} hữu ích / {rated:,} đánh giá
            </div>
        </div>

        <div class="stats-card">
            <div class="stats-card-top">
                <span>Độ chính xác</span>
                <span class="stats-card-icon purple">▣</span>
            </div>
            <div class="stats-card-value">{accuracy_display}</div>
            <div class="stats-card-note">Theo dữ liệu API</div>
        </div>

    </div>
    """

    st.html(cards_html)

    # CHART LAYOUT
    chart_col1, chart_col2 = st.columns(
        [1.65, 1],
        gap="small",
    )

    # DAILY QUESTIONS CHART
    with chart_col1:

        with st.container(key="stats-daily-panel"):

            st.markdown(
                """
                <div class="stats-panel-heading">
                    Câu hỏi theo ngày
                    <span class="stats-period">7 ngày</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            daily_data = stats.get("questions_by_day", [])

            if isinstance(daily_data, list) and daily_data:

                df_daily = pd.DataFrame(daily_data)

                if {"date", "count"}.issubset(df_daily.columns):

                    df_daily["count"] = pd.to_numeric(
                        df_daily["count"],
                        errors="coerce",
                    ).fillna(0)

                    parsed_dates = pd.to_datetime(
                        df_daily["date"],
                        errors="coerce",
                        format="mixed",
                    )

                    df_daily = df_daily.loc[
                        parsed_dates.notna()
                    ].copy()

                    df_daily["date_sort"] = parsed_dates[
                        parsed_dates.notna()
                    ]

                    df_daily = df_daily.sort_values("date_sort")

                    df_daily["date_label"] = (
                        df_daily["date_sort"].dt.strftime("%d/%m")
                    )

                    if not df_daily.empty:

                        df_daily["is_latest"] = (
                            df_daily["date_sort"]
                            == df_daily["date_sort"].max()
                        )

                        st.vega_lite_chart(
                            df_daily,
                            {
                                "height": 205,
                                "width": "container",
                                "mark": {
                                    "type": "bar",
                                    "cornerRadiusTopLeft": 5,
                                    "cornerRadiusTopRight": 5,
                                    "size": 34,
                                },
                                "encoding": {
                                    "x": {
                                        "field": "date_label",
                                        "type": "ordinal",
                                        "title": None,
                                        "axis": {
                                            "labelAngle": 0,
                                            "labelColor": "#687087",
                                            "labelFontSize": 11,
                                            "domain": False,
                                            "ticks": False,
                                        },
                                        "sort": {
                                            "field": "date_sort",
                                            "order": "ascending",
                                        },
                                    },
                                    "y": {
                                        "field": "count",
                                        "type": "quantitative",
                                        "title": None,
                                        "scale": {"zero": True},
                                        "axis": {
                                            "tickCount": 4,
                                            "grid": True,
                                            "gridColor": "#E9EBF2",
                                            "gridDash": [3, 3],
                                            "domain": False,
                                            "ticks": False,
                                            "labelColor": "#687087",
                                            "labelFontSize": 10,
                                        },
                                    },
                                    "color": {
                                        "condition": {
                                            "test": "datum.is_latest === true",
                                            "value": "#F26A21",
                                        },
                                        "value": "#6876C8",
                                    },
                                    "tooltip": [
                                        {
                                            "field": "date_label",
                                            "title": "Ngày",
                                        },
                                        {
                                            "field": "count",
                                            "title": "Số câu hỏi",
                                        },
                                    ],
                                },
                                "config": {
                                    "view": {"stroke": None},
                                    "background": "transparent",
                                },
                            },
                            use_container_width=True,
                        )

                    else:
                        st.info("Chưa có dữ liệu câu hỏi theo ngày.")

                else:
                    st.info("Dữ liệu biểu đồ chưa đúng định dạng.")

            else:
                st.info("Chưa có dữ liệu câu hỏi theo ngày.")

    # FEEDBACK DONUT CHART
    with chart_col2:

        with st.container(key="stats-feedback-panel"):

            st.markdown(
                """
                <div class="stats-panel-heading">
                    Đánh giá hữu ích
                </div>
                """,
                unsafe_allow_html=True,
            )

            if rated > 0:

                feedback_data = pd.DataFrame({
                    "Loại đánh giá": [
                        "Hữu ích",
                        "Chưa hữu ích",
                    ],
                    "Số lượt": [
                        helpful,
                        not_helpful,
                    ],
                })

                st.vega_lite_chart(
                    feedback_data,
                    {
                        "width": "container",
                        "height": 205,
                        "layer": [
                            {
                                "mark": {
                                    "type": "arc",
                                    "innerRadius": 57,
                                    "outerRadius": 80,
                                    "stroke": "#FFFFFF",
                                    "strokeWidth": 2,
                                },
                                "encoding": {
                                    "theta": {
                                        "field": "Số lượt",
                                        "type": "quantitative",
                                    },
                                    "color": {
                                        "field": "Loại đánh giá",
                                        "type": "nominal",
                                        "scale": {
                                            "domain": [
                                                "Hữu ích",
                                                "Chưa hữu ích",
                                            ],
                                            "range": [
                                                "#303F9F",
                                                "#F28A38",
                                            ],
                                        },
                                        "legend": {
                                            "orient": "right",
                                            "title": None,
                                            "labelColor": "#515B73",
                                            "labelFontSize": 11,
                                        },
                                    },
                                    "tooltip": [
                                        {
                                            "field": "Loại đánh giá",
                                        },
                                        {
                                            "field": "Số lượt",
                                        },
                                    ],
                                },
                            },
                            {
                                "data": {
                                    "values": [{
                                        "value": helpful_display,
                                    }],
                                },
                                "mark": {
                                    "type": "text",
                                    "fontSize": 23,
                                    "fontWeight": "bold",
                                    "color": "#202B50",
                                    "dy": -5,
                                },
                                "encoding": {
                                    "text": {"field": "value"},
                                },
                            },
                            {
                                "data": {
                                    "values": [{
                                        "value": "Hữu ích",
                                    }],
                                },
                                "mark": {
                                    "type": "text",
                                    "fontSize": 10,
                                    "color": "#778097",
                                    "dy": 17,
                                },
                                "encoding": {
                                    "text": {"field": "value"},
                                },
                            },
                        ],
                        "config": {
                            "view": {"stroke": None},
                            "background": "transparent",
                        },
                    },
                    use_container_width=True,
                )

            else:
                st.info("Chưa có lượt đánh giá.")

    # =========================================
    # MENTOR DASHBOARD - TWO PANELS
    # =========================================

    attention_questions = []

    not_helpful_questions = stats.get(
        "not_helpful_questions", []
    )

    unanswered_questions = stats.get(
        "unanswered_questions", []
    )

    if isinstance(not_helpful_questions, list):
        for item in not_helpful_questions:
            if isinstance(item, dict):
                attention_questions.append({
                    "question": item.get("question", "—"),
                    "answer": item.get("answer") or "—",
                    "status": "Chưa hữu ích",
                    "time": item.get("created_at", "—"),
                })

    if isinstance(unanswered_questions, list):
        for item in unanswered_questions:
            if isinstance(item, dict):
                attention_questions.append({
                    "question": item.get("question", "—"),
                    "answer": "Chưa có câu trả lời",
                    "status": "Chưa trả lời",
                    "time": item.get("created_at", "—"),
                })

    # BENCHMARK DATA - DEMO
    # Thay bằng dữ liệu benchmark thực tế khi API hỗ trợ.

    previous_percent = 76
    previous_correct = 19
    previous_total = 25

    latest_percent = 84
    latest_correct = 42
    latest_total = 50

    # BUILD QUESTION ROWS

    question_rows = ""

    for item in attention_questions[:20]:

        question_text = html.escape(str(item["question"]))
        answer_text = html.escape(str(item["answer"]))
        status_text = html.escape(str(item["status"]))
        time_text = html.escape(str(item["time"]))

        question_rows += f"""
        <tr>
            <td class="question-cell">{question_text}</td>
            <td class="answer-cell">{answer_text}</td>
            <td>
                <span class="mentor-status">
                    {status_text}
                </span>
            </td>
            <td class="time-cell">{time_text}</td>
        </tr>
        """

    if not question_rows:
        question_rows = """
        <tr>
            <td colspan="4" style="text-align:center;padding:25px;">
                Chưa có câu hỏi cần chú ý.
            </td>
        </tr>
        """

    # RENDER TWO PANELS

    mentor_html = f"""
    <div class="mentor-dashboard">

        <!-- PANEL 1: BENCHMARK -->

        <section class="mentor-panel">

            <div class="mentor-panel-header">
                <div class="mentor-panel-title">
                    Kết quả đo bộ câu hỏi chuẩn
                </div>
                <span class="mentor-panel-count">
                    Minh họa
                </span>
            </div>

            <div class="mentor-benchmark-grid">

                <div class="mentor-benchmark-card">

                    <div class="mentor-benchmark-top">
                        <span class="mentor-benchmark-label">
                            Lần đo trước
                        </span>
                        <span class="mentor-benchmark-total">
                            {previous_total} câu
                        </span>
                    </div>

                    <div class="mentor-benchmark-percent">
                        {previous_percent}%
                    </div>

                    <div class="mentor-progress-track">
                        <div
                            class="mentor-progress-fill previous"
                            style="width:{previous_percent}%">
                        </div>
                    </div>

                    <div class="mentor-benchmark-note">
                        {previous_correct}/{previous_total} đúng
                    </div>

                </div>

                <div class="mentor-benchmark-card">

                    <div class="mentor-benchmark-top">
                        <span class="mentor-benchmark-label">
                            Lần đo gần nhất
                        </span>
                        <span class="mentor-benchmark-total">
                            {latest_total} câu
                        </span>
                    </div>

                    <div class="mentor-benchmark-percent">
                        {latest_percent}%
                    </div>

                    <div class="mentor-progress-track">
                        <div
                            class="mentor-progress-fill latest"
                            style="width:{latest_percent}%">
                        </div>
                    </div>

                    <div class="mentor-benchmark-note">
                        {latest_correct}/{latest_total} đúng
                    </div>

                </div>

            </div>

        </section>

        <!-- PANEL 2: UNHELPFUL QUESTIONS -->

        <section class="mentor-panel">

            <div class="mentor-panel-header">
                <div class="mentor-panel-title">
                    Câu trả lời chưa hữu ích
                </div>

                <span class="mentor-panel-count">
                    {len(attention_questions)} câu
                </span>
            </div>

            <table class="mentor-question-table">

                <colgroup>
                    <col style="width:40%">
                    <col style="width:27%">
                    <col style="width:16%">
                    <col style="width:17%">
                </colgroup>

                <thead>
                    <tr>
                        <th>Câu hỏi</th>
                        <th>Câu trả lời</th>
                        <th>Đánh giá</th>
                        <th>Thời gian</th>
                    </tr>
                </thead>

                <tbody>
                    {question_rows}
                </tbody>

            </table>

        </section>

    </div>
    """

    st.html(mentor_html)


def brand_html():
    logo = Path(__file__).parent / "assets" / "internhub-logo.webp"
    image = base64.b64encode(logo.read_bytes()).decode("ascii")
    return (
        '<div class="brand-lockup">'
        f'<img src="data:image/webp;base64,{image}" alt="InternHub by CodeGym">'
        '<span>QA</span></div>'
    )


def render_sidebar():
    with st.sidebar:
        st.html(brand_html())
        intern = st.session_state.get("user_role", "Thực tập sinh") == "Thực tập sinh"
        with st.container(key="current_page"):
            st.markdown(
                ":material/chat_bubble: Hỏi đáp"
                if intern else ":material/bar_chart: Thống kê sử dụng"
            )
        if intern:
            st.button(
                ":material/add: Câu hỏi mới",
                key="new_question_button",
                use_container_width=True,
                on_click=new_question,
            )

        with st.container(key="sidebar_bottom"):
            role = st.radio(
                "Vai trò",
                ["Thực tập sinh", "Mentor / PO"],
                horizontal=True,
                label_visibility="collapsed",
                key="user_role",
            )
            with st.expander("Cài đặt kết nối"):
                st.caption("Backend đang sử dụng")
                st.code(BACKEND_BASE_URL, language=None)
            if intern:
                st.markdown(":material/group: Cần hỗ trợ? Hỏi mentor.")
            with st.container(key="privacy"):
                st.markdown(":material/shield: Không nhập thông tin cá nhân.")
    return role


def render_suggestions():
    with st.container(key="welcome"):
        st.html(
            '<div class="welcome-copy">'
            '<h2>Bạn muốn <span>hỏi gì?</span></h2>'
            '<p>Tra cứu sổ tay thực tập, kèm nguồn tham chiếu.</p>'
            '<strong>Câu hỏi thường gặp</strong></div>'
        )
        with st.container(key="sample_questions"):
            for index, (label, icon, question) in enumerate(sample_questions):
                st.button(
                    f":material/{icon}: {label}",
                    help=question,
                    key=f"sample_question_{index}",
                    use_container_width=True,
                    on_click=queue_question,
                    args=(question,),
                )


def render_sources(sources):
    st.markdown(f":material/menu_book: **Nguồn tham chiếu ({len(sources)})**")
    cards = []
    for source in sources:
        title = html.escape(str(source.get("title") or "Tài liệu tham khảo"))
        page = source.get("page")
        page_html = (
            f"<span>Trang {html.escape(str(page))}</span>"
            if page is not None else ""
        )
        cards.append(f"<li><strong>{title}</strong>{page_html}</li>")
    st.html(f'<ul class="source-list">{"".join(cards)}</ul>')


def render_feedback(turn):
    saved = turn["rating"]
    with st.container(key=f"vote-{turn['id']}"):
        if saved == "already_rated":
            st.html('<div class="feedback-existing" role="status">Câu trả lời này đã được đánh giá.</div>')
        elif saved:
            # Consume the animation on the first render after a confirmed save.
            effect = " is-new" if turn.pop("animate_feedback", False) else ""
            st.html(
                f'<div class="feedback-confirm{effect}" role="status">'
                'Đã ghi nhận, cảm ơn bạn!</div>'
            )
        else:
            st.markdown("Bạn thấy hữu ích?")
        for rating, icon, label in [
            ("helpful", "thumb_up", "Hữu ích"),
            ("not_helpful", "thumb_down", "Chưa hữu ích"),
        ]:
            st.button(
                f":material/{icon}: {label}",
                key=f"feedback_{rating}_{turn['id']}",
                type="primary" if saved == rating else "secondary",
                disabled=saved is not None,
                on_click=rate_answer,
                args=(turn, rating),
            )
    if not saved and turn["feedback_error"]:
        st.error(turn["feedback_error"])


def render_turn(turn):
    with st.container(key=f"turn-{turn['id']}"):
        question = html.escape(turn["question"])
        st.html(f'<div class="question-preview">{question}</div>')
        st.markdown(":material/chat: **InternHub QA**")
        with st.container(key=f"response-{turn['id']}"):
            if turn["status"] == "loading":
                st.html('<div class="lookup" role="status">Đang tra cứu...</div>')
                return
            if turn["status"] == "error":
                st.error(turn["error"])
                if turn["request_id"]:
                    with st.expander("Chi tiết lỗi"):
                        st.caption(f"Mã hỗ trợ: {turn['request_id']}")
                return
            if turn["status"] == "no_information":
                st.html('<strong class="no-info-label">Không tìm thấy thông tin</strong>')

            answer = turn["answer"].strip()
            if answer:
                st.html(f'<div class="answer-body">{html.escape(answer)}</div>')
            else:
                st.warning("Hệ thống chưa nhận được nội dung trả lời hợp lệ.")

            if turn["status"] == "answered" and turn["sources"]:
                render_sources(turn["sources"])
            render_feedback(turn)


def render_composer():
    state = st.session_state
    if "retry_question" in state:
        state.question_input = state.pop("retry_question")
    with st.container(key="composer"):
        if state.input_error:
            with st.container(key=f"validation-{state.input_error}"):
                st.error("Vui lòng nhập câu hỏi trước khi gửi.")
        else:
            # Keep the form at the same render position while a request runs.
            st.empty()
        with st.form("ask_form"):
            st.text_area(
                "Câu hỏi của bạn",
                placeholder="Nhập câu hỏi…",
                height=80,
                max_chars=2000,
                label_visibility="collapsed",
                key="question_input",
            )
            st.html(
                '<div class="compose-details"><div class="compose-hint">'
                '<kbd>Ctrl</kbd> + <kbd>Enter</kbd> gửi'
                '<span> · <kbd>Enter</kbd> xuống dòng</span></div>'
                '<span class="compose-count">0/2000</span></div>'
            )
            st.form_submit_button(
                ":material/send: Gửi", type="primary", on_click=queue_question,
                disabled="pending_ask" in state,
            )
        st.html('<div class="fine-print">Mỗi câu hỏi độc lập. Hãy đối chiếu nguồn.</div>')


def render_intern():
    st.html(f'<div class="qa-header">{brand_html()}<h1>Hỏi đáp thực tập</h1></div>')
    with st.container(key="intern"):
        with st.container(key="conversation"):
            if not st.session_state.turns:
                render_suggestions()
            for turn in st.session_state.turns:
                render_turn(turn)
        render_composer()

    # Only static, local code has script privileges. Never interpolate API or user data.
    st.html(Path(__file__).parent / "assets" / "chat.html", unsafe_allow_javascript=True)
    if "pending_ask" in st.session_state:
        finish_question()


if render_sidebar() == "Thực tập sinh":
    render_intern()
else:
    render_statistics()
    st.markdown(
        """
        <div class="main-footer">
            InternHub · Trợ lý hỏi đáp thực tập
            <br>
            Hỗ trợ tra cứu thông tin từ sổ tay thực tập
            <br>
            <span>
                Thông tin trả lời cần được đối chiếu với tài liệu nguồn.
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
