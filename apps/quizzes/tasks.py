from celery import shared_task

from apps.quizzes.import_services import process_quiz_import


@shared_task
def process_quiz_import_task(import_id):
    return process_quiz_import(import_id)
