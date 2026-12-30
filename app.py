
import html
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
    page_title="InternHub – Hỏi đáp thực tập",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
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
    "result": None,
    "error": None,
    "last_question": "",
    "question_input": "",
    "sample_question_pending": None,
    "error_request_id": None,
    "rated_request_ids": [],
    "feedback_message": None,
    "feedback_error": None,
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


# =========================================
# SAMPLE QUESTIONS
# =========================================

sample_questions = [
    "Hành trình của thực tập sinh tại CodeGym sẽ làm những gì?",
    "Đội ngũ đồng hành và hướng dẫn trong giai đoạn thực tập gồm những ai?",
    "Thời gian thực tập K17 bắt đầu và kết thúc khi nào, một nhóm dự án gồm bao nhiêu sinh viên?",
    "Trong lúc làm dự án mình có được dùng AI hỗ trợ code không và cần lưu ý quy định gì?",
    "Mình cần hoàn thành những khóa nào trên LMS trong đợt thực tập?",
]


def select_sample_question(sample):
    st.session_state.question_input = sample
    st.session_state.sample_question_pending = sample


def new_question():
    st.session_state.result = None
    st.session_state.error = None
    st.session_state.last_question = ""
    st.session_state.question_input = ""
    st.session_state.sample_question_pending = None
    st.session_state.error_request_id = None
    st.session_state.feedback_message = None
    st.session_state.feedback_error = None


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


# =========================================
# SIDEBAR
# =========================================

