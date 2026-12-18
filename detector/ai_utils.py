
import os
import time
import json
import re

from google import genai


MODEL_NAME = "gemini-3.8-flash"

# Short retries to avoid excessively long waiting.
RETRY_DELAYS = [2, 4]


def get_gemini_client():
    """Create and return a Gemini client."""

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "Gemini API key not found. Check your .env file."
        )

    return genai.Client(api_key=api_key)


def is_temporary_gemini_error(error):
    """Identify temporary Gemini API errors."""

    code = getattr(error, "code", None)
    status = getattr(error, "status", None)

    error_text = (
        str(error) + " " +
        str(code) + " " +
        str(status)
    ).upper()

    temporary_codes = {
        408, 429, 500, 502, 503, 504
    }

    if code in temporary_codes:
        return True

    temporary_messages = [
        "UNAVAILABLE",
        "RESOURCE_EXHAUSTED",
        "DEADLINE_EXCEEDED",
        "INTERNAL",
        "503",
        "429",
        "502",
        "504",
        "500",
        "408",
        "HIGH DEMAND",
        "TEMPORARILY UNAVAILABLE",
        "RATE LIMIT"
    ]

    return any(
        message in error_text
        for message in temporary_messages
    )


def generate_with_retry(client, prompt):
    """
    Generate Gemini content with limited automatic retries.
    """

    last_error = None

    for attempt in range(len(RETRY_DELAYS) + 1):

        try:
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt
            )

            if not response.text:
                raise ValueError(
                    "Gemini returned an empty response."
                )

            return response.text.strip()

        except Exception as error:

            last_error = error

            if not is_temporary_gemini_error(error):
                raise

            if attempt >= len(RETRY_DELAYS):
                break

            wait_time = RETRY_DELAYS[attempt]

            print(
                f"Gemini temporarily unavailable. "
                f"Retrying in {wait_time} seconds...",
                flush=True
            )

            time.sleep(wait_time)

    raise RuntimeError(
        "Gemini is temporarily unavailable. "
        "Please try again in a few minutes."
    ) from last_error


def rewrite_text(text):
    """
    Rewrite general text using Gemini.
    """

    if not text or not text.strip():
        raise ValueError(
            "Please provide text to rewrite."
        )

    client = get_gemini_client()

    prompt = (
        "You are an expert academic writing assistant. "
        "Rewrite the following text in clear, natural and "
        "professional English. Preserve the original meaning, "
        "facts and important details. Improve grammar, "
        "readability, sentence structure and vocabulary. "
        "Do not add unsupported information. "
        "Preserve existing citations and references. "
        "Return only the rewritten text.\n\n"
        f"Original Text:\n{text}"
    )

    return generate_with_retry(client, prompt)


def rewrite_matching_passage(text):
    """
    Rewrite one detected matching passage.
    """

    if not text or not text.strip():
        raise ValueError(
            "Please provide a matching passage to rewrite."
        )

    client = get_gemini_client()

    prompt = f"""
You are an academic writing improvement assistant.

Review the following passage and improve its wording
where appropriate.

IMPORTANT RULES:

1. Work only on the passage provided.
2. Preserve its original meaning, facts and technical details.
3. Do not add unsupported information.
4. Preserve every existing in-text citation, reference,
   author name and publication year.
5. Never invent citations or sources.
6. Do not remove attribution to the original source.
7. Do not disguise direct quotations as original writing.
   Keep clearly quoted material unchanged.
8. If the passage contains copied wording that requires
   attribution, do not remove that attribution.
9. Use clear, natural and professional academic English.
10. Return only the revised passage.

PASSAGE:
{text}
"""

    return generate_with_retry(client, prompt)


def _extract_json_response(response_text):
    """Extract JSON from Gemini's response."""

    cleaned = response_text.strip()

    # Remove Markdown code fences if Gemini adds them.
    cleaned = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE
    )

    cleaned = re.sub(
        r"\s*```$",
        "",
        cleaned
    )

    return json.loads(cleaned)


def rewrite_matching_passages_batch(
    passages,
    batch_size=5
):
    """
    Rewrite multiple matching passages in batches.

    Each batch makes one Gemini request.

    Returns:
    [
        {
            "original": "...",
            "rewritten": "..."
        }
    ]
    """

    if not passages:
        raise ValueError(
            "No matching passages were provided."
        )

    cleaned_passages = []

    for passage in passages:

        original = str(passage or "").strip()

        if original:
            cleaned_passages.append(original)

    if not cleaned_passages:
        raise ValueError(
            "No valid passages were provided."
        )

    if batch_size < 1:
        raise ValueError(
            "Batch size must be at least 1."
        )

    client = get_gemini_client()

    all_results = []

    total_batches = (
        len(cleaned_passages) + batch_size - 1
    ) // batch_size

    for batch_number, start in enumerate(
        range(0, len(cleaned_passages), batch_size),
        start=1
    ):

        batch = cleaned_passages[
            start:start + batch_size
        ]

        print(
            f"Processing Gemini batch "
            f"{batch_number}/{total_batches} "
            f"({len(batch)} passages)...",
            flush=True
        )

        numbered_passages = "\n\n".join(
            f"PASSAGE {index + 1}:\n{passage}"
            for index, passage in enumerate(batch)
        )

        prompt = f"""
You are an academic writing improvement assistant.

Rewrite each supplied passage independently.

IMPORTANT RULES:

1. Preserve the original meaning and facts.
2. Do not add unsupported information.
3. Preserve citations, author names and publication years.
4. Never invent citations or references.
5. Do not remove attribution to original sources.
6. Keep clearly quoted material unchanged.
7. Use clear, natural and professional academic English.
8. Do not combine different passages.
9. Return exactly {len(batch)} rewritten passages.
10. Maintain the original order.
11. Each result must have its original numeric ID.

Return ONLY valid JSON in this format:

{{
    "results": [
        {{
            "id": 1,
            "rewritten": "Rewritten passage"
        }}
    ]
}}

PASSAGES:

{numbered_passages}
"""

        response_text = generate_with_retry(
            client,
            prompt
        )

        try:
            data = _extract_json_response(
                response_text
            )

            rewritten_items = data.get(
                "results", []
            )

            if not isinstance(rewritten_items, list):
                raise ValueError(
                    "Gemini returned an invalid results list."
                )

            rewritten_by_id = {}

            for item in rewritten_items:

                if not isinstance(item, dict):
                    continue

                item_id = item.get("id")
                rewritten = str(
                    item.get("rewritten", "")
                ).strip()

                if (
                    isinstance(item_id, int)
                    and 1 <= item_id <= len(batch)
                    and rewritten
                ):
                    rewritten_by_id[item_id] = rewritten

            if len(rewritten_by_id) != len(batch):
                raise ValueError(
                    "Gemini did not return all passages "
                    "in the batch. Please retry."
                )

            for index, original in enumerate(
                batch,
                start=1
            ):

                all_results.append({
                    "original": original,
                    "rewritten": rewritten_by_id[index]
                })

            print(
                f"Batch {batch_number}/{total_batches} completed.",
                flush=True
            )

        except (
            json.JSONDecodeError,
            ValueError,
            TypeError
        ) as error:

            raise ValueError(
                f"Could not process Gemini batch "
                f"{batch_number}. {error}"
            ) from error

    return all_results


def rewrite_detected_passages(passages):
    """
    Rewrite detected passages using batch processing.

    Existing function name is preserved for compatibility.
    """

    return rewrite_matching_passages_batch(
        passages,
        batch_size=5
    )
