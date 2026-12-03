from app.services.helpdesk import signer


def test_sign_known_vector():
    assert signer.sign("s3cr3t", "1700000000", b'{"eventId":"evt-test"}') == (
        "v1=b6fe0bcee828595d7319e90d11636f65a007f0c7003503fd247418e5f36f8be5"
    )


def test_sign_changes_with_timestamp_and_body():
    a = signer.sign("s3cr3t", "1", b"{}")
    b = signer.sign("s3cr3t", "2", b"{}")
    c = signer.sign("s3cr3t", "1", b'{"a":1}')
    assert len({a, b, c}) == 3
