"""Exercise the Streamlit UI through the real API client, with HTTP mocked."""

from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import pytest
from streamlit.testing.v1 import AppTest

from services import api_client


APP = Path(__file__).resolve().parents[1] / "app.py"
BASE = "http://127.0.0.1:1"
ANSWER = {
    "request_id": "mock-id",
    "status": "answered",
    "answer": "Nội dung mẫu <b>an toàn</b>",
    "sources": [{"title": "Ví dụ A & B", "page": 4}, {"title": "Ví dụ C"}],
}


def response(data, status=200):
    result = Mock(ok=status < 400, status_code=status)
    result.json.return_value = data
    return result


@pytest.fixture
def post(monkeypatch):
    monkeypatch.setattr(api_client, "BACKEND_BASE_URL", BASE)
    mock = Mock(return_value=response(ANSWER))
    monkeypatch.setattr(api_client.requests, "post", mock)
    monkeypatch.setattr(api_client.requests, "get", Mock(side_effect=AssertionError))
    return mock


@pytest.fixture
def app(post):
    ui = AppTest.from_file(str(APP)).run()
    assert not ui.exception
    return ui


def submit(app, question):
    app.text_area[0].input(question)
    next(button for button in app.button if button.key.startswith("FormSubmitter")).click()
    app.run()
    assert not app.exception


def markup(app):
    return "\n".join(element.value for element in app.get("html"))


def vote_button(app, rating, index=0):
    turn_id = app.session_state["turns"][index]["id"]
    return app.button(key=f"feedback_{rating}_{turn_id}")


@pytest.mark.parametrize("index", range(5))
def test_suggestion_sends_full_question_once(app, post, index):
    button = app.button(key=f"sample_question_{index}")
    question = button.help
    assert question.endswith("?")
    button.click().run()
    app.run()
    assert not app.exception
    post.assert_called_once()
    assert post.call_args.args == (BASE + "/ask",)
    payload = post.call_args.kwargs["json"]
    assert payload["question"] == question
    assert UUID(payload["request_id"]).version == 4
    assert question in markup(app)


@pytest.mark.parametrize("rating,status", [("helpful", 200), ("not_helpful", 409)])
def test_rating_keeps_result_and_prevents_replays(app, post, rating, status):
    post.side_effect = [response(ANSWER), response({"status": "saved"}, status)]
    app.button(key="sample_question_0").click().run()
    vote_button(app, rating).click().run()
    app.run()
    assert not app.exception
    assert [call.args[0] for call in post.call_args_list] == [BASE + "/ask", BASE + "/feedback"]
    assert post.call_args.kwargs["json"] == {"request_id": "mock-id", "rating": rating}
    assert vote_button(app, "helpful").disabled
    assert vote_button(app, "not_helpful").disabled
    expected = rating if status == 200 else "already_rated"
    assert app.session_state["turns"][0]["rating"] == expected
    content = markup(app)
    assert "Nội dung mẫu &lt;b&gt;an toàn&lt;/b&gt;" in content
    assert "Ví dụ A &amp; B" in content and "Trang 4" in content and "Ví dụ C" in content
    assert "Mã yêu cầu:" not in content and "mock-id" not in content
    assert app.session_state["turns"][0]["request_id"] == "mock-id"
    app.button(key="new_question_button").click().run()
    assert "source-list" not in markup(app)
    assert len(post.call_args_list) == 2


def test_two_rating_clicks_in_one_rerun_send_only_one_feedback(app, post):
    post.side_effect = [response(ANSWER), response({"status": "saved"})]
    submit(app, "Câu hỏi mẫu")
    vote_button(app, "helpful").click()
    vote_button(app, "not_helpful").click()
    app.run()
    assert not app.exception
    assert [c.args[0] for c in post.call_args_list] == [BASE + "/ask", BASE + "/feedback"]
    assert "Ví dụ C" in markup(app)


def test_feedback_failure_allows_explicit_retry(app, post):
    post.side_effect = [
        response(ANSWER),
        response({"detail": "Thử lại sau."}, 503),
        response({"status": "saved"}),
    ]
    submit(app, "Câu hỏi mẫu")
    vote_button(app, "helpful").click().run()
    assert app.error[0].value == "Thử lại sau."
    assert "Ví dụ C" in markup(app)
    vote_button(app, "helpful").click().run()
    assert not app.error and not app.exception
    assert [c.args[0] for c in post.call_args_list] == [
        BASE + "/ask", BASE + "/feedback", BASE + "/feedback",
    ]


def test_no_information_hides_sources(app, post):
    post.return_value = response(dict(ANSWER, status="no_information", answer="Chưa có dữ liệu."))
    submit(app, "Chủ đề mẫu")
    assert "Chưa có dữ liệu." in markup(app)
    assert "source-list" not in markup(app)
    assert not app.error


def test_api_error_and_retry(app, post):
    post.side_effect = [
        response({"detail": "Dịch vụ bận.", "request_id": "error-id"}, 503),
        response(ANSWER),
    ]
    submit(app, "  Câu hỏi mẫu  ")
    assert app.error[0].value == "Dịch vụ bận."
    assert "error-id" in app.caption[0].value
    assert app.text_area[0].value == "Câu hỏi mẫu"
    submit(app, "Câu hỏi mẫu")
    assert len(app.error) == 1  # The original failure stays in the history.
    assert app.session_state["turns"][-1]["error"] is None
    assert "source-list" in markup(app)
    assert post.call_count == 2


