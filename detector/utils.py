
import subprocess
import os
import tempfile

import pymupdf
from docx import Document as DocxDocument
from pptx import Presentation
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion


# ==========================================
# LIBREOFFICE CONFIGURATION
# ==========================================

LIBREOFFICE_PATH = (
    r"C:\Program Files\LibreOffice\program\soffice.exe"
)


# ==========================================
# EXTRACT TEXT FROM DOCUMENTS
# ==========================================

def extract_text(file_path):

    extension = Path(file_path).suffix.lower()
    text = ""

    if extension == ".pdf":

        pdf = pymupdf.open(file_path)

        for page in pdf:
            text += page.get_text() + "\n"

        pdf.close()

    elif extension == ".docx":

        document = DocxDocument(file_path)

        for paragraph in document.paragraphs:
            text += paragraph.text + "\n"

        for table in document.tables:

            for row in table.rows:

                for cell in row.cells:
                    text += cell.text + " "

                text += "\n"

    elif extension == ".pptx":

        presentation = Presentation(file_path)

        for slide_number, slide in enumerate(
            presentation.slides, start=1
        ):

            text += f"\nSlide {slide_number}\n"

            for shape in slide.shapes:

                if shape.has_text_frame:
                    text += shape.text + "\n"

                if shape.has_table:

                    for row in shape.table.rows:

                        for cell in row.cells:
                            text += cell.text + " "

                        text += "\n"

    else:
        raise ValueError("Unsupported file format")

    return text.strip()


# ==========================================
# COMPARE DOCUMENTS
# ==========================================

def compare_documents(new_text, existing_documents):

    if not new_text or not new_text.strip():
        return []

    documents = [
        doc for doc in existing_documents
        if doc.extracted_text and doc.extracted_text.strip()
    ]

    if not documents:
        return []

    # Prepare uploaded document and previously stored documents

    texts = [new_text] + [
        doc.extracted_text for doc in documents
    ]

    try:

        # Combine word-level and character-level comparison

        vectorizer = FeatureUnion([
            (
                "word",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    lowercase=True,
                    strip_accents="unicode",
                    sublinear_tf=True
                )
            ),
            (
                "character",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    lowercase=True,
                    strip_accents="unicode",
                    sublinear_tf=True,
                    max_features=50000
                )
            )
        ])

        tfidf_matrix = vectorizer.fit_transform(texts)

        similarity_scores = cosine_similarity(
            tfidf_matrix[0:1],
            tfidf_matrix[1:]
        )[0]

        results = []

        for document, score in zip(
            documents, similarity_scores
        ):

            percentage = round(float(score) * 100, 2)

            results.append({
                "title": document.title,
                "similarity": percentage
            })

        # Highest similarity first

        results.sort(
            key=lambda item: item["similarity"],
            reverse=True
        )

        return results

    except ValueError:
        return []


# ==========================================
# CONVERT DOCX / PPTX TO PDF
# ==========================================

def convert_to_pdf(input_file, output_folder):

    """
    Convert DOCX or PPTX files into PDF
    using LibreOffice.

    The original document remains unchanged.
    """

    input_file = os.path.abspath(input_file)
    output_folder = os.path.abspath(output_folder)

    if not os.path.exists(input_file):
        raise FileNotFoundError(
            f"Input file not found: {input_file}"
        )

    if not os.path.exists(LIBREOFFICE_PATH):
        raise FileNotFoundError(
            "LibreOffice was not found. Check its installation path."
        )

    extension = Path(input_file).suffix.lower()

    if extension not in [".docx", ".pptx"]:
        raise ValueError(
            "Only DOCX and PPTX files can be converted using this function."
        )

    os.makedirs(output_folder, exist_ok=True)

    # Use a separate LibreOffice profile to avoid
    # conflicts with an already running LibreOffice instance.

    with tempfile.TemporaryDirectory() as temp_profile:

        command = [
            LIBREOFFICE_PATH,
            "-env:UserInstallation="
            + Path(temp_profile).as_uri(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            output_folder,
            input_file
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=120
        )

    output_file = os.path.join(
        output_folder,
        Path(input_file).stem + ".pdf"
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr
            or result.stdout
            or "LibreOffice PDF conversion failed."
        )

    if not os.path.exists(output_file): 
        raise FileNotFoundError(
            "Converted PDF was not created. "
            f"LibreOffice output: {result.stdout}"
        )

    return output_file
