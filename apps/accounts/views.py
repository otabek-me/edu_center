from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django import forms
from django.shortcuts import render

from apps.accounts.models import User


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("full_name", "phone_number", "birth_date", "gender", "address")
        labels = {
            "full_name": "Ism va familiya",
            "phone_number": "Telefon raqami",
            "birth_date": "Tug‘ilgan sana",
            "gender": "Jinsi",
            "address": "Manzil",
        }
        widgets = {
            "birth_date": forms.DateInput(attrs={"type": "date"}),
            "gender": forms.TextInput(),
            "address": forms.TextInput(),
        }


@login_required
def profile(request):
    form = ProfileForm(instance=request.user)
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profil ma’lumotlari saqlandi.")
        else:
            messages.error(request, "Ma’lumotlarni tekshirib, qayta yuboring.")
    return render(request, "accounts/profile.html", {"profile_form": form})