def test_input_limits(app, post):
    assert app.text_area[0].max_chars == 2000
    submit(app, "   ")
    assert app.error
    with pytest.raises(api_client.AskApiError, match="2000"):
        api_client.ask_question("a" * 2001)
    post.assert_not_called()
    submit(app, "a" * 2000)
    post.assert_called_once()
    assert len(post.call_args.kwargs["json"]["question"]) == 2000


def test_three_turns_and_rating_old_answer(app, post):
    post.side_effect = [
        response(dict(ANSWER, request_id="first")),
        response(dict(ANSWER, request_id="second", status="no_information", answer="Không rõ.")),
        response({"detail": "Tạm gián đoạn", "request_id": "third"}, 503),
        response({"status": "saved"}),
        response({}, 409),
    ]
    questions = ["Câu thứ nhất", "Câu thứ hai", "Câu thứ ba"]
    for question in questions:
        submit(app, question)
    turns = app.session_state["turns"]
    ids = [turn["id"] for turn in turns]
    assert len(set(ids)) == 3
    assert [turn["question"] for turn in turns] == questions
    assert [turn["status"] for turn in turns] == ["answered", "no_information", "error"]
    assert [turn["request_id"] for turn in turns] == ["first", "second", "third"]
    assert markup(app).count("source-list") == 1
    assert not any(b.key.startswith("sample_question_") for b in app.button)
    for call, question in zip(post.call_args_list, questions):
        assert call.args == (BASE + "/ask",)
        assert set(call.kwargs["json"]) == {"question", "request_id"}
        assert call.kwargs["json"]["question"] == question

    vote_button(app, "not_helpful", 0).click().run()
    assert not vote_button(app, "helpful", 1).disabled
    vote_button(app, "helpful", 1).click().run()
    app.run()
    assert not app.exception
    assert [turn["id"] for turn in app.session_state["turns"]] == ids
    assert [turn["rating"] for turn in app.session_state["turns"]] == [
        "not_helpful", "already_rated", None,
    ]
    assert post.call_count == 5
    assert [c.args[0] for c in post.call_args_list[3:]] == [BASE + "/feedback"] * 2
    assert [c.kwargs["json"] for c in post.call_args_list[3:]] == [
        {"request_id": "first", "rating": "not_helpful"},
        {"request_id": "second", "rating": "helpful"},
    ]
    assert "Đã ghi nhận, cảm ơn bạn!" in markup(app)
    assert "Không rõ." in markup(app)
    assert app.error[0].value == "Tạm gián đoạn"


@pytest.mark.parametrize("blank", ["", "   \n  "])
def test_blank_preserves_two_answers_and_reset(app, post, blank):
    post.side_effect = [response(ANSWER), response(dict(ANSWER, request_id="second"))]
    submit(app, "Một")
    submit(app, "Hai")
    submit(app, blank)
    assert app.error[0].value == "Vui lòng nhập câu hỏi trước khi gửi."
    assert [t["question"] for t in app.session_state["turns"]] == ["Một", "Hai"]
    assert markup(app).count("source-list") == 2
    assert "welcome-copy" not in markup(app)
    app.button(key="new_question_button").click().run()
    assert not app.error and not app.exception
    assert app.session_state["turns"] == []
    assert app.text_area[0].value == ""
    assert "welcome-copy" in markup(app)
    assert post.call_count == 2


def test_feedback_network_error_is_not_a_vote(app, post):
    post.side_effect = [response(ANSWER), api_client.requests.exceptions.Timeout()]
    submit(app, "Câu hỏi mẫu")
    vote_button(app, "helpful").click().run()
    turn = app.session_state["turns"][0]
    assert turn["rating"] is None and turn["feedback_error"]
    assert not vote_button(app, "helpful").disabled
    assert "Đã ghi nhận" not in markup(app)
    assert post.call_count == 2


@pytest.mark.parametrize("rating", ["helpful", "not_helpful"])
def test_feedback_confirmation_replaces_prompt_and_animates_once(app, post, rating):
    post.side_effect = [response(ANSWER), response({"status": "saved"})]
    submit(app, "Câu hỏi mẫu")
    assert "no-info-label" not in markup(app)
    assert any(m.value == "Bạn thấy hữu ích?" for m in app.markdown)
    vote_button(app, rating).click().run()
    assert "feedback-confirm is-new" in markup(app)
    assert not any(m.value == "Bạn thấy hữu ích?" for m in app.markdown)
    assert markup(app).count("Đã ghi nhận, cảm ơn bạn!") == 1
    app.run()
    assert "feedback-confirm is-new" not in markup(app)
    assert markup(app).count("Đã ghi nhận, cảm ơn bạn!") == 1
    assert app.session_state["turns"][0]["rating"] == rating
    assert vote_button(app, "helpful").disabled and vote_button(app, "not_helpful").disabled
    assert [c.args[0] for c in post.call_args_list] == [BASE + "/ask", BASE + "/feedback"]


def test_no_information_label_and_existing_vote(app, post):
    result = dict(ANSWER, status="no_information", answer="Nội dung từ API.", sources=[])
    post.side_effect = [response(result), response({}, 409)]
    submit(app, "Chủ đề mẫu")
    assert 'class="no-info-label">Không tìm thấy thông tin' in markup(app)
    assert result["answer"] in markup(app) and "source-list" not in markup(app)
    vote_button(app, "helpful").click().run()
    assert "Câu trả lời này đã được đánh giá." in markup(app)
    assert "feedback-confirm" not in markup(app)
    assert post.call_count == 2
