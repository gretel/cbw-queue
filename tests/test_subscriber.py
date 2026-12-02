import pytest

from subscriber import color_enabled, decode_content, drain_once, format_message, paint, publish_lines


class FakeMessage:
    def __init__(self, message_id, content):
        self.id = message_id
        self.content = content
        self.inserted_on = "2026-12-02T10:41:16+00:00"
        self.expires_on = "2026-12-09T10:41:16+00:00"
        self.dequeue_count = 1
        self.pop_receipt = f"receipt-{message_id}"


class FakeQueue:
    def __init__(self, messages):
        self._messages = list(messages)
        self.deleted = []

    def receive_messages(self, *, max_messages=None, visibility_timeout=None):
        page, self._messages = self._messages[:max_messages], self._messages[max_messages:]
        return iter(page)

    def delete_message(self, message):
        self.deleted.append(message)


def test_decodes_base64_body():
    assert decode_content("bWl0dGFnZXNzZW4h") == "mittagessen!"


def test_leaves_plain_text_alone():
    assert decode_content("plain text, not base64") == "plain text, not base64"


def test_decodes_bytes_body():
    assert decode_content(b"mittagessen!") == "mittagessen!"


def test_format_message_shows_metadata_and_decoded_body():
    text = format_message(FakeMessage("abc-123", "bWl0dGFnZXNzZW4h"), color=False)

    assert "abc-123" in text
    assert "2026-12-02T10:41:16+00:00" in text
    assert "dequeue" in text
    assert "mittagessen!" in text


def test_handles_every_visible_message_and_deletes_it():
    queue = FakeQueue([FakeMessage("1", "hello"), FakeMessage("2", "world")])
    seen = []

    handled = drain_once(queue, handle_message=lambda message: seen.append(message.content))

    assert handled == 2
    assert seen == ["hello", "world"]
    assert [m.id for m in queue.deleted] == ["1", "2"]


def test_empty_queue_handles_nothing():
    queue = FakeQueue([])

    assert drain_once(queue, handle_message=lambda _: None) == 0
    assert queue.deleted == []


def test_failing_handler_leaves_message_in_queue():
    queue = FakeQueue([FakeMessage("1", "poison")])

    def boom(_message):
        raise ValueError("handler failed")

    assert drain_once(queue, handle_message=boom) == 0
    assert queue.deleted == []


def test_continue_after_failing_handler():
    queue = FakeQueue([FakeMessage("1", "poison"), FakeMessage("2", "good")])

    def handler(message):
        if message.content == "poison":
            raise ValueError("handler failed")

    assert drain_once(queue, handle_message=handler) == 1
    assert [m.id for m in queue.deleted] == ["2"]


class FakeSender:
    def __init__(self):
        self.sent = []

    def send_message(self, content):
        self.sent.append(content)


def test_publishes_each_stdin_line():
    queue = FakeSender()

    assert publish_lines(queue, ["first\n", "second\n"]) == 2
    assert queue.sent == ["first", "second"]


def test_publish_skips_blank_lines():
    queue = FakeSender()

    assert publish_lines(queue, ["first\n", "\n", "   \n", "last\n"]) == 2
    assert queue.sent == ["first", "last"]


def test_publish_handles_empty_stdin():
    queue = FakeSender()

    assert publish_lines(queue, []) == 0
    assert queue.sent == []


class FakeStream:
    def __init__(self, tty):
        self._tty = tty

    def isatty(self):
        return self._tty


def test_no_ansi_when_color_is_off():
    text = format_message(FakeMessage("abc-123", "bWl0dGFnZXNzZW4h"), color=False)

    assert "\033[" not in text
    assert text.endswith("mittagessen!")


def test_ansi_around_metadata_and_body_when_color_is_on():
    text = format_message(FakeMessage("abc-123", "bWl0dGFnZXNzZW4h"), color=True)

    meta_line, body_line = text.split("\n")
    assert meta_line.startswith("\033[")
    assert "abc-123" in meta_line
    assert body_line.startswith("\033[")
    assert "mittagessen!" in body_line
    assert body_line.endswith("\033[0m")


def test_paint_is_a_noop_without_color():
    assert paint("text", "body", color=False) == "text"


def test_color_on_a_tty(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    assert color_enabled(FakeStream(True)) is True


def test_no_color_when_output_is_piped(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    assert color_enabled(FakeStream(False)) is False


def test_no_color_env_overrides_a_tty(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")

    assert color_enabled(FakeStream(True)) is False


def test_publish_strips_crlf_endings():
    queue = FakeSender()

    assert publish_lines(queue, ["a\r\n", "b\r\n"]) == 2
    assert queue.sent == ["a", "b"]


def test_publish_skips_line_over_the_message_size_limit():
    queue = FakeSender()

    assert publish_lines(queue, ["x" * 70000 + "\n", "fits\n"]) == 1
    assert queue.sent == ["fits"]


def test_publish_still_sends_at_the_size_limit():
    queue = FakeSender()

    assert publish_lines(queue, ["y" * 65536 + "\n"]) == 1
    assert len(queue.sent[0]) == 65536


def test_force_color_zero_disables_color(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "0")

    assert color_enabled(FakeStream(True)) is False


def test_force_color_false_disables_color(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "false")

    assert color_enabled(FakeStream(False)) is False


def test_force_color_one_enables_color_off_a_tty(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")

    assert color_enabled(FakeStream(False)) is True


def test_ctrl_c_exits_cleanly(monkeypatch, capsys):
    import subscriber

    class StubQueue:
        url = "https://example.queue.core.windows.net/demo-queue"

        def receive_messages(self, **_kwargs):
            return iter([])

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT", "example")
    monkeypatch.delenv("AZURE_STORAGE_CONNECTION_STRING", raising=False)
    monkeypatch.setattr(subscriber, "QueueClient", lambda *_a, **_k: StubQueue())
    monkeypatch.setattr(subscriber.time, "sleep", interrupt)
    monkeypatch.setattr(subscriber.sys, "argv", ["subscriber.py"])

    subscriber.main()

    assert "stopped" in capsys.readouterr().out


def test_missing_account_config_exits_with_message(monkeypatch):
    import subscriber

    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT", raising=False)
    monkeypatch.delenv("AZURE_STORAGE_CONNECTION_STRING", raising=False)
    monkeypatch.setattr(subscriber.sys, "argv", ["subscriber.py"])

    with pytest.raises(SystemExit) as excinfo:
        subscriber.main()

    assert "AZURE_STORAGE_ACCOUNT" in str(excinfo.value.code)
