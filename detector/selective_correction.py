
from pathlib import Path
from docx import Document as DocxDocument
from pptx import Presentation


def prepare_replacements(replacements):
    """Validate and remove duplicate replacements."""

    prepared = []
    seen = set()

    for item in replacements:
        original = item.get("original", "").strip()
        rewritten = item.get("rewritten", "").strip()

        if not original or not rewritten:
            continue

        if original == rewritten or original in seen:
            continue

        seen.add(original)

        prepared.append({
            "original": original,
            "rewritten": rewritten
        })

    prepared.sort(
        key=lambda item: len(item["original"]),
        reverse=True
    )

    return prepared


def replace_in_runs(runs, original, rewritten):
    """Replace text across multiple runs while preserving formatting."""

    if not runs:
        return False

    full_text = "".join(run.text for run in runs)
    start = full_text.find(original)

    if start == -1:
        return False

    end = start + len(original)

    positions = []
    current_position = 0

    for run in runs:
        run_start = current_position
        run_end = run_start + len(run.text)

        positions.append((run_start, run_end))
        current_position = run_end

    start_index = None
    end_index = None

    for index, (run_start, run_end) in enumerate(positions):
        if start_index is None and run_start <= start < run_end:
            start_index = index

        if run_start < end <= run_end:
            end_index = index
            break

    if start_index is None or end_index is None:
        return False

    start_run = runs[start_index]
    end_run = runs[end_index]

    start_offset = start - positions[start_index][0]
    end_offset = end - positions[end_index][0]

    if start_index == end_index:
        start_run.text = (
            start_run.text[:start_offset]
            + rewritten
            + start_run.text[end_offset:]
        )
    else:
        start_run.text = (
            start_run.text[:start_offset]
            + rewritten
        )

        for index in range(start_index + 1, end_index):
            runs[index].text = ""

        end_run.text = end_run.text[end_offset:]

    return True


def replace_in_paragraph(paragraph, replacements):
    """Apply replacements to one paragraph."""

    changed = False

    for item in replacements:
        if replace_in_runs(
            paragraph.runs,
            item["original"],
            item["rewritten"]
        ):
            changed = True

    return changed


def replace_in_docx_table(table, replacements):
    """Replace matching phrases inside Word tables."""

    changed = False

    for row in table.rows:
        for cell in row.cells:

            for paragraph in cell.paragraphs:
                if replace_in_paragraph(paragraph, replacements):
                    changed = True

            for nested_table in cell.tables:
                if replace_in_docx_table(nested_table, replacements):
                    changed = True

    return changed


def correct_docx(input_path, output_path, replacements):
    """Create a corrected DOCX copy."""

    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Original DOCX not found: {input_path}"
        )

    if input_path.suffix.lower() != ".docx":
        raise ValueError("Input file must be DOCX.")

    replacements = prepare_replacements(replacements)

    if not replacements:
        raise ValueError("No valid text replacements were provided.")

    document = DocxDocument(str(input_path))
    changed = False

    for paragraph in document.paragraphs:
        if replace_in_paragraph(paragraph, replacements):
            changed = True

    for table in document.tables:
        if replace_in_docx_table(table, replacements):
            changed = True

    for section in document.sections:

        for paragraph in section.header.paragraphs:
            if replace_in_paragraph(paragraph, replacements):
                changed = True

        for table in section.header.tables:
            if replace_in_docx_table(table, replacements):
                changed = True

        for paragraph in section.footer.paragraphs:
            if replace_in_paragraph(paragraph, replacements):
                changed = True

        for table in section.footer.tables:
            if replace_in_docx_table(table, replacements):
                changed = True

    if not changed:
        raise ValueError(
            "None of the detected matching phrases "
            "could be found in the DOCX document."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))

    return str(output_path)


def correct_pptx(input_path, output_path, replacements):
    """Create a corrected PPTX copy."""

    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Original PPTX not found: {input_path}"
        )

    if input_path.suffix.lower() != ".pptx":
        raise ValueError("Input file must be PPTX.")

    replacements = prepare_replacements(replacements)

    if not replacements:
        raise ValueError("No valid text replacements were provided.")

    presentation = Presentation(str(input_path))
    changed = False

    for slide in presentation.slides:
        for shape in slide.shapes:

            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    if replace_in_paragraph(paragraph, replacements):
                        changed = True

            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for paragraph in cell.text_frame.paragraphs:
                            if replace_in_paragraph(
                                paragraph,
                                replacements
                            ):
                                changed = True

    if not changed:
        raise ValueError(
            "None of the detected matching phrases "
            "could be found in the PPTX presentation."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(output_path))

    return str(output_path)


def correct_pdf(input_path, output_path, replacements):
    """
    Create a corrected PDF copy using PyMuPDF.

    Matching text is redacted and rewritten text is inserted
    into approximately the same position.

    Best suited to text-based PDFs, not scanned image-only PDFs.
    """

    try:
        import fitz
    except ImportError:
        raise ImportError(
            "PDF correction requires PyMuPDF. "
            "Install it using: pip install pymupdf"
        )

    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Original PDF not found: {input_path}"
        )

    if input_path.suffix.lower() != ".pdf":
        raise ValueError("Input file must be PDF.")

    replacements = prepare_replacements(replacements)

    if not replacements:
        raise ValueError("No valid text replacements were provided.")

    pdf = fitz.open(str(input_path))

    changes_by_page = {}
    changed = False

    try:
        # Find all matching passages before modifying the PDF.
        for page_number, page in enumerate(pdf):

            page_changes = []
            occupied_rectangles = []

            for item in replacements:

                rectangles = page.search_for(item["original"])

                for rect in rectangles:

                    # Avoid replacing overlapping matches twice.
                    if any(
                        rect.intersects(existing)
                        for existing in occupied_rectangles
                    ):
                        continue

                    page_changes.append({
                        "rect": rect,
                        "rewritten": item["rewritten"]
                    })

                    occupied_rectangles.append(rect)
                    changed = True

            if page_changes:
                changes_by_page[page_number] = page_changes

        if not changed:
            raise ValueError(
                "None of the detected matching phrases "
                "could be found in the PDF. "
                "The PDF may be scanned or contain different text."
            )

        # First remove all matching original passages.
        for page_number, page_changes in changes_by_page.items():

            page = pdf[page_number]

            for item in page_changes:
                page.add_redact_annot(
                    item["rect"],
                    fill=(1, 1, 1)
                )

            page.apply_redactions()

        # Then insert the rewritten passages.
        for page_number, page_changes in changes_by_page.items():

            page = pdf[page_number]

            for item in page_changes:

                rect = item["rect"]
                rewritten = item["rewritten"]

                inserted = False

                # Try progressively smaller font sizes.
                for font_size in (10, 9, 8, 7, 6, 5):

                    result = page.insert_textbox(
                        rect,
                        rewritten,
                        fontsize=font_size,
                        fontname="helv",
                        color=(0, 0, 0),
                        align=0
                    )

                    if result >= 0:
                        inserted = True
                        break

                if not inserted:
                    raise ValueError(
                        "Rewritten text could not fit in its "
                        "original PDF space. Try a shorter "
                        "rewritten passage."
                    )

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        pdf.save(str(output_path), garbage=4, deflate=True)

    finally:
        pdf.close()

    return str(output_path)
