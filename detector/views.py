from django.shortcuts import render, redirect
from django.http import HttpResponse, FileResponse
from django.conf import settings

from pathlib import Path
from io import BytesIO
from datetime import datetime

import traceback
import html
import unicodedata
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    KeepTogether
)

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .models import Document
from .utils import extract_text, convert_to_pdf
from .selective_correction import (
    correct_docx,
    correct_pptx,
    correct_pdf
)
from .ai_utils import (
    rewrite_text,
    rewrite_matching_passages_batch
)
from .online_plagiarism import check_online_plagiarism


# ==========================================
# COMMON HELPERS
# ==========================================

def get_media_root():
    configured_media_root = getattr(settings, "MEDIA_ROOT", "")

    if configured_media_root:
        return Path(configured_media_root)

    return Path(settings.BASE_DIR) / "media"


def get_document_extension(document):
    extension = Path(document.file.name).suffix.lower()

    if not extension:
        extension = Path(document.title).suffix.lower()

    return extension


def _normalize_match_text(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = value.replace("\u00a0", " ")
    value = value.replace("\u200b", "")
    return " ".join(value.split()).casefold()


def _pptx_word_tokens(value):
    return [
        match.group().casefold()
        for match in re.finditer(r"\b\w+\b", str(value or ""))
    ]


def _collect_detected_matching_phrases(sources):
    phrases = []
    seen = set()

    for source in sources:
        if not isinstance(source, dict):
            continue

        passages = source.get("matched_passages", [])

        if not isinstance(passages, list):
            continue

        for passage in passages:
            if not isinstance(passage, dict):
                continue

            matches = passage.get("matches", [])

            if not isinstance(matches, list):
                continue

            for match in matches:
                if not isinstance(match, dict):
                    continue

                phrase = str(
                    match.get("matched_text", "") or ""
                ).strip()

                normalized = _normalize_match_text(phrase)

                if normalized and normalized not in seen:
                    seen.add(normalized)
                    phrases.append(phrase)

    return phrases


# ==========================================
# HOME / DOCUMENT UPLOAD
# ==========================================

def home(request):
    error = ""
    online_error = ""
    online_results = None
    uploaded_document = None

    if request.method == "POST":
        uploaded_file = request.FILES.get("document")

        if not uploaded_file:
            error = "Please select a document first."

        else:
            extension = Path(uploaded_file.name).suffix.lower()

            if extension not in [".pdf", ".docx", ".pptx"]:
                error = "Only PDF, DOCX and PPTX files are allowed."

            else:
                document = None

                try:
                    document = Document.objects.create(
                        title=uploaded_file.name,
                        file=uploaded_file
                    )

                    extracted_text = extract_text(document.file.path)

                    if not extracted_text or not extracted_text.strip():
                        document.delete()
                        error = "No readable text found in this document."

                    else:
                        document.extracted_text = extracted_text
                        document.save()

                        uploaded_document = document

                        try:
                            online_results = check_online_plagiarism(
                                extracted_text
                            )

                            if not isinstance(online_results, dict):
                                online_results = None
                                online_error = (
                                    "The plagiarism checker returned "
                                    "an invalid result."
                                )

                            else:
                                online_results.setdefault(
                                    "overall_similarity", 0
                                )
                                online_results.setdefault("sources", [])
                                online_results.setdefault(
                                    "message",
                                    "Plagiarism checking completed."
                                )

                                request.session[
                                    f"plagiarism_results_{document.id}"
                                ] = online_results

                        except Exception as e:
                            traceback.print_exc()
                            online_error = (
                                f"Online plagiarism checking failed: {e}"
                            )

                except Exception as e:
                    traceback.print_exc()

                    if document:
                        document.delete()

                    error = f"Error processing document: {e}"

    # Restore document after correction or download redirect.
    if request.method == "GET":
        selected_id = request.GET.get("document_id")

        if selected_id:
            try:
                uploaded_document = Document.objects.get(
                    id=int(selected_id)
                )

                online_results = request.session.get(
                    f"plagiarism_results_{uploaded_document.id}"
                )

                if not isinstance(online_results, dict):
                    online_results = None
                    online_error = (
                        "Saved plagiarism results were not found. "
                        "Please upload and analyze the document again."
                    )

            except (
                Document.DoesNotExist,
                ValueError,
                TypeError
            ):
                uploaded_document = None
                online_results = None
                online_error = "The selected document could not be found."

    corrected_pdf_available = False
    file_extension = ""
    can_selective_correct = False

    if uploaded_document:
        file_extension = get_document_extension(uploaded_document)

        can_selective_correct = file_extension in [
            ".pdf", ".docx", ".pptx"
        ]

        corrected_pdf_available = (
            get_media_root()
            / "corrected_documents"
            / f"corrected_{uploaded_document.id}.pdf"
        ).is_file()

    documents = Document.objects.all().order_by("-uploaded_at")

    return render(request, "detector/home.html", {
        "documents": documents,
        "error": error,
        "online_error": online_error,
        "online_results": online_results,
        "uploaded_document": uploaded_document,
        "corrected_pdf_available": corrected_pdf_available,
        "can_selective_correct": can_selective_correct,
        "file_extension": file_extension,
        "comparison_results": []
    })


# ==========================================
# PLAGIARISM REPORT DOWNLOAD
# ==========================================

def download_plagiarism_report(request, document_id):
    try:
        document = Document.objects.get(id=document_id)

    except Document.DoesNotExist:
        return HttpResponse("Document not found.", status=404)

    document_text = document.extracted_text or ""

    if not document_text.strip():
        return HttpResponse(
            "No extracted text is available for this document.",
            status=400
        )

    results = request.session.get(
        f"plagiarism_results_{document.id}"
    )

    if not isinstance(results, dict):
        try:
            results = check_online_plagiarism(document_text)

            if not isinstance(results, dict):
                results = {}

        except Exception:
            traceback.print_exc()
            return HttpResponse(
                "Unable to generate the plagiarism analysis report.",
                status=500
            )

    results.setdefault("overall_similarity", 0)
    results.setdefault("sources", [])
    results.setdefault("message", "Analysis completed.")

    sources = results.get("sources", [])

    if not isinstance(sources, list):
        sources = []

    buffer = BytesIO()

    try:
        pdf = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=45,
            leftMargin=45,
            topMargin=45,
            bottomMargin=45
        )

        styles = getSampleStyleSheet()

        styles.add(ParagraphStyle(
            name="DocuMindTitle",
            parent=styles["Title"],
            fontSize=23,
            textColor=colors.HexColor("#5141A3"),
            alignment=TA_CENTER,
            spaceAfter=12
        ))

        styles.add(ParagraphStyle(
            name="DocuMindHeading",
            parent=styles["Heading2"],
            fontSize=14,
            textColor=colors.HexColor("#5141A3"),
            spaceBefore=16,
            spaceAfter=8
        ))

        styles.add(ParagraphStyle(
            name="DocuMindBody",
            parent=styles["BodyText"],
            fontSize=9,
            leading=14,
            spaceAfter=6,
            wordWrap="CJK"
        ))

        styles.add(ParagraphStyle(
            name="DocuMindSmall",
            parent=styles["BodyText"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#555555"),
            wordWrap="CJK"
        ))

        def safe_text(value):
            value = str(value or "")
            value = html.escape(value)
            return value.replace("\n", "<br/>")

        story = []

        story.append(Paragraph(
            "DocuMind AI",
            styles["DocuMindTitle"]
        ))

        story.append(Paragraph(
            "Document Plagiarism Analysis Report",
            styles["Heading2"]
        ))

        story.append(Spacer(1, 15))

        uploaded_date = (
            document.uploaded_at.strftime("%d %B %Y, %I:%M %p")
            if document.uploaded_at
            else "Not available"
        )

        analysis_date = datetime.now().strftime(
            "%d %B %Y, %I:%M %p"
        )

        info_data = [
            ["Document Name", safe_text(document.title)],
            ["Analysis Date", analysis_date],
            ["Upload Date", uploaded_date],
            ["Total Document Words", str(len(document_text.split()))]
        ]

        info_table = Table(info_data, colWidths=[145, 345])

        info_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1),
             colors.HexColor("#EAE6FF")),
            ("TEXTCOLOR", (0, 0), (0, -1),
             colors.HexColor("#30256C")),
            ("GRID", (0, 0), (-1, -1), 0.5,
             colors.HexColor("#CCCCCC")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 9)
        ]))

        story.append(info_table)
        story.append(Spacer(1, 20))

        overall_similarity = results.get("overall_similarity", 0)

        total_matches = 0

        for source in sources:
            if not isinstance(source, dict):
                continue

            for passage in source.get("matched_passages", []):
                if isinstance(passage, dict):
                    total_matches += len(
                        passage.get("matches", [])
                    )

        story.append(Paragraph(
            "Analysis Summary",
            styles["DocuMindHeading"]
        ))

        summary_data = [
            ["Overall Similarity", f"{overall_similarity}%"],
            ["Detected Online Sources", str(len(sources))],
            ["Matching Phrases", str(total_matches)]
        ]

        summary_table = Table(summary_data, colWidths=[245, 245])

        summary_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1),
             colors.HexColor("#F0EEFA")),
            ("GRID", (0, 0), (-1, -1), 0.5,
             colors.HexColor("#CCCCCC")),
            ("PADDING", (0, 0), (-1, -1), 10),
            ("VALIGN", (0, 0), (-1, -1), "TOP")
        ]))

        story.append(summary_table)
        story.append(Spacer(1, 12))

        story.append(Paragraph(
            safe_text(results.get("message", "")),
            styles["DocuMindBody"]
        ))

        story.append(Paragraph(
            "Detected Online Sources",
            styles["DocuMindHeading"]
        ))

        if not sources:
            story.append(Paragraph(
                "No qualifying matching online sources were found.",
                styles["DocuMindBody"]
            ))

        for index, source in enumerate(sources, start=1):
            if not isinstance(source, dict):
                continue

            source_title = safe_text(
                source.get("title", "Untitled source")
            )

            source_url = str(source.get("url", "") or "")
            source_similarity = source.get("similarity", 0)

            source_content = [
                Paragraph(
                    f"<b>{index}. {source_title}</b>",
                    styles["DocuMindBody"]
                ),
                Paragraph(
                    f"Similarity: {safe_text(source_similarity)}%",
                    styles["DocuMindBody"]
                )
            ]

            if source_url.startswith(("http://", "https://")):
                safe_url = html.escape(source_url, quote=True)

                source_content.append(Paragraph(
                    f'<link href="{safe_url}" color="blue">'
                    f'{safe_text(source_url)}</link>',
                    styles["DocuMindSmall"]
                ))

            story.append(KeepTogether(source_content))

            for passage in source.get("matched_passages", []):
                if not isinstance(passage, dict):
                    continue

                story.append(Paragraph(
                    "Passage similarity: "
                    f"{safe_text(passage.get('similarity', 0))}%",
                    styles["DocuMindSmall"]
                ))

                matches = passage.get("matches", [])

                if not matches:
                    story.append(Paragraph(
                        safe_text(
                            passage.get("document_passage", "")
                        ),
                        styles["DocuMindBody"]
                    ))

                for match in matches:
                    if not isinstance(match, dict):
                        continue

                    matched_text = safe_text(
                        match.get("matched_text", "")
                    )

                    original_source = safe_text(
                        match.get("source_text", "")
                    )

                    story.append(Paragraph(
                        "<b>Matching text in document:</b>",
                        styles["DocuMindSmall"]
                    ))

                    story.append(Paragraph(
                        f'<font backColor="#FFE08A">'
                        f'{matched_text}</font>',
                        styles["DocuMindBody"]
                    ))

                    story.append(Paragraph(
                        "<b>Corresponding source text:</b>",
                        styles["DocuMindSmall"]
                    ))

                    story.append(Paragraph(
                        original_source,
                        styles["DocuMindBody"]
                    ))

            story.append(Spacer(1, 12))

        story.append(Paragraph(
            "Important Notice",
            styles["DocuMindHeading"]
        ))

        story.append(Paragraph(
            "This report presents estimated similarity based on "
            "publicly accessible webpages. It does not cover all "
            "internet content, private academic databases or "
            "restricted websites. Similarity does not by itself "
            "prove plagiarism. Manual review is recommended.",
            styles["DocuMindSmall"]
        ))

        story.append(Spacer(1, 25))

        story.append(Paragraph(
            "Generated by DocuMind AI",
            ParagraphStyle(
                "DocuMindFooter",
                parent=styles["DocuMindSmall"],
                alignment=TA_CENTER
            )
        ))

        pdf.build(story)
        buffer.seek(0)

        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/pdf"
        )

        response["Content-Disposition"] = (
            f'attachment; filename="DocuMind_Report_{document.id}.pdf"'
        )

        return response

    except Exception:
        traceback.print_exc()

        return HttpResponse(
            "An error occurred while creating the PDF report. "
            "Check the terminal for details.",
            status=500
        )

    finally:
        buffer.close()


