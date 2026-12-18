
from detector.online_plagiarism import (
    divide_into_passages_with_positions,
    find_matching_phrases
)

document = """
Artificial intelligence is transforming modern education.
Machine learning helps computers learn from data and improve
their performance through experience.
"""

passages = divide_into_passages_with_positions(document)

print("PASSAGE POSITION TEST")

for passage in passages:
    print("\nPassage:", passage["text"])
    print("Start:", passage["start"])
    print("End:", passage["end"])

    original_text = document[
        passage["start"]:passage["end"]
    ]

    assert original_text == passage["text"]

print("\nSUCCESS: Original passage positions are correct.")

# Test matching phrase positions
passage = passages[0]

source_text = (
    "Artificial intelligence is transforming modern education. "
    "It is changing how students learn."
)

matches = find_matching_phrases(
    passage["text"],
    source_text,
    document_offset=passage["start"]
)

for match in matches:
    start = match["document_start"]
    end = match["document_end"]

    print("\nMatching phrase:", match["matched_text"])
    print("Original start:", start)
    print("Original end:", end)

    assert document[start:end] == match["matched_text"]

print("\nSUCCESS: Matching phrase positions are correct.")
