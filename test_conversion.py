
from pathlib import Path
from docx import Document
from pptx import Presentation

from detector.utils import convert_to_pdf

BASE_DIR = Path(__file__).resolve().parent
TEST_DIR = BASE_DIR / "conversion_test"

TEST_DIR.mkdir(exist_ok=True)

# =====================================
# CREATE SAMPLE WORD DOCUMENT
# =====================================

docx_file = TEST_DIR / "sample.docx"

doc = Document()
doc.add_heading("DocuMind AI Test", 0)
doc.add_paragraph(
    "This is a test document for PDF conversion."
)
doc.save(docx_file)

# =====================================
# CREATE SAMPLE POWERPOINT
# =====================================

pptx_file = TEST_DIR / "sample.pptx"

presentation = Presentation()

slide = presentation.slides.add_slide(
    presentation.slide_layouts[1]
)

slide.shapes.title.text = "DocuMind AI Test"

slide.placeholders[1].text = (
    "This is a test PowerPoint slide."
)

presentation.save(pptx_file)

# =====================================
# CONVERT BOTH FILES TO PDF
# =====================================

output_folder = TEST_DIR / "converted"

for file in [docx_file, pptx_file]:

    try:

        pdf_file = convert_to_pdf(
            str(file),
            str(output_folder)
        )

        print(
            f"SUCCESS: {file.name} converted to "
            f"{Path(pdf_file).name}"
        )

    except Exception as error:

        print(
            f"FAILED: {file.name}: {error}"
        )
