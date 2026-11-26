from django.conf import settings
from django.db import models
from django.utils import timezone


class Language(models.Model):
    """A programming language (C, C++, Python...). Each one has its own MCQ bank."""

    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=60, unique=True)
    icon = models.CharField(
        max_length=60,
        default="bi-code-slash",
        help_text="Bootstrap icon class, e.g. bi-filetype-py, bi-filetype-java",
    )
    color = models.CharField(
        max_length=7,
        default="#635bdb",
        help_text="Hex colour for the card, e.g. #3776ab",
    )
    description = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "Programming Language"
        verbose_name_plural = "Programming Languages"

    def __str__(self):
        return self.name


class Question(models.Model):
    DIFFICULTY_CHOICES = [
        ("easy", "Easy"),
        ("medium", "Medium"),
        ("hard", "Hard"),
    ]

    language = models.ForeignKey(
        Language,
        on_delete=models.CASCADE,
        related_name="questions",
    )
    text = models.TextField()
    explanation = models.TextField(
        blank=True,
        help_text="Shown to the learner after the paper is submitted.",
    )
    difficulty = models.CharField(
        max_length=10,
        choices=DIFFICULTY_CHOICES,
        default="medium",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "MCQ Question"
        verbose_name_plural = "MCQ Questions"

    def __str__(self):
        return self.text[:80]


class Choice(models.Model):
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="choices",
    )
    text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.text


class Battle(models.Model):
    """A 1 vs 1 challenge. Both players get the same 10 questions."""

    STATUS_CHOICES = [
        ("pending", "Waiting for acceptance"),
        ("active", "In progress"),
        ("completed", "Completed"),
        ("declined", "Declined"),
    ]

    language = models.ForeignKey(
        Language,
        on_delete=models.CASCADE,
        related_name="battles",
    )
    challenger = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="battles_sent",
    )
    opponent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="battles_received",
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "1 vs 1 Battle"
        verbose_name_plural = "1 vs 1 Battles"

    def __str__(self):
        return f"{self.challenger} vs {self.opponent} ({self.language})"


class Paper(models.Model):
    """One attempt at a generated 10-question paper (solo or part of a battle)."""

    STATUS_CHOICES = [
        ("in_progress", "In progress"),
        ("completed", "Completed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_papers",
    )
    language = models.ForeignKey(
        Language,
        on_delete=models.CASCADE,
        related_name="papers",
    )
    battle = models.ForeignKey(
        Battle,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="papers",
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="in_progress")
    score = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    @property
    def is_completed(self):
        return self.status == "completed"

    @property
    def duration_seconds(self):
        if self.started_at and self.finished_at:
            return int((self.finished_at - self.started_at).total_seconds())
        return None

    @property
    def duration_display(self):
        seconds = self.duration_seconds
        if seconds is None:
            return "--:--"
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    @property
    def percentage(self):
        if not self.total:
            return 0
        return round(self.score * 100 / self.total)

    def __str__(self):
        return f"{self.user} - {self.language} ({self.score}/{self.total})"


class PaperQuestion(models.Model):
    paper = models.ForeignKey(
        Paper,
        on_delete=models.CASCADE,
        related_name="items",
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="paper_items",
    )
    chosen = models.ForeignKey(
        Choice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_answers",
    )
    is_correct = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["paper", "question"],
                name="unique_question_per_paper",
            )
        ]

    def __str__(self):
        return f"{self.paper_id} - {self.question_id}"