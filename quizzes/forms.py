from django import forms

from .models import Language


class BattleCreateForm(forms.Form):
    language = forms.ModelChoiceField(
        queryset=Language.objects.filter(is_active=True),
        empty_label="Choose a language",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    opponent_mobile = forms.CharField(
        min_length=10,
        max_length=10,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Opponent's 10-digit mobile number",
            "inputmode": "numeric",
        }),
    )