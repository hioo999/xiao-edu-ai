"""Generated audio must land with a playable extension, not a vendor URL quirk."""

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from apps.api.app.media import storage
from apps.api.app.media.files import MEDIA_TYPES
from apps.api.app.media.storage import GeneratedAssetStore, TencentCosAssetStore

MP3_BYTES = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 24


@pytest.fixture
def vendor():
    state = {"content_type": "audio/mpeg", "body": MP3_BYTES}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", state["content_type"])
            self.send_header("Content-Length", str(len(state["body"])))
            self.end_headers()
            self.wfile.write(state["body"])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield state, server.server_address[1]
    finally:
        server.shutdown()


def persist(tmp_path: Path, url: str) -> tuple[str, Path]:
    store = GeneratedAssetStore(tmp_path, "http://testserver")
    result = store.persist("job-music-1", url)
    files = list(tmp_path.glob("job-music-1.*"))
    assert len(files) == 1
    return result, files[0]


def test_signed_music_url_without_suffix_is_stored_as_mp3(tmp_path, vendor) -> None:
    _, port = vendor

    result, file = persist(tmp_path, f"http://127.0.0.1:{port}/audio/download?id=signed")

    assert file.suffix == ".mp3"
    assert result.endswith("/generated-assets/job-music-1.mp3")
    assert file.read_bytes() == MP3_BYTES
    assert MEDIA_TYPES[file.suffix] == "audio/mpeg"


def test_bin_url_suffix_is_replaced_by_content_type(tmp_path, vendor) -> None:
    _, port = vendor

    _, file = persist(tmp_path, f"http://127.0.0.1:{port}/audio/song.bin")

    assert file.suffix == ".mp3"


def test_octet_stream_falls_back_to_audio_magic_bytes(tmp_path, vendor) -> None:
    state, port = vendor
    state["content_type"] = "application/octet-stream"

    _, file = persist(tmp_path, f"http://127.0.0.1:{port}/audio/download")

    assert file.suffix == ".mp3"
    assert MEDIA_TYPES[file.suffix] == "audio/mpeg"


def test_real_mp3_suffix_survives_a_wrong_content_type(tmp_path, vendor) -> None:
    state, port = vendor
    state["content_type"] = "application/octet-stream"

    _, file = persist(tmp_path, f"http://127.0.0.1:{port}/audio/song.mp3")

    assert file.suffix == ".mp3"


def test_wav_content_type_is_honoured(tmp_path, vendor) -> None:
    state, port = vendor
    state["content_type"] = "audio/wav"

    _, file = persist(tmp_path, f"http://127.0.0.1:{port}/audio/download")

    assert file.suffix == ".wav"
    assert MEDIA_TYPES[file.suffix] == "audio/wav"


def test_data_uri_audio_keeps_a_playable_suffix(tmp_path) -> None:
    encoded = base64.b64encode(MP3_BYTES).decode()

    _, file = persist(tmp_path, f"data:audio/mpeg;base64,{encoded}")

    assert file.suffix == ".mp3"
    assert file.read_bytes() == MP3_BYTES


def test_cos_download_uses_the_same_suffix_rules(vendor) -> None:
    _, port = vendor

    _, suffix, content_type = TencentCosAssetStore._download(f"http://127.0.0.1:{port}/audio/download")

    assert suffix == ".mp3"
    assert content_type == "audio/mpeg"
    assert MEDIA_TYPES[suffix] == "audio/mpeg"


def test_every_suffix_we_may_emit_is_servable_by_the_file_router() -> None:
    emitted = set(storage.CONTENT_TYPE_SUFFIXES.values()) | set(storage.MEDIA_SUFFIXES) | {".bin"}

    assert emitted <= set(MEDIA_TYPES)
