"""Bedrock extractor: verify request shaping + response parsing with a fake
boto3 client. No AWS and no boto3 install required."""
import asyncio
import io
import json

from PIL import Image

from app.extraction import BedrockExtractor
from app.verification import GOVERNMENT_WARNING_TEXT


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buf, format="PNG")
    return buf.getvalue()


class _FakeBody:
    def __init__(self, payload): self._payload = payload
    def read(self): return json.dumps(self._payload).encode()


class _FakeBedrock:
    def __init__(self, text): self.text = text; self.calls = []
    def invoke_model(self, modelId, body):
        self.calls.append((modelId, json.loads(body)))
        return {"body": _FakeBody({"content": [{"type": "text", "text": self.text}]})}


def test_bedrock_parses_response_and_sends_image():
    model_json = json.dumps({
        "brand_name": "OLD TOM DISTILLERY", "class_type": "Kentucky Straight Bourbon Whiskey",
        "alcohol_content": "45% Alc./Vol. (90 Proof)", "net_contents": "750 mL",
        "government_warning": GOVERNMENT_WARNING_TEXT, "legible": True, "notes": None,
    })
    ext = BedrockExtractor.__new__(BedrockExtractor)   # skip __init__/boto3
    ext._client = _FakeBedrock(model_json)

    result = asyncio.run(ext.extract(_png_bytes(), "image/png"))
    assert result.brand_name == "OLD TOM DISTILLERY"
    assert result.legible is True
    # The image block was actually included in the Bedrock request body.
    _, sent = ext._client.calls[0]
    assert sent["anthropic_version"] == "bedrock-2023-05-31"
    assert sent["messages"][0]["content"][0]["type"] == "image"


def test_bedrock_handles_code_fenced_json():
    fenced = "```json\n{\"brand_name\": \"X\", \"legible\": true}\n```"
    ext = BedrockExtractor.__new__(BedrockExtractor)
    ext._client = _FakeBedrock(fenced)
    result = asyncio.run(ext.extract(_png_bytes(), "image/png"))
    assert result.brand_name == "X"
