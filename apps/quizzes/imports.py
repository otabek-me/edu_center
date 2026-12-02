import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from apps.quizzes.file_validation import (
    MAX_QUIZ_IMPORT_BYTES,
    validate_quiz_import_file,
)

MAX_QUESTIONS_PER_FILE = 500
MAX_EXTRACTED_TEXT_CHARS = 200_000
MAX_OPTIONS = 8
MAX_POINTS = Decimal("999999.99")
QUESTION_HEADER = re.compile(r"^(?:question\s*:|q\d+[.)]\s*)(.*)$", re.IGNORECASE)
CHOICE_LINE = re.compile(r"^([A-H])[\).]\s*(.+)$", re.IGNORECASE)


class QuizImportError(Exception):
    pass


@dataclass(frozen=True)
class ParsedChoice:
    label: str
    text: str


@dataclass(frozen=True)
class ParsedQuestion:
    prompt: str
    choices: tuple[ParsedChoice, ...]
    correct_labels: frozenset[str]
    points: Decimal
    explanation: str

    @property
    def question_type(self):
        return "multiple_choice" if len(self.correct_labels) > 1 else "single_choice"


def _points(value, row_number):
    try:
        points = Decimal(str(value).strip() or "1")
    except InvalidOperation as error:
        raise QuizImportError(f"Row {row_number}: points must be a number.") from error
    if not points.is_finite() or points <= 0 or points > MAX_POINTS:
        raise QuizImportError(f"Row {row_number}: points are outside the allowed range.")
    try:
        return points.quantize(Decimal("0.01"))
    except InvalidOperation as error:
        raise QuizImportError(f"Row {row_number}: points are outside the allowed range.") from error


def _make_question(prompt, choices, correct, points, explanation, row_number):
    prompt = prompt.strip()
    if not prompt or len(prompt) > 10_000:
        raise QuizImportError(f"Row {row_number}: question text is empty or too long.")
    if len(choices) < 2 or len(choices) > MAX_OPTIONS:
        raise QuizImportError(f"Row {row_number}: provide between 2 and 8 choices.")
    if any(not choice.text.strip() or len(choice.text) > 1000 for choice in choices):
        raise QuizImportError(f"Row {row_number}: a choice is empty or too long.")
    labels = {choice.label for choice in choices}
    correct_labels = frozenset(correct)
    if not correct_labels or not correct_labels <= labels:
        raise QuizImportError(f"Row {row_number}: correct must name an existing choice.")
    if len(explanation) > 10_000:
        raise QuizImportError(f"Row {row_number}: explanation is too long.")
    return ParsedQuestion(
        prompt=prompt,
        choices=tuple(choices),
        correct_labels=correct_labels,
        points=_points(points, row_number),
        explanation=explanation.strip(),
    )


def _answer_labels(value, row_number):
    labels = {label.upper() for label in re.split(r"[\s,;]+", str(value).strip()) if label}
    if any(not re.fullmatch(r"[A-H]", label) for label in labels):
        raise QuizImportError(f"Row {row_number}: correct must use choice labels A through H.")
    return labels


def _parse_table_rows(rows):
    iterator = iter(rows)
    try:
        header = next(iterator)
    except StopIteration as error:
        raise QuizImportError("The table has no header row.") from error
    normalized_header = [str(value or "").strip().lower() for value in header]
    if len(normalized_header) != len(set(normalized_header)) or "question" not in normalized_header:
        raise QuizImportError("The table needs unique column names and a question column.")
    allowed = {"question", "correct", "points", "explanation"} | {
        f"option_{chr(ord('a') + index)}" for index in range(MAX_OPTIONS)
    }
    unknown = set(normalized_header) - allowed
    if unknown:
        raise QuizImportError(f"Unknown table columns: {', '.join(sorted(unknown))}.")
    if "correct" not in normalized_header:
        raise QuizImportError("The table needs a correct column.")

    parsed = []
    for row_number, values in enumerate(iterator, start=2):
        if row_number > MAX_QUESTIONS_PER_FILE + 1:
            raise QuizImportError(f"A file may contain at most {MAX_QUESTIONS_PER_FILE} questions.")
        row = dict(zip(normalized_header, values))
        if not any(str(value or "").strip() for value in row.values()):
            continue
        choices = [
            ParsedChoice(
                label=chr(ord("A") + index),
                text=str(row.get(f"option_{chr(ord('a') + index)}") or "").strip(),
            )
            for index in range(MAX_OPTIONS)
            if str(row.get(f"option_{chr(ord('a') + index)}") or "").strip()
        ]
        parsed.append(
            _make_question(
                row.get("question", ""),
                choices,
                _answer_labels(row.get("correct", ""), row_number),
                row.get("points", "1"),
                str(row.get("explanation") or ""),
                row_number,
            )
        )
    if not parsed:
        raise QuizImportError("No questions were found in the table.")
    return parsed


