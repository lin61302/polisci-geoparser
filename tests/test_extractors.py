import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from polisci_geoparser.extractors import CliffExtractor, ExtractionError, GeminiExtractor, post


def gemini_response(locations, finish="STOP"):
    return {
        "candidates": [
            {
                "finishReason": finish,
                "content": {"parts": [{"text": json.dumps({"locations": locations})}]},
            }
        ],
        "usageMetadata": {"totalTokenCount": 42},
        "modelVersion": "test-model",
    }


def test_gemini_protocol_and_key_not_in_metadata():
    calls = []

    def transport(url, body, headers, timeout):
        calls.append((url, json.loads(body), headers))
        return gemini_response([{"text": "Sindh", "country_iso3": "PAK", "level": 1}])

    result = GeminiExtractor(
        api_key="test-key", model="model-under-test", transport=transport
    ).extract("Sindh and Sindh.")
    assert len(result.mentions) == 2
    assert calls[0][2]["x-goog-api-key"] == "test-key"
    assert "test-key" not in calls[0][0]
    assert "responseJsonSchema" in calls[0][1]["generationConfig"]
    assert "test-key" not in json.dumps(result.metadata)
    assert result.metadata["usage"]["totalTokenCount"] == 42


@pytest.mark.parametrize(
    "response",
    [
        gemini_response([], "MAX_TOKENS"),
        {},
        gemini_response([{"text": "Sindh", "country_iso3": "Pakistan", "level": 1}]),
        gemini_response([{"text": "Sindh", "country_iso3": "PAK", "level": True}]),
    ],
)
def test_gemini_rejects_partial_or_bad_output(response):
    with pytest.raises(ExtractionError):
        GeminiExtractor(api_key="test-key", model="test", transport=lambda *a: response).extract(
            "Sindh"
        )


def test_cliff_mentions_not_focus_and_utf16():
    text = "🌊 Floods in Sindh."
    start = text.index("Sindh")
    offset = len(text[:start].encode("utf-16-le")) // 2
    response = {
        "status": "ok",
        "version": "2.6.1",
        "results": {
            "places": {
                "focus": {"countries": [{"name": "Pakistan"}]},
                "mentions": [
                    {
                        "source": {"string": "Sindh", "charIndex": offset},
                        "countryCode": "PK",
                        "featureCode": "ADM1",
                        "id": 1164807,
                    }
                ],
            }
        },
    }
    captured = []

    def transport(url, body, headers, timeout):
        captured.append(body.decode())
        return response

    result = CliffExtractor(transport=transport).extract(text)
    assert len(result.mentions) == 1
    assert result.mentions[0].start == start
    assert result.mentions[0].country_iso3 == "PAK"
    assert "replaceAllDemonyms=false" in captured[0]


def test_cliff_error_is_explicit():
    with pytest.raises(ExtractionError):
        CliffExtractor(transport=lambda *a: {"status": "error"}).extract("Sindh")


def test_http_post_contract_and_redirect_rejection():
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            captured.append(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/destination")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        assert post(url, b"q=Sindh", {"Content-Type": "application/x-www-form-urlencoded"}) == {
            "status": "ok"
        }
        with pytest.raises(ExtractionError, match="redirect"):
            post(url + "/redirect", b"secret body", {"x-goog-api-key": "fake"})
        assert len(captured) == 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
