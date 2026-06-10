"""Label field extraction from images.

Two backends:
- ClaudeExtractor: Claude vision API, structured JSON output. Default.
- MockExtractor: reads ground-truth fields embedded as PNG metadata by
  scripts/generate_test_labels.py. Used by the test suite and demo mode so
  the full pipeline runs with no API key and no network.
"""
import asyncio
import base64
import io
import json
import logging
import re
from typing import Protocol

from PIL import Image

from . import config
from .models import ExtractedLabel

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are reading an alcohol beverage label image for a TTB compliance check.

Extract these fields exactly as printed on the label (do not correct or normalize anything — transcribe verbatim, preserving capitalization and punctuation):

- brand_name: the brand name
- class_type: the class/type designation (e.g. "Kentucky Straight Bourbon Whiskey", "India Pale Ale")
- alcohol_content: the alcohol content statement (e.g. "45% Alc./Vol. (90 Proof)")
- net_contents: the net contents (e.g. "750 mL")
- government_warning: the full government health warning statement, transcribed word-for-word with original capitalization. If the words "GOVERNMENT WARNING" appear in all capital letters, transcribe them in all capital letters.
- legible: false if the image is too blurry, angled, or glared to read reliably; true otherwise
- notes: any observation an agent should know (glare, partial occlusion, unusual placement), or null

If a field is not present on the label, use null.
The image may be photographed at an angle or have glare — do your best to read it anyway, and lower no standards on transcription accuracy.

Respond with ONLY a JSON object with keys: brand_name, class_type, alcohol_content, net_contents, government_warning, legible, notes."""


class Extractor(Protocol):
    async def extract(self, image_bytes: bytes, media_type: str) -> ExtractedLabel: ...


class ExtractionError(Exception):
    """Raised when extraction fails for a user-reportable reason."""


def preprocess_image(image_bytes: bytes) -> tuple[bytes, str]:
    """Validate and downscale the image; return (jpeg_bytes, media_type).

    Downscaling large photos keeps the vision call fast — latency is a hard
    requirement (the previous vendor's 30-40s pilot failed on this).
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception as exc:
        raise ExtractionError("That file doesn't appear to be a readable image.") from exc

    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    longest = max(img.size)
    if longest > config.MAX_IMAGE_DIMENSION:
        scale = config.MAX_IMAGE_DIMENSION / longest
        img = img.resize((round(img.width * scale), round(img.height * scale)),
                         Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90)
    return out.getvalue(), "image/jpeg"


def _parse_model_json(text: str) -> dict:
    """Parse the model's JSON, tolerating code fences."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


class ClaudeExtractor:
    def __init__(self) -> None:
        import anthropic
        if not config.ANTHROPIC_API_KEY:
            raise ExtractionError(
                "Server is missing its ANTHROPIC_API_KEY. "
                "Set it in the environment and restart.")
        self._client = anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)

    async def extract(self, image_bytes: bytes, media_type: str) -> ExtractedLabel:
        jpeg, mt = preprocess_image(image_bytes)
        try:
            message = await asyncio.wait_for(
                self._client.messages.create(
                    model=config.CLAUDE_MODEL,
                    max_tokens=1024,
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "image",
                             "source": {"type": "base64", "media_type": mt,
                                        "data": base64.b64encode(jpeg).decode()}},
                            {"type": "text", "text": EXTRACTION_PROMPT},
                        ],
                    }],
                ),
                timeout=config.EXTRACTION_TIMEOUT,
            )
        except asyncio.TimeoutError as exc:
            raise ExtractionError(
                "Reading the label took too long. Please try again.") from exc
        except Exception as exc:  # anthropic.APIError etc.
            logger.exception("Claude extraction failed")
            raise ExtractionError(
                "The AI reading service is temporarily unavailable. Please try again.") from exc

        raw = "".join(b.text for b in message.content if b.type == "text")
        try:
            data = _parse_model_json(raw)
            return ExtractedLabel(**data)
        except Exception as exc:
            logger.error("Unparseable model output: %r", raw)
            raise ExtractionError(
                "Could not interpret the AI's reading of the label. Please retry.") from exc


class BedrockExtractor:
    """Claude via AWS Bedrock — keeps inference inside the authorization boundary
    (e.g. AWS GovCloud), so no commercial-cloud egress is required. Selected with
    EXTRACTOR=bedrock. boto3 is imported lazily so it isn't a hard dependency."""

    def __init__(self) -> None:
        try:
            import boto3  # lazy: only needed for the Bedrock backend
        except ImportError as exc:
            raise ExtractionError(
                "Bedrock backend selected but boto3 is not installed "
                "(pip install -r requirements-cloud.txt).") from exc
        self._client = boto3.client("bedrock-runtime", region_name=config.AWS_REGION)

    async def extract(self, image_bytes: bytes, media_type: str) -> ExtractedLabel:
        jpeg, mt = preprocess_image(image_bytes)
        body = json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1024,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image",
                     "source": {"type": "base64", "media_type": mt,
                                "data": base64.b64encode(jpeg).decode()}},
                    {"type": "text", "text": EXTRACTION_PROMPT},
                ],
            }],
        })
        try:
            resp = await asyncio.wait_for(
                asyncio.to_thread(self._client.invoke_model,
                                  modelId=config.BEDROCK_MODEL_ID, body=body),
                timeout=config.EXTRACTION_TIMEOUT,
            )
        except asyncio.TimeoutError as exc:
            raise ExtractionError("Reading the label took too long. Please try again.") from exc
        except Exception as exc:
            logger.exception("Bedrock extraction failed")
            raise ExtractionError(
                "The AI reading service is temporarily unavailable. Please try again.") from exc

        try:
            payload = json.loads(resp["body"].read())
            raw = "".join(b.get("text", "") for b in payload.get("content", []))
            return ExtractedLabel(**_parse_model_json(raw))
        except Exception as exc:
            logger.error("Unparseable Bedrock output")
            raise ExtractionError(
                "Could not interpret the AI's reading of the label. Please retry.") from exc


class MockExtractor:
    """Reads ground truth from PNG tEXt metadata (key: 'ttb_fields')."""

    async def extract(self, image_bytes: bytes, media_type: str) -> ExtractedLabel:
        try:
            img = Image.open(io.BytesIO(image_bytes))
            payload = img.info.get("ttb_fields")
        except Exception as exc:
            raise ExtractionError("That file doesn't appear to be a readable image.") from exc
        if not payload:
            raise ExtractionError(
                "Mock extractor: image has no embedded 'ttb_fields' metadata. "
                "Use images from scripts/generate_test_labels.py, or run with EXTRACTOR=claude.")
        return ExtractedLabel(**json.loads(payload))


def get_extractor() -> Extractor:
    backend = config.EXTRACTOR
    if backend == "mock":
        return MockExtractor()
    if backend == "bedrock":
        return BedrockExtractor()
    return ClaudeExtractor()