with st.sidebar:

    st.markdown(
        """
        <div class="brand-area">
            <div class="brand-logo">🎓</div>
            <div>
                <div class="brand-title">InternHub</div>
                <div class="brand-subtitle">INTERNSHIP ASSISTANT</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="sidebar-label">KHÔNG GIAN DÀNH CHO</div>',
        unsafe_allow_html=True,
    )

    user_role = st.radio(
        "Vai trò",
        ["Thực tập sinh", "Mentor / PO"],
        horizontal=True,
        label_visibility="collapsed",
        key="user_role",
    )

    st.markdown("---")

    if st.button(
        "＋  Câu hỏi mới",
        use_container_width=True,
        key="new_question_button",
        disabled=user_role != "Thực tập sinh",
    ):
        new_question()
        st.rerun()

    st.markdown(
        """
        <div class="sidebar-help">
            <div class="help-icon">✦</div>
            <div class="help-title">Cần hỗ trợ?</div>
            <div class="help-description">
                Hỏi mentor nếu bạn cần giải đáp thêm
                về quá trình thực tập.
            </div>
        </div>

        <div class="sidebar-notice">
            <span>ⓘ</span>
            Không nhập thông tin cá nhân.
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("---")

    with st.expander("⚙️ Cài đặt kết nối"):
        st.caption("Backend đang sử dụng:")
        st.code(BACKEND_BASE_URL, language=None)
        st.caption("Địa chỉ được đọc từ BACKEND_BASE_URL.")

    st.markdown(
        """
        <div class="sidebar-footer">
            InternHub · 2026
        </div>
        """,
        unsafe_allow_html=True,
    )


# =========================================
# MAIN CONTENT - INTERN
# =========================================

if user_role == "Thực tập sinh":

    # MAIN HEADER

    st.markdown(
        """
        <div class="main-topbar">
            <div class="topbar-breadcrumb">
                InternHub <span>/</span> Hỏi đáp thực tập
            </div>
            <div class="topbar-status">
                <span class="status-dot"></span>
                Trợ lý trực tuyến
            </div>
        </div>

        <div class="page-hero">
            <div class="hero-tag">INTERNHUB ASSISTANT</div>
            <h1>Hỏi đáp thực tập</h1>
            <p>
                Tra cứu sổ tay thực tập, tìm hiểu quy định
                và nhận câu trả lời kèm nguồn tham chiếu.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # QUESTION COMPOSER

    st.markdown(
        """
        <div class="composer-heading">
            <div class="composer-heading-icon">✦</div>
            <div>
                <div class="composer-title">
                    Bạn muốn tìm hiểu điều gì?
                </div>
                <div class="composer-description">
                    Nhập câu hỏi hoặc chọn một gợi ý bên dưới.
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # FORM

    with st.form(
        key="ask_form",
        clear_on_submit=False,
    ):

        question = st.text_area(
            "Câu hỏi của bạn",
            placeholder="Nhập câu hỏi bạn muốn tìm hiểu...",
            height=110,
            max_chars=2000,
            label_visibility="collapsed",
            key="question_input",
        )

        form_col1, form_col2 = st.columns([7, 1])

        with form_col1:
            st.markdown(
                '<div class="input-hint">Enter để gửi câu hỏi qua nút gửi · '
                'Hãy đối chiếu câu trả lời với nguồn tham khảo.</div>',
                unsafe_allow_html=True,
            )

        with form_col2:
            submitted = st.form_submit_button(
                "Gửi ↑",
                type="primary",
                use_container_width=True,
            )

    # SAMPLE QUESTIONS

    with st.container(key="sample_questions"):

        st.markdown(
            """
            <div class="sample-section">
                <div class="sample-title">Câu hỏi thường gặp</div>
                <div class="sample-description">
                    Chọn một câu hỏi để InternHub tự động tra cứu.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for i in range(0, len(sample_questions), 2):

            col1, col2 = st.columns(2)

            with col1:
                st.button(
                    f"✦  {sample_questions[i]}",
                    key=f"sample_question_{i}",
                    use_container_width=True,
                    on_click=select_sample_question,
                    args=(sample_questions[i],),
                )

            if i + 1 < len(sample_questions):
                with col2:
                    st.button(
                        f"✦  {sample_questions[i + 1]}",
                        key=f"sample_question_{i + 1}",
                        use_container_width=True,
                        on_click=select_sample_question,
                        args=(sample_questions[i + 1],),
                    )

    # AUTO SUBMIT SAMPLE QUESTION

    sample_pending = st.session_state.sample_question_pending

    if sample_pending:
        question = sample_pending
        st.session_state.sample_question_pending = None
        submitted = True

    # PROCESS QUESTION

    if submitted:

        if not question or not question.strip():

            st.session_state.error = (
                "Vui lòng nhập câu hỏi trước khi gửi."
            )
            st.session_state.result = None

        else:

            current_question = question.strip()

            st.session_state.error = None
            st.session_state.error_request_id = None
            st.session_state.result = None
            st.session_state.last_question = current_question
            st.session_state.feedback_message = None
            st.session_state.feedback_error = None

            try:
                with st.spinner(
                    "InternHub đang tìm kiếm thông tin..."
                ):
                    result = ask_question(current_question)

                st.session_state.result = result

            except AskApiError as exc:

                st.session_state.error = exc.user_message

                if exc.request_id:
                    st.session_state.error_request_id = exc.request_id

            except Exception:

                st.session_state.error = (
                    "Đã xảy ra lỗi không mong muốn. Vui lòng thử lại sau."
                )

    # DISPLAY ERROR

    if st.session_state.error:

        st.error(st.session_state.error)

        request_id = st.session_state.get("error_request_id")

        if request_id:
            st.caption(f"Mã yêu cầu: {request_id}")

    # DISPLAY ANSWER

    if st.session_state.result:

        result = st.session_state.result

        st.markdown(
            """
            <div class="result-section-heading">
                <span>✦</span>
                Kết quả trả lời
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""
            <div class="question-preview">
                <div class="question-label">CÂU HỎI CỦA BẠN</div>
                <div>{html.escape(st.session_state.last_question)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ANSWER

        answer = result.get("answer")

        if isinstance(answer, str) and answer.strip():

            st.markdown(
                f"""
                <div class="answer-card">
                    {html.escape(answer)}
                </div>
                """,
                unsafe_allow_html=True,
            )

        else:
            st.warning(
                "Hệ thống chưa nhận được nội dung trả lời hợp lệ."
            )

        # SOURCES

        sources = result.get("sources", [])
        status = result.get("status")

        if (
            status != "no_information"
            and isinstance(sources, list)
            and sources
        ):

            st.markdown(
                '<div class="source-heading">📚 Nguồn tham khảo</div>',
                unsafe_allow_html=True,
            )

            for index, source in enumerate(sources, start=1):

                if not isinstance(source, dict):
                    continue

                title = source.get("title") or "Tài liệu tham khảo"
                page = source.get("page")

                source_title = html.escape(str(title))

                page_html = (
                    f'<span class="source-page">'
                    f'Trang {html.escape(str(page))}</span>'
                    if page is not None else ""
                )

                st.markdown(
                    f"""
                    <div class="source-card">
                        <span class="source-number">{index}</span>
                        <span class="source-name">{source_title}</span>
                        {page_html}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # REQUEST ID & FEEDBACK

        request_id = result.get("request_id")

        if request_id:

            st.caption(
                f"Mã yêu cầu: {html.escape(str(request_id))}"
            )

            st.markdown(
                "### Bạn có hài lòng với câu trả lời này không?"
            )

            if request_id in st.session_state.rated_request_ids:

                st.success("Cảm ơn bạn đã gửi đánh giá!")

            else:

                feedback_col1, feedback_col2 = st.columns(2)

                with feedback_col1:

                    if st.button(
                        "👍 Hữu ích",
                        key=f"feedback_helpful_{request_id}",
                        use_container_width=True,
                    ):

                        try:
                            submit_feedback(request_id, "helpful")

                            if request_id not in st.session_state.rated_request_ids:
                                st.session_state.rated_request_ids.append(
                                    request_id
                                )

                            st.session_state.feedback_error = None

                        except AskApiError as exc:
                            st.session_state.feedback_error = exc.user_message

                        st.rerun()

                with feedback_col2:

                    if st.button(
                        "👎 Không hữu ích",
                        key=f"feedback_not_helpful_{request_id}",
                        use_container_width=True,
                    ):

                        try:
                            submit_feedback(request_id, "not_helpful")

                            if request_id not in st.session_state.rated_request_ids:
                                st.session_state.rated_request_ids.append(
                                    request_id
                                )

                            st.session_state.feedback_error = None

                        except AskApiError as exc:
                            st.session_state.feedback_error = exc.user_message

                        st.rerun()

                if st.session_state.feedback_error:
                    st.error(st.session_state.feedback_error)


# =========================================
# MAIN CONTENT - MENTOR / PO
# =========================================

else:
    render_statistics()


# =========================================
# GLOBAL FOOTER
# =========================================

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
