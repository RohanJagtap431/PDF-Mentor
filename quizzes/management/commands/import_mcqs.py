
import json

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from quizzes.models import Language, Question, Choice


class Command(BaseCommand):

    help = "Import MCQ questions from a JSON file"

    def add_arguments(self, parser):
        parser.add_argument(
            "file_path",
            type=str,
            help="Path of the JSON file"
        )

    def handle(self, *args, **options):

        file_path = Path(options["file_path"])

        if not file_path.exists():
            raise CommandError(f"File not found: {file_path}")

        try:
            with file_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except json.JSONDecodeError as error:
            raise CommandError(f"Invalid JSON: {error}")

        language_slug = data.get("language")
        questions = data.get("questions")

        if not language_slug or not isinstance(questions, list):
            raise CommandError(
                "JSON must contain language and questions."
            )

        language = Language.objects.filter(
            slug=language_slug,
            is_active=True
        ).first()

        if not language:
            raise CommandError(
                f"Active language not found: {language_slug}"
            )

        valid_difficulties = {"easy", "medium", "hard"}

        created_questions = 0
        created_choices = 0

        with transaction.atomic():

            for index, item in enumerate(questions, start=1):

                text = item.get("text")
                explanation = item.get("explanation", "")
                difficulty = item.get("difficulty", "medium")
                choices = item.get("choices")

                if not isinstance(text, str) or not text.strip():
                    raise CommandError(
                        f"Question {index}: text is required."
                    )

                if difficulty not in valid_difficulties:
                    raise CommandError(
                        f"Question {index}: invalid difficulty."
                    )

                if not isinstance(choices, list) or len(choices) < 2:
                    raise CommandError(
                        f"Question {index}: minimum 2 choices required."
                    )

                correct_count = sum(
                    1 for choice in choices
                    if choice.get("is_correct") is True
                )

                if correct_count != 1:
                    raise CommandError(
                        f"Question {index}: exactly one correct answer required."
                    )

                for choice in choices:
                    if (
                        not isinstance(choice.get("text"), str)
                        or not choice["text"].strip()
                        or not isinstance(choice.get("is_correct"), bool)
                    ):
                        raise CommandError(
                            f"Question {index}: invalid choice format."
                        )

                question = Question.objects.create(
                    language=language,
                    text=text.strip(),
                    explanation=explanation,
                    difficulty=difficulty,
                    is_active=True
                )

                Choice.objects.bulk_create([
                    Choice(
                        question=question,
                        text=choice["text"].strip(),
                        is_correct=choice["is_correct"]
                    )
                    for choice in choices
                ])

                created_questions += 1
                created_choices += len(choices)

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully imported {created_questions} questions "
                f"and {created_choices} choices for {language.name}."
            )
        )
