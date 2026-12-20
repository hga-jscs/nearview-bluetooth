import hashlib
import json
from unittest.mock import MagicMock

import pytest

from 实验.核对结果 import ASSETS, V, validate_assets
from 实验.复现检查 import check_compression
from 电脑端 import 安装视觉


def test_release_materials():
    assert set(validate_assets()) == {p.name for p in ASSETS.iterdir() if p.is_file()}
    check_compression()
    frozen = json.loads((V / "固定配置.json").read_text("utf8"))
    assert [sha for _, _, sha in 安装视觉.WEIGHTS] == [frozen["weights"], frozen["projection"]]


@pytest.mark.parametrize("resume", [True, False])
def test_download_resume_or_restart(tmp_path, monkeypatch, resume):
    path = tmp_path / "model.gguf"
    part = tmp_path / "model.gguf.part"
    part.write_bytes(b"123")
    digest = hashlib.sha256(b"123456").hexdigest()
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 206 if resume else 200
    response.headers = {"Content-Range": "bytes 3-5/6"}
    response.iter_content.return_value = [b"456"] if resume else [b"123456"]
    get = MagicMock(return_value=response)
    monkeypatch.setattr(安装视觉.requests, "get", get)
    for _ in range(2):
        安装视觉.download("https://example.org/model", path, 6, digest)
    assert get.call_count == 1 and get.call_args.kwargs["headers"]["Range"] == "bytes=3-"
    assert path.read_bytes() == b"123456" and not part.exists()


def test_existing_and_corrupt_files_are_not_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(安装视觉.requests, "get", lambda *a, **kw: pytest.fail("不应联网"))
    for suffix in ("", ".part"):
        path = tmp_path / ("one" if not suffix else "two")
        original = path.with_name(path.name + suffix)
        original.write_bytes(b"other")
        with pytest.raises(ValueError, match="固定版本"):
            安装视觉.download("https://example.org/model", path, 5, hashlib.sha256(b"valid").hexdigest())
        assert original.read_bytes() == b"other" and path.exists() == (not suffix)
