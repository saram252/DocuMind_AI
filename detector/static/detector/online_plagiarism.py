
import os
import re
import requests

from pathlib import Path
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from difflib import SequenceMatcher
from dotenv import load_dotenv


# ==========================================
# 1. LOAD API KEY
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env", override=True)

SERPER_API_KEY = os.getenv("SERPER_API_KEY")
SERPER_URL = "https://google.serper.dev/search"

# Strict matching settings
MIN_PASSAGE_WORDS = 9
MIN_MATCH_WORDS = 8
MIN_SIMILARITY = 50


# ==========================================
# 2. CLEAN AND TOKENIZE TEXT
# ==========================================

def clean_text(text):

    if not text:
        return ""

    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def tokenize(text):

    return clean_text(text).split()


# ==========================================
# 3. DIVIDE DOCUMENT INTO PASSAGES
# ==========================================

def divide_into_passages(text, max_passages=6):

    paragraphs = re.split(r"\n+", text)

    passages = []

    for paragraph in paragraphs:

        paragraph = paragraph.strip()

        words = paragraph.split()

        if len(words) < MIN_PASSAGE_WORDS:
            continue

        # Ignore decorative headings written mostly
        # in uppercase letters.

        letters = [
            character
            for character in paragraph
            if character.isalpha()
        ]

        if letters:

            uppercase_ratio = (
                sum(character.isupper() for character in letters)
                / len(letters)
            )

            if uppercase_ratio > 0.70 and len(words) < 15:
                continue

        passages.append(paragraph)

    # If paragraphs are unavailable, try sentences.

    if len(passages) < 2:

        sentences = re.split(
            r"(?<=[.!?])\s+|\n+",
            text
        )

        passages = []

        for sentence in sentences:

            sentence = sentence.strip()

            if len(sentence.split()) >= MIN_PASSAGE_WORDS:
                passages.append(sentence)

    # Remove duplicate passages.

    passages = list(dict.fromkeys(passages))

    return passages[:max_passages]


# ==========================================
# 4. GOOGLE SEARCH USING SERPER
# ==========================================

def search_google(query):

    if not SERPER_API_KEY:

        raise ValueError(
            "SERPER_API_KEY is missing. Check your .env file."
        )

    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json"
    }

    payload = {
        "q": query,
        "num": 5
    }

    response = requests.post(
        SERPER_URL,
        headers=headers,
        json=payload,
        timeout=20
    )

    response.raise_for_status()

    return response.json().get("organic", [])


# ==========================================
# 5. EXTRACT ACTUAL WEBPAGE TEXT
# ==========================================

def get_webpage_text(url):

    try:

        parsed_url = urlparse(url)

        if parsed_url.scheme not in ("http", "https"):
            return ""

        if not parsed_url.hostname:
            return ""

        response = requests.get(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
                )
            },
            timeout=15
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/html" not in content_type:
            return ""

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        for element in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "noscript",
            "iframe",
            "svg"
        ]):

            element.decompose()

        return soup.get_text(
            separator=" ",
            strip=True
        )

    except requests.RequestException as error:

        print(
            "WEBPAGE REQUEST ERROR:",
            error,
            flush=True
        )

        return ""

    except Exception as error:

        print(
            "WEBPAGE EXTRACTION ERROR:",
            error,
            flush=True
        )

        return ""


# ==========================================
# 6. STRICT WORD-BASED SIMILARITY
# ==========================================

def calculate_similarity(original_text, source_text):

    original_words = tokenize(original_text)
    source_words = tokenize(source_text)

    if len(original_words) < MIN_PASSAGE_WORDS:
        return 0.0

    if len(source_words) < MIN_MATCH_WORDS:
        return 0.0

    matcher = SequenceMatcher(
        None,
        original_words,
        source_words,
        autojunk=False
    )

    matching_blocks = matcher.get_matching_blocks()

    matched_words = 0
    longest_match = 0

    for block in matching_blocks:

        if block.size >= MIN_MATCH_WORDS:

            matched_words += block.size

            longest_match = max(
                longest_match,
                block.size
            )

    # No sufficiently long consecutive word match.

    if longest_match < MIN_MATCH_WORDS:
        return 0.0

    similarity = (
        matched_words / len(original_words)
    ) * 100

    return round(min(similarity, 100), 2)


# ==========================================
# 7. MAIN ONLINE PLAGIARISM CHECKER
# ==========================================

