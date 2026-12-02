import re

from django import forms

from apps.content.models import ConsultationRequest


class ConsultationRequestForm(forms.ModelForm):
    privacy_consent = forms.BooleanField(
        required=True,
        label="Shaxsiy ma’lumotlarim bilan bog‘lanish uchun foydalanilishiga roziman.",
    )

    class Meta:
        model = ConsultationRequest
        fields = ("full_name", "email", "phone_number", "message")
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "phone_number": forms.TelInput(attrs={"autocomplete": "tel"}),
            "message": forms.Textarea(attrs={"rows": 5, "maxlength": 2000}),
        }

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Ism kamida 2 ta belgidan iborat bo‘lsin.")
        return name

    def clean_phone_number(self):
        phone_number = self.cleaned_data["phone_number"].strip()
        if phone_number and not re.fullmatch(r"\+[1-9]\d{7,14}", phone_number):
            raise forms.ValidationError(
                "Telefon raqamini xalqaro formatda kiriting, masalan +998901234567."
            )
        return phone_number

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("email") and not cleaned_data.get("phone_number"):
            raise forms.ValidationError("Aloqa uchun email yoki telefon raqamingizni kiriting.")
        return cleaned_data
