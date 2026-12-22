import streamlit as st

from services.api_client import AskApiError, ask_question
from config import BACKEND_BASE_URL

st.set_page_config(
    page_title="InternHub – Trợ lý hỏi đáp thực tập",
    page_icon="🎓",
    layout="centered",
)

st.title("🎓 InternHub")
st.subheader("Trợ lý hỏi đáp thực tập")
st.caption(
    "Tra cứu quy định trong sổ tay thực tập. "
    "Câu trả lời được cung cấp dựa trên tài liệu hiện có."
)

with st.expander("Thông tin kết nối", expanded=False):
    st.write(f"Backend: `{BACKEND_BASE_URL}`")
    st.caption("Địa chỉ được đọc từ biến môi trường BACKEND_BASE_URL.")

st.info(
    "Nhập câu hỏi liên quan đến quy định thực tập. "
    "Hệ thống sẽ trả lời kèm tiêu đề và số trang nguồn nếu tìm thấy."
)

with st.form("ask_form", clear_on_submit=False):
    question = st.text_area(
        "Câu hỏi của bạn",
        placeholder="Ví dụ: Thực tập sinh cần làm gì khi muốn xin nghỉ phép?",
        height=110,
        max_chars=2000,
    )
    submitted = st.form_submit_button("Gửi câu hỏi", type="primary", use_container_width=True)

if submitted:
    if not question or not question.strip():
        st.warning("Vui lòng nhập câu hỏi trước khi gửi.")
    else:
        try:
            with st.spinner("Đang tìm kiếm thông tin trong sổ tay..."):
                result = ask_question(question.strip())

            st.markdown("### Câu trả lời")
            answer = result.get("answer")
            if isinstance(answer, str) and answer.strip():
                st.write(answer)
            else:
                st.warning("Hệ thống chưa nhận được nội dung trả lời hợp lệ.")

            sources = result.get("sources")
            if isinstance(sources, list) and sources:
                st.markdown("#### Nguồn tham khảo")
                for index, source in enumerate(sources, start=1):
                    if not isinstance(source, dict):
                        continue
                    title = source.get("title") or "Tài liệu tham khảo"
                    page = source.get("page")
                    if page is not None:
                        st.markdown(f"{index}. **{title}** — Trang **{page}**")
                    else:
                        st.markdown(f"{index}. **{title}**")
            # Theo hợp đồng API, không render khu vực nguồn nếu sources rỗng.

            request_id = result.get("request_id")
            if request_id:
                st.caption(f"Mã yêu cầu: {request_id}")

        except AskApiError as exc:
            if exc.status_code == 422:
                st.warning("Vui lòng nhập câu hỏi trước khi gửi.")
            else:
                st.error(exc.user_message)
            if exc.request_id:
                st.caption(f"Mã yêu cầu: {exc.request_id}")
        except Exception:
            # Không hiển thị traceback hoặc chi tiết kỹ thuật cho người dùng cuối.
            st.error("Đã xảy ra lỗi không mong muốn. Vui lòng thử lại sau.")

st.divider()
st.caption("InternHub · Trợ lý hỏi đáp thực tập")
