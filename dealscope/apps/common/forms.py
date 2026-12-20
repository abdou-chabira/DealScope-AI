from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

User = get_user_model()


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=False)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = ""


class AccountSettingsForm(forms.Form):
    openai_integration_enabled = forms.BooleanField(
        label="Enable OpenAI integration for this account",
        required=False,
    )
    openai_api_key = forms.CharField(
        label="OpenAI API Key",
        required=False,
        max_length=255,
        strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off", "placeholder": "sk-..."}),
    )
    remove_openai_api_key = forms.BooleanField(label="Remove saved key", required=False)

    def clean_openai_api_key(self) -> str:
        key = self.cleaned_data.get("openai_api_key", "")
        if key and (not key.startswith("sk-") or len(key) < 20 or any(ch.isspace() for ch in key)):
            raise forms.ValidationError(
                'That doesn\'t look like an OpenAI key. Keys start with "sk-" and contain no spaces.'
            )
        return key

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("openai_api_key") and cleaned.get("remove_openai_api_key"):
            raise forms.ValidationError("Enter a new key or remove the saved one, not both.")
        return cleaned
