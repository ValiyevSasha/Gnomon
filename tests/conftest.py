import pytest

import server


@pytest.fixture(autouse=True)
def isolated_uploads(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(server, "UPLOAD_DIR", tmp_path_factory.mktemp("uploads"))