def check_online_plagiarism(document_text):

    print("\n====================================", flush=True)
    print("STARTING STRICT PLAGIARISM CHECK", flush=True)
    print("====================================", flush=True)

    if not document_text or not document_text.strip():

        return {
            "overall_similarity": 0,
            "sources": [],
            "message": "No readable document text found."
        }

    passages = divide_into_passages(document_text)

    print(
        "TOTAL VALID PASSAGES:",
        len(passages),
        flush=True
    )

    if not passages:

        return {
            "overall_similarity": 0,
            "sources": [],
            "message": "Not enough readable text to perform checking."
        }

    source_results = {}
    passage_scores = []

    # ======================================
    # CHECK EACH DOCUMENT PASSAGE
    # ======================================

    for index, passage in enumerate(passages, start=1):

        print(
            f"\nCHECKING PASSAGE {index}/{len(passages)}",
            flush=True
        )

        print(
            "PASSAGE:",
            passage[:200],
            flush=True
        )

        search_phrase = " ".join(
            passage.split()[:12]
        )

        queries = [
            f'"{search_phrase}"',
            search_phrase
        ]

        search_results = []

        # Search exact phrase first.
        # If no results, try a normal search.

        for query in queries:

            print(
                "SEARCH QUERY:",
                query,
                flush=True
            )

            try:

                search_results = search_google(query)

                print(
                    "GOOGLE RESULTS:",
                    len(search_results),
                    flush=True
                )

            except Exception as error:

                print(
                    "GOOGLE SEARCH ERROR:",
                    error,
                    flush=True
                )

                search_results = []

            if search_results:
                break

        if not search_results:

            print(
                "NO SEARCH RESULTS FOR THIS PASSAGE.",
                flush=True
            )

            passage_scores.append(0)
            continue

        best_passage_score = 0

        # ==================================
        # CHECK ACTUAL WEBPAGE CONTENT
        # ==================================

        for result in search_results:

            url = result.get("link", "")

            title = result.get(
                "title",
                "Untitled source"
            )

            if not url:
                continue

            print(
                "\nCHECKING SOURCE:",
                title,
                flush=True
            )

            print(
                "URL:",
                url,
                flush=True
            )

            webpage_text = get_webpage_text(url)

            print(
                "WEBPAGE CHARACTERS:",
                len(webpage_text),
                flush=True
            )

            # Do not use search snippets as evidence.

            if not webpage_text:

                print(
                    "SKIPPED: Actual webpage text unavailable.",
                    flush=True
                )

                continue

            similarity = calculate_similarity(
                passage,
                webpage_text
            )

            print(
                "STRICT WORD SIMILARITY:",
                similarity,
                "%",
                flush=True
            )

            best_passage_score = max(
                best_passage_score,
                similarity
            )

            # Only save sources with sufficiently strong
            # consecutive word matches.

            if similarity >= MIN_SIMILARITY:

                matched_passage = {
                    "document_passage": passage,
                    "similarity": similarity
                }

                if url not in source_results:

                    source_results[url] = {
                        "title": title,
                        "url": url,
                        "similarity": similarity,
                        "matched_passages": [
                            matched_passage
                        ]
                    }

                else:

                    source = source_results[url]

                    source["similarity"] = max(
                        source["similarity"],
                        similarity
                    )

                    if matched_passage not in source["matched_passages"]:

                        source["matched_passages"].append(
                            matched_passage
                        )

        # A passage contributes only when it has
        # a qualifying match.

        if best_passage_score < MIN_SIMILARITY:
            best_passage_score = 0

        passage_scores.append(best_passage_score)

    # ==========================================
    # 8. CALCULATE OVERALL SIMILARITY
    # ==========================================

    if passage_scores:

        overall_similarity = round(
            sum(passage_scores) / len(passage_scores),
            2
        )

    else:

        overall_similarity = 0

    sources = list(source_results.values())

    sources.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    # ==========================================
    # 9. FINAL RESULTS
    # ==========================================

    print("\n====================================", flush=True)
    print("FINAL PLAGIARISM RESULTS", flush=True)

    print(
        "OVERALL SIMILARITY:",
        overall_similarity,
        "%",
        flush=True
    )

    print(
        "TOTAL SOURCES:",
        len(sources),
        flush=True
    )

    print("====================================", flush=True)

    if sources:

        message = (
            "Potentially similar content was found "
            "in publicly indexed online sources."
        )

    else:

        message = (
            "No strong matching passages were found "
            "in the accessible online sources."
        )

    return {
        "overall_similarity": overall_similarity,
        "sources": sources,
        "message": message
    }
