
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

MIN_PASSAGE_WORDS = 9
MIN_MATCH_WORDS = 5
MIN_SIMILARITY = 1.0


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


def get_word_tokens(text):
    """
    Return words with their original character positions.
    """

    return [
        (match.group(), match.start(), match.end())
        for match in re.finditer(r"\b\w+\b", text)
    ]


# ==========================================
# 3. DIVIDE DOCUMENT INTO PASSAGES
#    AND PRESERVE ORIGINAL POSITIONS
# ==========================================

def divide_into_passages_with_positions(
    text,
    max_passages=6
):
    """
    Divide document into passages while preserving
    their original character positions.
    """

    if not text or not text.strip():
        return []

    passages = []

    # Split using blank-line paragraph boundaries.
    paragraph_matches = re.finditer(
        r"\S.*?(?=\n[ \t]*\n|\Z)",
        text,
        re.S
    )

    for match in paragraph_matches:

        raw_paragraph = match.group()

        leading_space = (
            len(raw_paragraph)
            - len(raw_paragraph.lstrip())
        )

        paragraph = raw_paragraph.strip()

        if not paragraph:
            continue

        words = paragraph.split()

        if len(words) < MIN_PASSAGE_WORDS:
            continue

        letters = [
            character
            for character in paragraph
            if character.isalpha()
        ]

        if letters:

            uppercase_ratio = (
                sum(
                    character.isupper()
                    for character in letters
                )
                / len(letters)
            )

            if uppercase_ratio > 0.70 and len(words) < 15:
                continue

        start = match.start() + leading_space
        end = start + len(paragraph)

        passages.append({
            "text": paragraph,
            "start": start,
            "end": end
        })

    # If there are fewer than two paragraphs,
    # use sentence-based splitting.
    if len(passages) < 2:

        passages = []

        sentence_matches = re.finditer(
            r"\S.*?(?:(?<=[.!?])\s+|\n+|\Z)",
            text,
            re.S
        )

        for match in sentence_matches:

            raw_sentence = match.group()

            leading_space = (
                len(raw_sentence)
                - len(raw_sentence.lstrip())
            )

            sentence = raw_sentence.strip()

            if len(sentence.split()) < MIN_PASSAGE_WORDS:
                continue

            start = match.start() + leading_space
            end = start + len(sentence)

            passages.append({
                "text": sentence,
                "start": start,
                "end": end
            })

    # Remove duplicate passages.
    unique_passages = []
    seen = set()

    for passage in passages:

        if passage["text"] not in seen:

            seen.add(passage["text"])
            unique_passages.append(passage)

    return unique_passages[:max_passages]


def divide_into_passages(text, max_passages=6):
    """
    Keep the original string-based interface
    for compatibility with existing code.
    """

    return [
        passage["text"]
        for passage in divide_into_passages_with_positions(
            text,
            max_passages
        )
    ]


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
            "Content-Type",
            ""
        ).lower()

        if "text/html" not in content_type:
            return ""

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        # Remove irrelevant webpage elements.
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
# 6. WORD-BASED SIMILARITY
# ==========================================

def calculate_similarity(original_text, source_text):

    original_tokens = get_word_tokens(original_text)
    source_tokens = get_word_tokens(source_text)

    original_words = [
        word.lower()
        for word, start, end in original_tokens
    ]

    source_words = [
        word.lower()
        for word, start, end in source_tokens
    ]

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

    for block in matching_blocks:

        if block.size >= MIN_MATCH_WORDS:
            matched_words += block.size

    if matched_words == 0:
        return 0.0

    similarity = (
        matched_words / len(original_words)
    ) * 100

    return round(min(similarity, 100), 2)


# ==========================================
# 7. FIND EXACT MATCHING PHRASES
#    AND PRESERVE ORIGINAL POSITIONS
# ==========================================