def _parse_text(text):
    if len(text) > MAX_EXTRACTED_TEXT_CHARS:
        raise QuizImportError("The extracted text is too long to process.")
    parsed = []
    current = None

    def finish_question(row_number):
        if current is None:
            return
        choices = [
            ParsedChoice(label=label, text=choice_text)
            for label, choice_text in current["choices"].items()
        ]
        parsed.append(
            _make_question(
                current["prompt"],
                choices,
                current["correct"],
                current["points"],
                current["explanation"],
                row_number,
            )
        )
        if len(parsed) > MAX_QUESTIONS_PER_FILE:
            raise QuizImportError(f"A file may contain at most {MAX_QUESTIONS_PER_FILE} questions.")

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        question_match = QUESTION_HEADER.match(line)
        if question_match:
            finish_question(line_number)
            current = {
                "prompt": question_match.group(1).strip(),
                "choices": {},
                "correct": set(),
                "points": "1",
                "explanation": "",
                "section": "prompt",
            }
            continue
        if current is None:
            raise QuizImportError(f"Line {line_number}: expected a Question: heading.")

        choice_match = CHOICE_LINE.match(line)
        if choice_match:
            if current["section"] in {"answer", "explanation"}:
                raise QuizImportError(f"Line {line_number}: choices must precede Answer:.")
            label = choice_match.group(1).upper()
            if label in current["choices"]:
                raise QuizImportError(f"Line {line_number}: duplicate choice {label}.")
            current["choices"][label] = choice_match.group(2).strip()
            current["section"] = "choices"
            continue
        if line.lower().startswith("answer:"):
            if current["section"] in {"answer", "explanation"}:
                raise QuizImportError(f"Line {line_number}: duplicate Answer: line.")
            current["correct"] = _answer_labels(line.partition(":")[2], line_number)
            current["section"] = "answer"
            continue
        if line.lower().startswith("points:"):
            current["points"] = line.partition(":")[2].strip()
            continue
        if line.lower().startswith("explanation:"):
            current["explanation"] = line.partition(":")[2].strip()
            current["section"] = "explanation"
            continue

        if current["section"] == "prompt":
            current["prompt"] = f"{current['prompt']} {line}".strip()
        elif current["section"] == "choices" and current["choices"]:
            last_label = next(reversed(current["choices"]))
            current["choices"][last_label] = f"{current['choices'][last_label]} {line}".strip()
        elif current["section"] == "explanation":
            current["explanation"] = f"{current['explanation']} {line}".strip()
        else:
            raise QuizImportError(f"Line {line_number}: unrecognized question data.")

    finish_question(len(text.splitlines()) + 1)
    if not parsed:
        raise QuizImportError("No questions were found in the document.")
    return parsed


def _extract_document_text(data, extension):
    try:
        if extension == ".pdf":
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise QuizImportError("Password-protected PDF files are not supported.")
            if len(reader.pages) > 100:
                raise QuizImportError("PDF files may contain at most 100 pages.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            document = Document(io.BytesIO(data))
            text_parts = [paragraph.text for paragraph in document.paragraphs]
            text_parts.extend(
                cell.text for table in document.tables for row in table.rows for cell in row.cells
            )
            text = "\n".join(text_parts)
    except QuizImportError:
        raise
    except Exception as error:
        raise QuizImportError("The document could not be read.") from error
    if not text.strip():
        raise QuizImportError("No text could be extracted from the document.")
    return text


def parse_quiz_import(upload):
    try:
        validate_quiz_import_file(upload)
    except ValidationError as error:
        raise QuizImportError("; ".join(error.messages)) from error
    upload.seek(0)
    data = upload.read(MAX_QUIZ_IMPORT_BYTES + 1)
    if len(data) > MAX_QUIZ_IMPORT_BYTES:
        raise QuizImportError("The file must be 10 MB or smaller.")
    extension = upload.name.rsplit(".", 1)[-1].lower()

    if extension == "csv":
        try:
            text = data.decode("utf-8-sig")
            return _parse_table_rows(csv.reader(io.StringIO(text)))
        except UnicodeDecodeError as error:
            raise QuizImportError("CSV files must use UTF-8 encoding.") from error
        except csv.Error as error:
            raise QuizImportError("The CSV table is malformed.") from error
    if extension == "xlsx":
        try:
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                worksheet = workbook.worksheets[0]
                return _parse_table_rows(worksheet.iter_rows(values_only=True))
            finally:
                workbook.close()
        except QuizImportError:
            raise
        except Exception as error:
            raise QuizImportError("The spreadsheet could not be read.") from error
    if extension in {"txt"}:
        try:
            return _parse_text(data.decode("utf-8-sig"))
        except UnicodeDecodeError as error:
            raise QuizImportError("Text files must use UTF-8 encoding.") from error
    text = _extract_document_text(data, f".{extension}")
    return _parse_text(text)
