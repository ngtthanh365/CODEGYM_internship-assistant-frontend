"""HTTP client for the InternHub FastAPI backend."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import requests

from config import BACKEND_BASE_URL

REQUEST_TIMEOUT_SECONDS = 20


class AskApiError(Exception):
    """Raised when POST /ask fails with a user-safe message."""

    def __init__(
        self,
        user_message: str,
        status_code: int | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code
        self.request_id = request_id


def _error_details(response: requests.Response) -> tuple[str | None, str | None]:
    """Extract safe error message and request_id from backend JSON."""
    try:
        payload = response.json()
    except ValueError:
        return None, None

    request_id = payload.get("request_id") if isinstance(payload, dict) else None
    detail = payload.get("detail") if isinstance(payload, dict) else None

    if isinstance(detail, dict):
        message = detail.get("message")
    elif isinstance(detail, str):
        message = detail
    else:
        message = None

    return message, request_id


def ask_question(question: str) -> dict[str, Any]:
    """Send a question to POST /ask and return the validated JSON object."""
    cleaned_question = question.strip()
    if not cleaned_question:
        raise AskApiError("Vui lòng nhập câu hỏi trước khi gửi.", status_code=422)

    url = f"{BACKEND_BASE_URL.rstrip('/')}/ask"
    payload = {
        "question": cleaned_question,
        "request_id": str(uuid4()),
    }

    try:
        response = requests.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.exceptions.Timeout as exc:
        raise AskApiError(
            "Backend phản hồi quá thời gian. Vui lòng thử lại."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise AskApiError(
            "Không thể kết nối đến máy chủ. Vui lòng kiểm tra Backend và thử lại."
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise AskApiError(
            "Không thể gửi câu hỏi lúc này. Vui lòng thử lại sau."
        ) from exc

    if response.status_code == 422:
        _, request_id = _error_details(response)
        raise AskApiError(
            "Vui lòng nhập câu hỏi trước khi gửi.",
            status_code=422,
            request_id=request_id,
        )

    if response.status_code == 500:
        message, request_id = _error_details(response)
        raise AskApiError(
            message or "Đã xảy ra lỗi hệ thống. Vui lòng thử lại.",
            status_code=500,
            request_id=request_id,
        )

    if response.status_code == 503:
        message, request_id = _error_details(response)
        raise AskApiError(
            message or "Dịch vụ trả lời hiện tạm thời không khả dụng.",
            status_code=503,
            request_id=request_id,
        )

    if not response.ok:
        _, request_id = _error_details(response)
        raise AskApiError(
            "Máy chủ chưa thể xử lý yêu cầu. Vui lòng thử lại sau.",
            status_code=response.status_code,
            request_id=request_id,
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise AskApiError("Dữ liệu trả về không hợp lệ. Vui lòng thử lại.") from exc

    if not isinstance(data, dict):
        raise AskApiError("Dữ liệu trả về không hợp lệ. Vui lòng thử lại.")

    status = data.get("status")
    if status not in {"answered", "no_information"}:
        raise AskApiError("Máy chủ trả về trạng thái không hợp lệ.")

    if not isinstance(data.get("answer"), str):
        raise AskApiError("Máy chủ chưa trả về câu trả lời hợp lệ.")

    sources = data.get("sources", [])
    if sources is None:
        data["sources"] = []
    elif not isinstance(sources, list):
        raise AskApiError("Danh sách nguồn trả về không hợp lệ.")

    return data