def find_matching_phrases(
    document_text,
    source_text,
    document_offset=0
):
    """
    Find matching phrases and calculate their
    positions in the original uploaded document.
    """

    document_tokens = get_word_tokens(document_text)
    source_tokens = get_word_tokens(source_text)

    document_words = [
        word.lower()
        for word, start, end in document_tokens
    ]

    source_words = [
        word.lower()
        for word, start, end in source_tokens
    ]

    if not document_words or not source_words:
        return []

    matcher = SequenceMatcher(
        None,
        document_words,
        source_words,
        autojunk=False
    )

    matching_blocks = matcher.get_matching_blocks()

    valid_blocks = [
        block
        for block in matching_blocks
        if block.size >= MIN_MATCH_WORDS
    ]

    if not valid_blocks:
        return []

    # Sort longest matching phrases first.
    valid_blocks.sort(
        key=lambda block: block.size,
        reverse=True
    )

    matches = []

    for block in valid_blocks:

        document_start = document_tokens[block.a][1]

        document_end = document_tokens[
            block.a + block.size - 1
        ][2]

        source_start = source_tokens[block.b][1]

        source_end = source_tokens[
            block.b + block.size - 1
        ][2]

        matched_text = document_text[
            document_start:document_end
        ]

        source_matched_text = source_text[
            source_start:source_end
        ]

        # Convert passage-relative positions
        # into original document positions.
        original_start = (
            document_offset + document_start
        )

        original_end = (
            document_offset + document_end
        )

        matches.append({

            "before_match": document_text[:document_start],

            "matched_text": matched_text,

            "after_match": document_text[document_end:],

            "source_text": source_matched_text,

            "matched_words": block.size,

            # Original document character positions.
            "document_start": original_start,

            "document_end": original_end
        })

        print(
            "MATCHING PHRASE FOUND:",
            matched_text,
            flush=True
        )

    print(
        "MATCHES GENERATED:",
        len(matches),
        flush=True
    )

    return matches


# ==========================================
# 8. MAIN ONLINE PLAGIARISM CHECKER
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

    # Get passages together with original positions.
    passages = divide_into_passages_with_positions(
        document_text
    )

    print(
        "TOTAL VALID PASSAGES:",
        len(passages),
        flush=True
    )

    if not passages:

        return {
            "overall_similarity": 0,
            "sources": [],
            "message": (
                "Not enough readable text to perform checking."
            )
        }

    source_results = {}
    passage_scores = []

    for index, passage_info in enumerate(
        passages,
        start=1
    ):

        passage = passage_info["text"]

        passage_start = passage_info["start"]
        passage_end = passage_info["end"]

        print(
            f"\nCHECKING PASSAGE {index}/{len(passages)}",
            flush=True
        )

        print(
            "PASSAGE:",
            passage[:200],
            flush=True
        )

        print(
            "ORIGINAL DOCUMENT POSITION:",
            passage_start,
            "TO",
            passage_end,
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

            # Include qualifying sources, including low scores.
            if similarity >= MIN_SIMILARITY:

                exact_matches = find_matching_phrases(
                    passage,
                    webpage_text,
                    document_offset=passage_start
                )

                if not exact_matches:
                    continue

                matched_passage = {

                    "document_passage": passage,

                    "similarity": similarity,

                    # Original passage positions.
                    "document_start": passage_start,

                    "document_end": passage_end,

                    "matches": exact_matches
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

                    if matched_passage not in source[
                        "matched_passages"
                    ]:

                        source["matched_passages"].append(
                            matched_passage
                        )

        # Preserve the actual score.
        # Do not reset low scores to zero.
        passage_scores.append(best_passage_score)

        print(
            "BEST PASSAGE SCORE:",
            best_passage_score,
            "%",
            flush=True
        )

    # ==========================================
    # 9. CALCULATE OVERALL SIMILARITY
    # ==========================================

    if passage_scores:

        overall_similarity = round(
            sum(passage_scores) / len(passage_scores),
            2
        )

    else:

        overall_similarity = 0.0

    sources = list(source_results.values())

    sources.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    # ==========================================
    # 10. FINAL RESULTS
    # ==========================================

    total_matches = sum(
        len(passage.get("matches", []))
        for source in sources
        for passage in source.get("matched_passages", [])
    )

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

    print(
        "TOTAL MATCHING PHRASES:",
        total_matches,
        flush=True
    )

    print("====================================", flush=True)

    if sources:

        message = (
            "Potentially similar content was found "
            "in publicly indexed online sources."
        )

    elif overall_similarity > 0:

        message = (
            "Some similarity was detected, but no source "
            "contained a qualifying matching phrase."
        )

    else:

        message = (
            "No matching passages were detected in "
            "the accessible online sources."
        )

    return {

        "overall_similarity": overall_similarity,

        "sources": sources,

        "message": message
    }
