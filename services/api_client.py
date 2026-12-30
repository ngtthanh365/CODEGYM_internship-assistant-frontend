
"""HTTP client for the InternHub FastAPI backend."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import requests

from config import BACKEND_BASE_URL

REQUEST_TIMEOUT_SECONDS = 60


class AskApiError(Exception):
    """Raised when a backend API request fails."""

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


def _error_details(
    response: requests.Response,
) -> tuple[str | None, str | None, str | None]:
    """Extract message, request_id and error code from backend JSON."""

    try:
        payload = response.json()
    except ValueError:
        return None, None, None

    if not isinstance(payload, dict):
        return None, None, None

    request_id = payload.get("request_id")
    detail = payload.get("detail")

    if isinstance(detail, dict):
        message = detail.get("message")
        code = detail.get("code")

    elif isinstance(detail, list):
        messages = [
            str(item.get("msg", ""))
            for item in detail
            if isinstance(item, dict)
        ]
        message = "; ".join(filter(None, messages))
        code = None

    elif isinstance(detail, str):
        message = detail
        code = None

    else:
        message = None
        code = None

    return message, request_id, code


def _post(url: str, payload: dict[str, Any]) -> requests.Response:
    """Send a POST request with common connection handling."""

    try:
        return requests.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

    except requests.exceptions.Timeout as exc:
        raise AskApiError(
            "Máy chủ phản hồi quá thời gian. Vui lòng thử lại."
        ) from exc

    except requests.exceptions.ConnectionError as exc:
        raise AskApiError(
            "Không thể kết nối đến máy chủ. Vui lòng thử lại."
        ) from exc

    except requests.exceptions.RequestException as exc:
        raise AskApiError(
            "Không thể gửi yêu cầu lúc này. Vui lòng thử lại."
        ) from exc


def ask_question(question: str) -> dict[str, Any]:
    """Send a question to POST /ask."""

    cleaned_question = question.strip()

    if not cleaned_question:
        raise AskApiError("Vui lòng nhập câu hỏi trước khi gửi.")

    if len(cleaned_question) > 2000:
        raise AskApiError("Câu hỏi không được vượt quá 2000 ký tự.")

    url = f"{BACKEND_BASE_URL.rstrip('/')}/ask"

    # Generate a new UUID for every question.
    payload = {
        "question": cleaned_question,
        "request_id": str(uuid4()),
    }

    response = _post(url, payload)

    if not response.ok:
        message, request_id, _ = _error_details(response)

        raise AskApiError(
            message or "Máy chủ chưa thể xử lý câu hỏi. Vui lòng thử lại.",
            status_code=response.status_code,
            request_id=request_id,
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise AskApiError(
            "Dữ liệu trả về từ máy chủ không hợp lệ."
        ) from exc

    if not isinstance(data, dict):
        raise AskApiError("Dữ liệu trả về không hợp lệ.")

    required_fields = {
        "status",
        "answer",
        "sources",
        "request_id",
    }

    if not required_fields.issubset(data):
        raise AskApiError("Máy chủ trả về dữ liệu không đầy đủ.")

    if data.get("status") not in {"answered", "no_information"}:
        raise AskApiError("Trạng thái câu trả lời không hợp lệ.")

    if not isinstance(data.get("answer"), str):
        raise AskApiError("Nội dung câu trả lời không hợp lệ.")

    if not isinstance(data.get("request_id"), str) or not data["request_id"]:
        raise AskApiError("Request ID trả về không hợp lệ.")

    sources = data.get("sources")

    if not isinstance(sources, list):
        raise AskApiError("Danh sách nguồn tham khảo không hợp lệ.")

    for source in sources:
        if not isinstance(source, dict):
            raise AskApiError("Thông tin nguồn tham khảo không hợp lệ.")

    # no_information is a valid response, not an API error.
    # The UI will display answer and hide the sources section.

    return data


def submit_feedback(
    request_id: str,
    rating: str,
) -> dict[str, Any]:
    """Submit feedback to POST /feedback."""

    if not request_id:
        raise AskApiError("Không tìm thấy mã câu trả lời để đánh giá.")

    if rating not in {"helpful", "not_helpful"}:
        raise AskApiError("Giá trị đánh giá không hợp lệ.")

    url = f"{BACKEND_BASE_URL.rstrip('/')}/feedback"

    payload = {
        "request_id": request_id,
        "rating": rating,
    }

    response = _post(url, payload)

    # 409 means this answer has already been rated.
    # Treat it as a successful feedback state.
    if response.status_code == 409:
        return {
            "status": "already_rated",
            "request_id": request_id,
        }

    if response.status_code == 200:
        try:
            data = response.json()
        except ValueError as exc:
            raise AskApiError(
                "Dữ liệu xác nhận đánh giá không hợp lệ.",
                status_code=200,
            ) from exc

        if not isinstance(data, dict) or data.get("status") != "saved":
            raise AskApiError(
                "Máy chủ chưa xác nhận lưu đánh giá.",
                status_code=200,
            )

        return data

    message, error_request_id, _ = _error_details(response)

    if response.status_code == 404:
        raise AskApiError(
            message or "Không tìm thấy câu trả lời cần đánh giá.",
            status_code=404,
            request_id=error_request_id,
        )

    if response.status_code == 422:
        raise AskApiError(
            message or "Dữ liệu đánh giá không hợp lệ.",
            status_code=422,
            request_id=error_request_id,
        )

    if response.status_code == 503:
        raise AskApiError(
            message or "Dịch vụ đánh giá hiện tạm thời không khả dụng.",
            status_code=503,
            request_id=error_request_id,
        )

    raise AskApiError(
        message or "Không thể lưu đánh giá. Vui lòng thử lại.",
        status_code=response.status_code,
        request_id=error_request_id,
    )


def get_stats() -> dict[str, Any]:
    """Fetch usage statistics from GET /stats."""

    url = f"{BACKEND_BASE_URL.rstrip('/')}/stats"

    try:
        response = requests.get(
            url,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

    except requests.exceptions.Timeout as exc:
        raise AskApiError(
            "Máy chủ thống kê phản hồi quá thời gian."
        ) from exc

    except requests.exceptions.ConnectionError as exc:
        raise AskApiError(
            "Không thể kết nối đến máy chủ thống kê."
        ) from exc

    except requests.exceptions.RequestException as exc:
        raise AskApiError(
            "Không thể tải dữ liệu thống kê."
        ) from exc

    if not response.ok:
        message, request_id, _ = _error_details(response)

        raise AskApiError(
            message or "Không thể tải dữ liệu thống kê.",
            status_code=response.status_code,
            request_id=request_id,
        )

    try:
        stats = response.json()
    except ValueError as exc:
        raise AskApiError(
            "Dữ liệu thống kê trả về không hợp lệ."
        ) from exc

    if not isinstance(stats, dict):
        raise AskApiError("Dữ liệu thống kê không đúng định dạng.")

    # Safe defaults for empty statistics.
    numeric_fields = [
        "total_questions",
        "answered_count",
        "no_information_count",
        "rated_count",
        "helpful_count",
        "not_helpful_count",
        "helpful_rate",
    ]

    for field in numeric_fields:
        value = stats.get(field, 0)

        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
        ):
            raise AskApiError(
                f"Dữ liệu thống kê '{field}' không hợp lệ."
            )

        stats[field] = value

    list_fields = [
        "questions_by_day",
        "not_helpful_questions",
        "unanswered_questions",
    ]

    for field in list_fields:
        value = stats.get(field, [])

        if value is None:
            value = []

        if not isinstance(value, list):
            raise AskApiError(
                f"Dữ liệu thống kê '{field}' không hợp lệ."
            )

        stats[field] = value

    return stats
