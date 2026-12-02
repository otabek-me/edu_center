import os
import zipfile
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError

MAX_QUIZ_IMPORT_BYTES = 10 * 1024 * 1024
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 1000
MAX_COMPRESSION_RATIO = 100
ALLOWED_EXTENSIONS = {".txt", ".csv", ".pdf", ".docx", ".xlsx"}


def _validate_archive(upload, required_member):
    try:
        with zipfile.ZipFile(upload) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                raise ValidationError("The document contains too many internal files.")
            if sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES:
                raise ValidationError("The expanded document is too large.")
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if path.is_absolute() or ".." in path.parts:
                    raise ValidationError("The document contains an unsafe internal path.")
                if entry.file_size / max(entry.compress_size, 1) > MAX_COMPRESSION_RATIO:
                    raise ValidationError("The document compression ratio is too high.")
            if required_member not in archive.namelist():
                raise ValidationError("The file is not a supported document.")
    except zipfile.BadZipFile as error:
        raise ValidationError("The document archive is invalid.") from error
    finally:
        upload.seek(0)


def validate_quiz_import_file(upload):
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValidationError("Use a TXT, CSV, PDF, DOCX, or XLSX file.")
    if upload.size > MAX_QUIZ_IMPORT_BYTES:
        raise ValidationError("The file must be 10 MB or smaller.")

    upload.seek(0)
    signature = upload.read(8)
    upload.seek(0)
    if extension == ".pdf" and not signature.startswith(b"%PDF-"):
        raise ValidationError("The file contents do not match a PDF document.")
    if extension in {".docx", ".xlsx"}:
        if not signature.startswith(b"PK"):
            raise ValidationError("The file contents do not match an Office document.")
        member = "word/document.xml" if extension == ".docx" else "xl/workbook.xml"
        _validate_archive(upload, member)
    if extension in {".txt", ".csv"}:
        sample = upload.read(min(upload.size, 4096))
        upload.seek(0)
        try:
            sample.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValidationError("Text files must use UTF-8 encoding.") from error
        if b"\x00" in sample:
            raise ValidationError("Text files must not contain binary data.")
