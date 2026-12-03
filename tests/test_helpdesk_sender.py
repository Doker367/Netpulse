from app.services.helpdesk import sender, signer


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class FakeClient:
    def __init__(self, status_code=202):
        self.status_code = status_code
        self.calls = []
        self.closed = False

    def post(self, url, content, headers):
        self.calls.append({"url": url, "content": content, "headers": headers})
        return FakeResponse(self.status_code)

    def close(self):
        self.closed = True


def _sender(client, url="https://helpdesk.example.com/api/events"):
    return sender.HttpSender(
        url,
        "s3cr3t",
        "v1",
        client_factory=lambda timeout: client,
    )


def test_send_sets_contract_headers():
    client = FakeClient(202)
    result = _sender(client).send({"eventId": "evt-1"}, b'{"eventId":"evt-1"}')
    call = client.calls[0]
    headers = call["headers"]
    assert result.ok is True
    assert call["url"].endswith("/api/events")
    assert headers["X-NetPulse-Event-Id"] == "evt-1"
    assert headers["Idempotency-Key"] == "evt-1"
    assert headers["X-NetPulse-Key-Id"] == "v1"
    assert headers["X-NetPulse-Signature"] == signer.sign(
        "s3cr3t", headers["X-NetPulse-Timestamp"], b'{"eventId":"evt-1"}'
    )
    assert client.closed is True


def test_send_503_is_retryable():
    result = _sender(FakeClient(503)).send({"eventId": "evt-1"}, b"{}")
    assert result.ok is False
    assert result.retryable is True


def test_send_422_is_not_retryable():
    result = _sender(FakeClient(422)).send({"eventId": "evt-1"}, b"{}")
    assert result.ok is False
    assert result.retryable is False


def test_send_rejects_plain_http_remote():
    client = FakeClient()
    result = _sender(client, "http://helpdesk.example.com/api").send({"eventId": "x"}, b"{}")
    assert result.ok is False
    assert result.retryable is False
    assert client.calls == []
