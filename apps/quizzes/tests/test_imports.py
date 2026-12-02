import csv
import io
import zipfile
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from docx import Document
from openpyxl import Workbook

from apps.quizzes.admin import QuizImportAdmin
from apps.quizzes.file_validation import validate_quiz_import_file
from apps.quizzes.import_services import process_quiz_import
from apps.quizzes.imports import QuizImportError, parse_quiz_import
from apps.quizzes.models import Choice, Question, Quiz, QuizImport

TEXT_QUESTION = (
    "Question: What is 2 + 2?\n"
    "A) Four\n"
    "B) Five\n"
    "Answer: A\n"
    "Points: 2\n"
    "Explanation: Add the values.\n"
)


def _upload(name, content):
    return SimpleUploadedFile(name, content.encode("utf-8"))


def _pdf_with_text(text):
    lines = [
        line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        for line in text.splitlines()
    ]
    stream = (
        "BT /F1 12 Tf 14 TL 72 720 Td\n" + "\n".join(f"({line}) Tj T*" for line in lines) + "\nET"
    ).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def test_parse_text_csv_xlsx_docx_and_pdf():
    text = parse_quiz_import(_upload("questions.txt", TEXT_QUESTION))
    assert text[0].prompt == "What is 2 + 2?"
    assert text[0].points == Decimal("2.00")
    assert text[0].correct_labels == {"A"}

    csv_content = io.StringIO()
    writer = csv.writer(csv_content)
    writer.writerow(["question", "option_a", "option_b", "correct"])
    writer.writerow(["What is 2 + 2?", "Four", "Five", "A"])
    assert parse_quiz_import(_upload("questions.csv", csv_content.getvalue()))[0].prompt == (
        "What is 2 + 2?"
    )

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["question", "option_a", "option_b", "correct"])
    worksheet.append(["What is 2 + 2?", "Four", "Five", "A"])
    workbook_content = io.BytesIO()
    workbook.save(workbook_content)
    xlsx = SimpleUploadedFile("questions.xlsx", workbook_content.getvalue())
    assert parse_quiz_import(xlsx)[0].choices[0].text == "Four"

    document = Document()
    for line in TEXT_QUESTION.splitlines():
        document.add_paragraph(line)
    docx_content = io.BytesIO()
    document.save(docx_content)
    docx = SimpleUploadedFile("questions.docx", docx_content.getvalue())
    assert parse_quiz_import(docx)[0].correct_labels == {"A"}

    pdf = SimpleUploadedFile("questions.pdf", _pdf_with_text(TEXT_QUESTION))
    assert parse_quiz_import(pdf)[0].prompt == "What is 2 + 2?"


def test_validation_rejects_bad_extensions_signatures_encodings_and_archives():
    with pytest.raises(ValidationError, match="TXT, CSV, PDF"):
        validate_quiz_import_file(_upload("questions.exe", "data"))

    with pytest.raises(ValidationError, match="do not match a PDF"):
        validate_quiz_import_file(SimpleUploadedFile("questions.pdf", b"not a pdf"))

    with pytest.raises(ValidationError, match="UTF-8"):
        validate_quiz_import_file(SimpleUploadedFile("questions.csv", b"\xff"))

    archive_content = io.BytesIO()
    with zipfile.ZipFile(archive_content, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"a" * 50_000)
    with pytest.raises(ValidationError, match="compression ratio"):
        validate_quiz_import_file(SimpleUploadedFile("questions.docx", archive_content.getvalue()))


def test_validation_rejects_unsafe_archive_paths():
    archive_content = io.BytesIO()
    with zipfile.ZipFile(archive_content, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"<document />")
        archive.writestr("../outside.txt", b"unsafe")

    with pytest.raises(ValidationError, match="unsafe internal path"):
        validate_quiz_import_file(SimpleUploadedFile("questions.docx", archive_content.getvalue()))


def test_parser_rejects_missing_correct_choice():
    with pytest.raises(QuizImportError, match="correct must name an existing choice"):
        parse_quiz_import(
            _upload(
                "questions.txt",
                "Question: Question\nA) One\nB) Two\nAnswer: C\n",
            )
        )


@pytest.mark.django_db
def test_import_creates_draft_questions_and_is_idempotent(tmp_path):
    quiz = Quiz.objects.create(title="Import quiz", slug="import-quiz")

    with override_settings(MEDIA_ROOT=tmp_path):
        quiz_import = QuizImport.objects.create(
            quiz=quiz,
            source_file=_upload("questions.txt", TEXT_QUESTION),
        )

        assert process_quiz_import(quiz_import.pk) == QuizImport.Status.NEEDS_REVIEW
        assert process_quiz_import(quiz_import.pk) == QuizImport.Status.NEEDS_REVIEW

    quiz_import.refresh_from_db()
    question = Question.objects.get(quiz=quiz)
    choices = list(Choice.objects.filter(question=question).order_by("position"))
    assert quiz_import.parsed_question_count == 1
    assert quiz_import.error_message == ""
    assert question.question_type == Question.Type.SINGLE_CHOICE
    assert [choice.is_correct for choice in choices] == [True, False]


@pytest.mark.django_db
def test_failed_import_records_error_without_creating_partial_questions(tmp_path):
    quiz = Quiz.objects.create(title="Failed import quiz", slug="failed-import-quiz")

    with override_settings(MEDIA_ROOT=tmp_path):
        quiz_import = QuizImport.objects.create(
            quiz=quiz,
            source_file=_upload("questions.txt", "This is not a question."),
        )

        assert process_quiz_import(quiz_import.pk) == QuizImport.Status.FAILED

    quiz_import.refresh_from_db()
    assert quiz_import.error_message
    assert not Question.objects.filter(quiz=quiz).exists()


@pytest.mark.django_db
def test_admin_retry_resets_and_queues_only_failed_imports(tmp_path, monkeypatch):
    quiz = Quiz.objects.create(title="Retry quiz", slug="retry-quiz")
    admin_view = QuizImportAdmin(QuizImport, admin.site)
    admin_view.message_user = Mock()
    callbacks = []
    monkeypatch.setattr("apps.quizzes.admin.transaction.on_commit", callbacks.append)

    with override_settings(MEDIA_ROOT=tmp_path):
        failed_import = QuizImport.objects.create(
            quiz=quiz,
            source_file=_upload("questions.txt", TEXT_QUESTION),
            status=QuizImport.Status.FAILED,
            error_message="Previous parse failed.",
            parsed_question_count=1,
        )
        pending_import = QuizImport.objects.create(
            quiz=quiz,
            source_file=_upload("pending.txt", TEXT_QUESTION),
        )
        selected = QuizImport.objects.filter(pk__in=[failed_import.pk, pending_import.pk])
        admin_view.retry_failed_imports(SimpleNamespace(), selected)

        failed_import.refresh_from_db()
        pending_import.refresh_from_db()
        assert failed_import.status == QuizImport.Status.PENDING
        assert failed_import.error_message == ""
        assert failed_import.parsed_question_count == 0
        assert pending_import.status == QuizImport.Status.PENDING
        assert len(callbacks) == 1

        with patch("apps.quizzes.admin.process_quiz_import_task.delay") as enqueue:
            callbacks[0]()

    enqueue.assert_called_once_with(failed_import.pk)
