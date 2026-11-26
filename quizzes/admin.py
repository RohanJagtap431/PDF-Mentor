from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.forms.models import BaseInlineFormSet

from .models import Language, Question, Choice, Battle, Paper


class ChoiceFormSet(BaseInlineFormSet):
    """Makes sure every MCQ has at least 2 options and exactly one correct answer."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        filled = [
            f for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("text")
        ]
        if len(filled) < 2:
            raise ValidationError("Add at least 2 choices.")

        correct = sum(1 for f in filled if f.cleaned_data.get("is_correct"))
        if correct != 1:
            raise ValidationError("Exactly one choice must be marked as correct.")


class ChoiceInline(admin.TabularInline):
    model = Choice
    formset = ChoiceFormSet
    extra = 4


@admin.register(Language)
class LanguageAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "question_total", "is_active", "order")
    list_editable = ("is_active", "order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_question_count=Count("questions"))

    @admin.display(description="Questions")
    def question_total(self, obj):
        return obj._question_count


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("short_text", "language", "difficulty", "is_active")
    list_filter = ("language", "difficulty", "is_active")
    list_editable = ("is_active",)
    search_fields = ("text",)
    list_per_page = 50
    inlines = [ChoiceInline]

    @admin.display(description="Question")
    def short_text(self, obj):
        return obj.text[:90]


@admin.register(Battle)
class BattleAdmin(admin.ModelAdmin):
    list_display = ("challenger", "opponent", "language", "status", "created_at")
    list_filter = ("status", "language")

    def has_add_permission(self, request):
        return False


@admin.register(Paper)
class PaperAdmin(admin.ModelAdmin):
    list_display = ("user", "language", "score", "total", "status", "battle", "started_at")
    list_filter = ("status", "language")

    def has_add_permission(self, request):
        return False