import json
import re
from datetime import datetime, timezone
from typing import Tuple, List, Optional
from PIL import Image
from pydantic import ValidationError
from app.config import settings
from app.schemas import ReceiptExtractionSchema, ALLOWED_CATEGORIES

CONFIDENCE_THRESHOLD = 0.80

BASELINE_V1_PROMPT = f"""
Extract the following fields from the receipt image as JSON:
- "amount": numeric amount
- "date": date on the receipt
- "vendor": vendor name
- "category": one of {json.dumps(ALLOWED_CATEGORIES)}

Return ONLY JSON with "value" and "confidence" (0.0 to 1.0) for each field:
{{
  "amount": {{"value": 1250.00, "confidence": 0.95}},
  "date": {{"value": "2026-03-15", "confidence": 0.90}},
  "vendor": {{"value": "Cafe Coffee Day", "confidence": 0.92}},
  "category": {{"value": "Meals & Entertainment", "confidence": 0.88}}
}}
"""

EXTRACTION_PROMPT = f"""
You are a strict receipt data extraction assistant. Analyze the uploaded receipt image and extract:
1. "amount": Total payable Grand Total paid (numeric float only, e.g., 1450.50). Ignore pre-tax subtotals, base fare, or CGST/SGST tax lines when a final Grand Total / Total Payable is present. Remove currency symbols like ₹, INR, Rs., $.
2. "date": Transaction date formatted strictly as YYYY-MM-DD (treat slash/dash dates like 05/02/2026 on Indian/INR receipts as day-first DD/MM/YYYY, e.g., 2026-02-05).
3. "vendor": Consumer-facing merchant or store brand name in clean title case (e.g., "Starbucks Coffee" instead of "TATA STARBUCKS PVT LTD", "Ola Cabs" instead of "ANI Technologies", "IndiGo Airlines" instead of "InterGlobe Aviation").
4. "category": Must be EXACTLY one of: {json.dumps(ALLOWED_CATEGORIES)}. Note: office stationery, printer paper, and books/notebooks belong to "Office Supplies".

For each field, provide:
- "value": extracted value (or null if unreadable/missing)
- "confidence": float between 0.0 and 1.0 indicating how clearly legible and unambiguous the value is on the receipt. If blurry, faded, handwritten, or inferred, lower the confidence below 0.75.

Return ONLY valid JSON matching this exact schema:
{{
  "amount": {{"value": 1250.00, "confidence": 0.95}},
  "date": {{"value": "2026-03-15", "confidence": 0.90}},
  "vendor": {{"value": "Cafe Coffee Day", "confidence": 0.92}},
  "category": {{"value": "Meals & Entertainment", "confidence": 0.88}}
}}
"""

def normalize_date_str(raw_date: Optional[str]) -> Optional[str]:
    if not raw_date:
        return None
    raw_date = raw_date.strip()
    formats = [
        "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y",
        "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d %B %Y", "%b %d, %Y"
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(raw_date, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None

def _call_gemini(image_path: str, prompt: str = EXTRACTION_PROMPT) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    img = Image.open(image_path)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[img, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        ),
    )
    return response.text or ""

def _call_openai(image_path: str, prompt: str = EXTRACTION_PROMPT) -> str:
    import base64
    from openai import OpenAI

    client = OpenAI(api_key=settings.OPENAI_API_KEY)
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    ext = image_path.lower().split(".")[-1]
    mime = "image/png" if ext == "png" else "image/jpeg"

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            }
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    return response.choices[0].message.content or ""

def _fallback_mock_extract(filename: str) -> str:
    """
    Deterministic fallback parser when no external LLM API key is configured in .env.
    Parses hints from filename if available (e.g. receipt_6500_uber.jpg) or returns
    low-confidence defaults so the human-in-the-loop review flow remains testable offline.
    """
    amount_match = re.search(r"(\d+(?:\.\d{1,2})?)", filename)
    amount_val = float(amount_match.group(1)) if amount_match else 450.00
    amount_conf = 0.91 if amount_match else 0.45

    lower = filename.lower()
    if "uber" in lower or "ola" in lower or "flight" in lower or "train" in lower:
        vendor, cat, v_conf = "Uber India", "Travel & Transit", 0.92
    elif "hotel" in lower or "taj" in lower or "marriott" in lower:
        vendor, cat, v_conf = "Taj Hotels", "Lodging", 0.90
    elif "coffee" in lower or "starbucks" in lower or "lunch" in lower or "restaurant" in lower:
        vendor, cat, v_conf = "Third Wave Coffee", "Meals & Entertainment", 0.89
    else:
        vendor, cat, v_conf = "Unknown Merchant", "Other", 0.40

    payload = {
        "amount": {"value": amount_val, "confidence": amount_conf},
        "date": {"value": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "confidence": 0.65},
        "vendor": {"value": vendor, "confidence": v_conf},
        "category": {"value": cat, "confidence": 0.85 if v_conf > 0.8 else 0.50},
    }
    return json.dumps(payload)

def extract_receipt_data(
    image_path: str,
    original_filename: str,
    raw_llm_override: Optional[str] = None,
    prompt_version: str = "v2",
) -> Tuple[Optional[ReceiptExtractionSchema], List[str], str, dict]:
    """
    Returns:
        (validated_schema_or_none, low_confidence_fields, ai_status, raw_dict)
    ai_status is one of: "SUCCESS", "PARTIAL", "FAILED"
    """
    prompt = BASELINE_V1_PROMPT if prompt_version == "v1" else EXTRACTION_PROMPT
    raw_text = ""
    try:
        if raw_llm_override is not None:
            raw_text = raw_llm_override
        elif settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
            raw_text = _call_openai(image_path, prompt=prompt)
        elif settings.GEMINI_API_KEY:
            raw_text = _call_gemini(image_path, prompt=prompt)
        elif settings.OPENAI_API_KEY:
            raw_text = _call_openai(image_path, prompt=prompt)
        else:
            raw_text = _fallback_mock_extract(original_filename)

        # Strip markdown fences if present
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.MULTILINE)
        parsed_json = json.loads(cleaned)
        if not isinstance(parsed_json, dict) or not any(
            k in parsed_json for k in ("amount", "date", "vendor", "category")
        ):
            raise ValueError("Missing required receipt extraction fields")
        validated = ReceiptExtractionSchema.model_validate(parsed_json)

        # Post-validation normalization for date (introduced in v2)
        if prompt_version != "v1":
            norm_date = normalize_date_str(validated.date.value)
            if validated.date.value and not norm_date:
                validated.date.value = None
                validated.date.confidence = 0.0
            else:
                validated.date.value = norm_date

        low_conf_fields: List[str] = []
        if validated.amount.value is None or validated.amount.value <= 0 or validated.amount.confidence < CONFIDENCE_THRESHOLD:
            low_conf_fields.append("amount")
        if not validated.date.value or validated.date.confidence < CONFIDENCE_THRESHOLD:
            low_conf_fields.append("date")
        if not validated.vendor.value or validated.vendor.confidence < CONFIDENCE_THRESHOLD:
            low_conf_fields.append("vendor")
        if not validated.category.value or validated.category.confidence < CONFIDENCE_THRESHOLD:
            low_conf_fields.append("category")

        status = "PARTIAL" if low_conf_fields else "SUCCESS"
        return validated, low_conf_fields, status, validated.model_dump()

    except (json.JSONDecodeError, ValidationError, Exception) as exc:
        return (
            None,
            ["amount", "date", "vendor", "category"],
            "FAILED",
            {"error": str(exc), "raw_response": raw_text[:1000]},
        )
