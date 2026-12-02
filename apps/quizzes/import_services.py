import logging

from django.db import transaction
from django.utils import timezone

from apps.quizzes.imports import QuizImportError, parse_quiz_import
from apps.quizzes.models import Choice, Question, Quiz, QuizImport

logger = logging.getLogger(__name__)


def _set_import_failed(import_id, message):
    with transaction.atomic():
        quiz_import = QuizImport.objects.select_for_update().get(pk=import_id)
        quiz_import.status = QuizImport.Status.FAILED
        quiz_import.error_message = message
        quiz_import.finished_at = timezone.now()
        quiz_import.save(update_fields=["status", "error_message", "finished_at", "updated_at"])


def _create_draft_questions(quiz, parsed_questions):
    first_position = (
        quiz.questions.order_by("-position").values_list("position", flat=True).first() or 0
    ) + 1
    if first_position + len(parsed_questions) - 1 > 32767:
        raise QuizImportError("The quiz has reached its maximum number of questions.")

    for offset, parsed_question in enumerate(parsed_questions):
        question = Question.objects.create(
            quiz=quiz,
            question_type=parsed_question.question_type,
            prompt=parsed_question.prompt,
            explanation=parsed_question.explanation,
            points=parsed_question.points,
            position=first_position + offset,
        )
        Choice.objects.bulk_create(
            [
                Choice(
                    question=question,
                    text=choice.text,
                    is_correct=choice.label in parsed_question.correct_labels,
                    position=index,
                )
                for index, choice in enumerate(parsed_question.choices, start=1)
            ]
        )


def process_quiz_import(import_id):
    if not QuizImport.objects.filter(pk=import_id).exists():
        raise QuizImport.DoesNotExist(f"Quiz import {import_id} does not exist.")

    try:
        with transaction.atomic():
            quiz_import = QuizImport.objects.select_for_update().get(pk=import_id)
            if quiz_import.status != QuizImport.Status.PENDING:
                return quiz_import.status
            quiz_import.status = QuizImport.Status.PROCESSING
            quiz_import.error_message = ""
            quiz_import.started_at = timezone.now()
            quiz_import.finished_at = None
            quiz_import.save(
                update_fields=[
                    "status",
                    "error_message",
                    "started_at",
                    "finished_at",
                    "updated_at",
                ]
            )
            with quiz_import.source_file.open("rb") as upload:
                parsed_questions = parse_quiz_import(upload)
            quiz = Quiz.objects.select_for_update().get(pk=quiz_import.quiz_id)
            if quiz.status != Quiz.Status.DRAFT:
                raise QuizImportError("Questions can only be imported into a draft quiz.")
            _create_draft_questions(quiz, parsed_questions)
            quiz_import.status = QuizImport.Status.NEEDS_REVIEW
            quiz_import.parsed_question_count = len(parsed_questions)
            quiz_import.error_message = ""
            quiz_import.finished_at = timezone.now()
            quiz_import.save(
                update_fields=[
                    "status",
                    "parsed_question_count",
                    "error_message",
                    "finished_at",
                    "updated_at",
                ]
            )
            return QuizImport.Status.NEEDS_REVIEW
    except QuizImportError as error:
        _set_import_failed(import_id, str(error))
        return QuizImport.Status.FAILED
    except Exception:
        _set_import_failed(import_id, "Unexpected parser error; see worker logs.")
        logger.exception("Unexpected error while processing quiz import %s", import_id)
        raise
