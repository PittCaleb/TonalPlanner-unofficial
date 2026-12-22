import pytest

from tonalweb import cli


@pytest.mark.parametrize("arguments, logged", [([], True), (["--no-access-log"], False)])
def test_request_log_can_be_turned_off(monkeypatch, arguments, logged):
    used = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **options: used.update(options))
    monkeypatch.setattr("sys.argv", ["tonalweb", *arguments])
    cli.main()
    assert used["access_log"] is logged
