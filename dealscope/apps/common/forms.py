from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import UserProfile

User = get_user_model()


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=False)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = ""


class OpenAIKeyForm(forms.ModelForm):
    openai_integration_enabled = forms.BooleanField(
        label="Enable OpenAI integration for this account",
        required=False,
    )
    openai_api_key = forms.CharField(
        label="OpenAI API Key",
        required=False,
        widget=forms.PasswordInput(render_value=True, attrs={"placeholder": "sk-..."}),
    )

    class Meta:
        model = UserProfile
        fields = ["openai_integration_enabled", "openai_api_key"]
