# CODEGYM_internship-assistant-frontend

Streamlit frontend for the Internship Q&A Assistant, integrating with the FastAPI backend.

## Cấu trúc thư mục
- `pages/`: Các trang phụ của Streamlit.
- `assets/`: Tài nguyên tĩnh dùng cho giao diện.

## Cài đặt & chạy local (cập nhật chi tiết ở bản khung 23/12)
1. Sao chép `.env.example` thành `.env` và điền `BACKEND_BASE_URL` trỏ về backend FastAPI.
2. Cài thư viện và khởi chạy Streamlit.

## Hợp đồng API tích hợp (`POST /ask`)

Frontend gọi API Backend thông qua biến môi trường `BACKEND_BASE_URL` (mặc định local: `http://localhost:8000`).

- **Endpoint:** `POST {BACKEND_BASE_URL}/ask`
- **Content-Type:** `application/json` (UTF-8)

### 1. Request (Frontend gửi lên)
~~~json
{
  "question": "Thực tập sinh cần làm gì khi muốn xin nghỉ phép?",
  "request_id": "optional-client-request-id"
}
~~~

### 2. Response thành công (`200 OK` — `answered`)
~~~json
{
  "status": "answered",
  "answer": "Theo sổ tay thực tập, ...",
  "sources": [
    {
      "chunk_id": "handbook-0012",
      "title": "Sổ tay thực tập",
      "page": 12,
      "score": 0.74
    }
  ],
  "request_id": "server-generated-or-client-id"
}
~~~

### 3. Response không tìm thấy thông tin (`200 OK` — `no_information`)
~~~json
{
  "status": "no_information",
  "answer": "Mình chưa tìm thấy thông tin này trong sổ tay thực tập hiện có.",
  "sources": [],
  "request_id": "server-generated-or-client-id"
}
~~~

### 4. Response lỗi (`422`, `500`, `503`) và cách hiển thị trên UI
- **`422 Unprocessable Entity`** *(câu hỏi rỗng / sai định dạng)* → Hiển thị: `"Vui lòng nhập câu hỏi trước khi gửi."`
~~~json
{
  "detail": [
    {
      "loc": ["body", "question"],
      "msg": "Question must not be empty",
      "type": "value_error"
    }
  ]
}
~~~
- **`500 Internal Server Error`** *(lỗi hệ thống)* → Hiển thị thông báo lỗi thân thiện, không làm sập trang.
~~~json
{
  "detail": {
    "code": "INTERNAL_ERROR",
    "message": "Đã xảy ra lỗi hệ thống. Vui lòng thử lại."
  },
  "request_id": "server-generated-or-client-id"
}
~~~
- **`503 Service Unavailable`** *(dịch vụ LLM tạm thời lỗi)* → Hiển thị thông báo tạm thời không khả dụng.
~~~json
{
  "detail": {
    "code": "UPSTREAM_UNAVAILABLE",
    "message": "Dịch vụ trả lời hiện tạm thời không khả dụng."
  },
  "request_id": "server-generated-or-client-id"
}
~~~

## Bảo mật
Repo Public: tuyệt đối không commit `.env`, API key hoặc dữ liệu cá nhân.