# ==========================================
# AI REWRITER
# ==========================================

def rewrite(request):
    original_text = ""
    rewritten_text = ""
    error = ""

    if request.method == "POST":
        original_text = request.POST.get(
            "original_text", ""
        ).strip()

        if original_text:
            try:
                rewritten_text = rewrite_text(original_text)

            except Exception as e:
                traceback.print_exc()
                error = f"Error rewriting text: {e}"

        else:
            error = "Please enter some text first."

    return render(request, "detector/rewrite.html", {
        "original_text": original_text,
        "rewritten_text": rewritten_text,
        "error": error
    })


# ==========================================
# POWERPOINT PARAGRAPH EXTRACTION
# ==========================================

def get_pptx_paragraph_records(file_path):
    presentation = Presentation(str(file_path))
    records = []

    def add_paragraph(paragraph, location):
        paragraph_text = "".join(
            run.text for run in paragraph.runs
        )

        if paragraph_text.strip():
            records.append({
                "text": paragraph_text,
                "location": location
            })

    def visit_shapes(shapes, slide_number, parent_name=""):
        for shape_index, shape in enumerate(shapes):
            shape_name = f"{parent_name}{shape_index}:{shape.name}"

            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                visit_shapes(
                    shape.shapes,
                    slide_number,
                    parent_name=shape_name + "/"
                )
                continue

            if getattr(shape, "has_table", False):
                for row_index, row in enumerate(
                    shape.table.rows, start=1
                ):
                    for cell_index, cell in enumerate(
                        row.cells, start=1
                    ):
                        for paragraph_index, paragraph in enumerate(
                            cell.text_frame.paragraphs, start=1
                        ):
                            add_paragraph(
                                paragraph,
                                f"slide {slide_number}, {shape_name}, "
                                f"table row {row_index}, cell {cell_index}, "
                                f"paragraph {paragraph_index}"
                            )

            elif getattr(shape, "has_text_frame", False):
                for paragraph_index, paragraph in enumerate(
                    shape.text_frame.paragraphs, start=1
                ):
                    add_paragraph(
                        paragraph,
                        f"slide {slide_number}, {shape_name}, "
                        f"paragraph {paragraph_index}"
                    )

    for slide_number, slide in enumerate(
        presentation.slides, start=1
    ):
        visit_shapes(slide.shapes, slide_number)

    return records


