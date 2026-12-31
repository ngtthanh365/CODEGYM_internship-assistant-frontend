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
)
from config import BACKEND_BASE_URL
from dashboard import render_statistics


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


def render_header(title):
    st.html(f'<div class="qa-header">{brand_html()}<h1>{html.escape(title)}</h1></div>')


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
            else:
                st.markdown(":material/insights: Số liệu tổng hợp")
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
    render_header("Hỏi đáp thực tập")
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
    render_header("Thống kê sử dụng")
    render_statistics()
