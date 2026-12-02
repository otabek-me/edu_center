import re

from django import forms

from apps.accounts.models import User


class StudentSignupForm(forms.Form):
    full_name = forms.CharField(max_length=180, label="To‘liq ism")
    phone_number = forms.CharField(max_length=20, label="Telefon raqami")
    parent_name = forms.CharField(max_length=180, required=False, label="Ota-ona ismi")
    parent_phone = forms.CharField(max_length=20, required=False, label="Ota-ona telefoni")

    def clean_phone_number(self):
        phone_number = self.cleaned_data["phone_number"].strip()
        if not re.fullmatch(r"\+[1-9]\d{7,14}", phone_number):
            raise forms.ValidationError(
                "Telefon raqamini xalqaro formatda kiriting, masalan +998901234567."
            )
        if User.objects.filter(phone_number=phone_number).exists():
            raise forms.ValidationError("Bu telefon raqami allaqachon ro‘yxatdan o‘tgan.")
        return phone_number

    def signup(self, request, user):
        user.full_name = self.cleaned_data["full_name"].strip()
        user.phone_number = self.cleaned_data["phone_number"].strip()
        user.save(update_fields=["full_name", "phone_number", "updated_at"])
        profile = user.student_profile
        profile.parent_name = self.cleaned_data["parent_name"].strip()
        profile.parent_phone = self.cleaned_data["parent_phone"].strip()
        profile.save(update_fields=["parent_name", "parent_phone", "updated_at"])