def _locate_pptx_paragraphs_for_phrases(
    paragraph_records,
    phrases
):
    document_words = []
    word_owners = []

    for record_index, record in enumerate(paragraph_records):
        words = _pptx_word_tokens(record["text"])
        document_words.extend(words)
        word_owners.extend([record_index] * len(words))

    selected_indices = set()
    unmatched_phrases = []

    for phrase in phrases:
        phrase_words = _pptx_word_tokens(phrase)

        if not phrase_words:
            continue

        phrase_length = len(phrase_words)
        found = False

        for start_index, first_word in enumerate(document_words):
            if first_word != phrase_words[0]:
                continue

            end_index = start_index + phrase_length

            if document_words[start_index:end_index] == phrase_words:
                found = True
                selected_indices.update(
                    word_owners[start_index:end_index]
                )

        if not found:
            unmatched_phrases.append(phrase)

    return selected_indices, unmatched_phrases


def correct_pptx_by_record_index(
    input_path,
    output_path,
    indexed_replacements
):
    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.exists():
        raise FileNotFoundError(
            f"PowerPoint not found: {input_path}"
        )

    replacements_by_index = {
        int(item["record_index"]): str(
            item["rewritten"]
        ).strip()
        for item in indexed_replacements
        if item.get("rewritten", "").strip()
    }

    if not replacements_by_index:
        raise ValueError(
            "No indexed PowerPoint replacements were provided."
        )

    presentation = Presentation(str(input_path))
    record_index = 0
    replaced_indices = set()

    def replace_paragraph(paragraph, rewritten_text):
        runs = paragraph.runs
        non_empty_runs = [run for run in runs if run.text]

        if non_empty_runs:
            first_run = non_empty_runs[0]
            first_run.text = rewritten_text

            for run in runs:
                if run is not first_run:
                    run.text = ""
        else:
            paragraph.add_run().text = rewritten_text

    def visit_shapes(shapes):
        nonlocal record_index

        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                visit_shapes(shape.shapes)
                continue

            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    for cell in row.cells:
                        for paragraph in cell.text_frame.paragraphs:
                            original_text = "".join(
                                run.text for run in paragraph.runs
                            )

                            if original_text.strip():
                                if record_index in replacements_by_index:
                                    replace_paragraph(
                                        paragraph,
                                        replacements_by_index[record_index]
                                    )
                                    replaced_indices.add(record_index)

                                record_index += 1

            elif getattr(shape, "has_text_frame", False):
                for paragraph in shape.text_frame.paragraphs:
                    original_text = "".join(
                        run.text for run in paragraph.runs
                    )

                    if original_text.strip():
                        if record_index in replacements_by_index:
                            replace_paragraph(
                                paragraph,
                                replacements_by_index[record_index]
                            )
                            replaced_indices.add(record_index)

                        record_index += 1

    for slide in presentation.slides:
        visit_shapes(slide.shapes)

    missing_indices = set(replacements_by_index) - replaced_indices

    if missing_indices:
        raise ValueError(
            "Some selected PowerPoint paragraphs could not be located "
            f"during saving. Record indexes: {sorted(missing_indices)}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(output_path))

    return str(output_path)


# ==========================================
# SELECTIVE CORRECTION
# ==========================================

def selective_correction(request, document_id):
    if request.method != "POST":
        return HttpResponse(
            "Please submit the correction form.",
            status=405
        )

    if request.POST.get("consent") != "yes":
        return HttpResponse(
            "You must give consent before AI correction.",
            status=400
        )

    try:
        document = Document.objects.get(id=document_id)

    except Document.DoesNotExist:
        return HttpResponse("Document not found.", status=404)

    try:
        original_path = Path(document.file.path)

    except (ValueError, AttributeError):
        return HttpResponse(
            "The original document file is unavailable.",
            status=404
        )

    if not original_path.exists():
        return HttpResponse(
            "The original document file could not be found.",
            status=404
        )

    extension = original_path.suffix.lower()

    if extension not in [".pdf", ".docx", ".pptx"]:
        return HttpResponse(
            "Selective correction supports PDF, DOCX and PPTX files.",
            status=400
        )

    results = request.session.get(
        f"plagiarism_results_{document.id}"
    )

    if not isinstance(results, dict):
        return HttpResponse(
            "Plagiarism results were not found. "
            "Please upload and analyze the document again.",
            status=400
        )

    sources = results.get("sources", [])

    if not isinstance(sources, list):
        sources = []

    try:
        replacements = []

        # ======================================
        # PDF CORRECTION - BATCH PROCESSING
        # ======================================

        if extension == ".pdf":
            matching_phrases = (
                _collect_detected_matching_phrases(sources)
            )

            # If the session has no matching phrases, run the checker again.
            # This also refreshes the session with the latest result structure.
            if not matching_phrases:
                print(
                    "PDF CORRECTION: No matching phrases found in saved "
                    "session results. Running plagiarism analysis again.",
                    flush=True
                )

                document_text = document.extracted_text or ""

                if not document_text.strip():
                    return HttpResponse(
                        "The uploaded PDF has no extracted text. "
                        "Please upload and analyze it again.",
                        status=400
                    )

                fresh_results = check_online_plagiarism(document_text)

                if isinstance(fresh_results, dict):
                    fresh_results.setdefault("overall_similarity", 0)
                    fresh_results.setdefault("sources", [])
                    fresh_results.setdefault(
                        "message",
                        "Plagiarism checking completed."
                    )

                    request.session[
                        f"plagiarism_results_{document.id}"
                    ] = fresh_results
                    request.session.modified = True

                    sources = fresh_results.get("sources", [])
                    if not isinstance(sources, list):
                        sources = []

                    matching_phrases = (
                        _collect_detected_matching_phrases(sources)
                    )
                else:
                    sources = []

            print(
                "PDF CORRECTION DIAGNOSTIC:",
                f"sources={len(sources)}, "
                f"matching_phrases={len(matching_phrases)}",
                flush=True
            )

            if not matching_phrases:
                return HttpResponse(
                    "No individual matching phrases were returned by the "
                    "online plagiarism checker. The PDF cannot be selectively "
                    "corrected because no exact matching text was identified. "
                    "Please review the plagiarism report and try another PDF.",
                    status=400
                )

            print(
                f"PDF correction: processing {len(matching_phrases)} "
                "matching phrases in batches.",
                flush=True
            )

            replacements = rewrite_matching_passages_batch(
                matching_phrases,
                batch_size=5
            )

        # ======================================
        # POWERPOINT CORRECTION - BATCH PROCESSING
        # ======================================

        elif extension == ".pptx":
            paragraph_records = get_pptx_paragraph_records(
                original_path
            )

            matching_phrases = (
                _collect_detected_matching_phrases(sources)
            )

            if not matching_phrases:
                return HttpResponse(
                    "The plagiarism results do not contain individual "
                    "matching phrases. Please analyze the presentation again.",
                    status=400
                )

            selected_indices, unmatched_phrases = (
                _locate_pptx_paragraphs_for_phrases(
                    paragraph_records,
                    matching_phrases
                )
            )

            if not selected_indices:
                print(
                    "PPTX MATCH DIAGNOSTIC: no returned phrase matched "
                    "the editable slide-text stream.",
                    flush=True
                )

                print(
                    "PPTX MATCH PHRASE EXAMPLES:",
                    [phrase[:180] for phrase in unmatched_phrases[:5]],
                    flush=True
                )

                return HttpResponse(
                    "The plagiarism checker returned matching phrases, "
                    "but none could be matched to the editable text "
                    "extracted from this presentation. This may happen "
                    "when the match comes from text embedded in an image "
                    "or unsupported PowerPoint content. No file was changed.",
                    status=400
                )

            sorted_indices = sorted(selected_indices)

            original_paragraphs = [
                paragraph_records[index]["text"]
                for index in sorted_indices
            ]

            print(
                f"PPTX correction: processing "
                f"{len(original_paragraphs)} paragraphs in batches.",
                flush=True
            )

            batch_results = rewrite_matching_passages_batch(
                original_paragraphs,
                batch_size=5
            )

            for record_index, result in zip(
                sorted_indices,
                batch_results
            ):
                replacements.append({
                    "record_index": record_index,
                    "original": result["original"],
                    "rewritten": result["rewritten"]
                })

        # ======================================
        # WORD CORRECTION - BATCH PROCESSING
        # ======================================

        else:
            passages = []
            seen_passages = set()

            for source in sources:
                if not isinstance(source, dict):
                    continue

                matched_passages = source.get(
                    "matched_passages", []
                )

                if not isinstance(matched_passages, list):
                    continue

                for passage in matched_passages:
                    if not isinstance(passage, dict):
                        continue

                    original_passage = str(
                        passage.get("document_passage", "") or ""
                    ).strip()

                    if (
                        original_passage
                        and original_passage not in seen_passages
                    ):
                        seen_passages.add(original_passage)
                        passages.append(original_passage)

            if not passages:
                return HttpResponse(
                    "No detected matching passages were found to correct.",
                    status=400
                )

            print(
                f"DOCX correction: processing {len(passages)} "
                "passages in batches.",
                flush=True
            )

            replacements = rewrite_matching_passages_batch(
                passages,
                batch_size=5
            )

        # ======================================
        # VALIDATE REPLACEMENTS
        # ======================================

        if not replacements:
            return HttpResponse(
                "No editable matching passages were found to correct.",
                status=400
            )

        for replacement in replacements:
            if (
                not replacement.get("original")
                or not replacement.get("rewritten")
                or not replacement["rewritten"].strip()
            ):
                raise ValueError(
                    "Gemini returned an incomplete correction. "
                    "Please try again."
                )

        # ======================================
        # CREATE CORRECTED OUTPUT FOLDER
        # ======================================

        corrected_folder = (
            get_media_root() / "corrected_documents"
        )

        corrected_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        # ======================================
        # SAVE CORRECTED PDF
        # ======================================

        if extension == ".pdf":
            corrected_document_path = (
                corrected_folder / f"corrected_{document.id}.pdf"
            )

            correct_pdf(
                original_path,
                corrected_document_path,
                replacements
            )

            if not corrected_document_path.is_file():
                raise FileNotFoundError(
                    "The corrected PDF could not be created."
                )

        # ======================================
        # SAVE CORRECTED DOCX / PPTX
        # ======================================

        else:
            corrected_filename = (
                f"corrected_{document.id}{extension}"
            )

            corrected_document_path = (
                corrected_folder / corrected_filename
            )

            if extension == ".pptx":
                correct_pptx_by_record_index(
                    original_path,
                    corrected_document_path,
                    replacements
                )

            else:
                correct_docx(
                    original_path,
                    corrected_document_path,
                    replacements
                )

            if not corrected_document_path.exists():
                raise FileNotFoundError(
                    "The corrected Office document could not be created."
                )

            # Convert corrected DOCX/PPTX into PDF.
            pdf_path = convert_to_pdf(
                str(corrected_document_path),
                str(corrected_folder)
            )

            if not pdf_path or not Path(pdf_path).exists():
                raise FileNotFoundError(
                    "The corrected document was created, "
                    "but PDF conversion failed."
                )

            expected_pdf = (
                corrected_folder / f"corrected_{document.id}.pdf"
            )

            if Path(pdf_path) != expected_pdf:
                Path(pdf_path).replace(expected_pdf)

        request.session[
            f"corrected_pdf_{document.id}"
        ] = True

        return redirect(
            f"/?document_id={document.id}#plagiarism-results"
        )

    except Exception as e:
        traceback.print_exc()

        return HttpResponse(
            f"Selective correction failed: {e}",
            status=500
        )


# ==========================================
# DOWNLOAD CORRECTED PDF
# ==========================================

def download_corrected_pdf(request, document_id):
    try:
        document = Document.objects.get(id=document_id)

    except Document.DoesNotExist:
        return HttpResponse("Document not found.", status=404)

    pdf_path = (
        get_media_root()
        / "corrected_documents"
        / f"corrected_{document.id}.pdf"
    )

    if not pdf_path.is_file():
        return HttpResponse(
            "Corrected PDF not found. Please generate it first.",
            status=404
        )

    return FileResponse(
        open(pdf_path, "rb"),
        as_attachment=True,
        filename=f"DocuMind_Corrected_{document.id}.pdf",
        content_type="application/pdf"
    )