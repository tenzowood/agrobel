from django import forms
from django.contrib.auth.forms import AuthenticationForm, User
from django.core.exceptions import ValidationError
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from .models import Profile
from django.urls import reverse_lazy
from django.views.generic.edit import FormView



class CustomLoginForm(AuthenticationForm):
    username = forms.CharField(
        max_length=254,
        label="\u042d\u043b\u0435\u043a\u0442\u0440\u043e\u043d\u043d\u0430\u044f \u043f\u043e\u0447\u0442\u0430 \u0438\u043b\u0438 \u0438\u043c\u044f \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044f",
        widget=forms.TextInput(attrs={
            'placeholder': "\u0412\u0432\u0435\u0434\u0438\u0442\u0435 email \u0438\u043b\u0438 \u0438\u043c\u044f \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044f",
            'autocomplete': 'username',
        })
    )
    password = forms.CharField(
        label="\u041f\u0430\u0440\u043e\u043b\u044c",
        widget=forms.PasswordInput(attrs={
            'placeholder': "\u0412\u0432\u0435\u0434\u0438\u0442\u0435 \u043f\u0430\u0440\u043e\u043b\u044c",
            'autocomplete': 'current-password',
        })
    )

    def clean(self):
        identifier = self.cleaned_data.get('username', '').strip()
        if '@' in identifier:
            password = self.cleaned_data.get('password', '')
            candidates = User.objects.filter(
                email__iexact=identifier,
                is_active=True,
            ).only('username', 'password')
            matches = [user for user in candidates if user.check_password(password)]
            if len(matches) == 1:
                self.cleaned_data['username'] = matches[0].get_username()
        return super().clean()


class RegistrationForm(forms.ModelForm):
    email = forms.EmailField(required=True, label='Электронная почта', widget=forms.EmailInput(attrs={'autocomplete': 'email'}))
    password = forms.CharField(widget=forms.PasswordInput(), label="Пароль")
    password_confirm = forms.CharField(widget=forms.PasswordInput(), label="Подтверждение пароля")

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name']

    def clean_password_confirm(self):
        password = self.cleaned_data.get('password')
        password_confirm = self.cleaned_data.get('password_confirm')

        if password != password_confirm:
            raise forms.ValidationError("Пароли не совпадают.")
        return password_confirm

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Эта почта уже зарегистрирована. Войдите или восстановите пароль.')
        return email

    def clean_password(self):
        password = self.cleaned_data['password']
        validate_password(password, self.instance)
        return password


class ArticleForm(forms.ModelForm):
    photos = forms.FileField(widget=forms.ClearableFileInput(attrs={'multiple': False}), required=False)

    class Meta:
        model = User
        fields = ['username', 'email', 'password']

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password != confirm_password:
            raise ValidationError("Пароли не совпадают.")
        return cleaned_data



class BindEmailForm(forms.Form):
    current_password = forms.CharField(
        label='Текущий пароль',
        widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}),
    )
    email = forms.EmailField(required=True, label='Новый email', widget=forms.EmailInput(attrs={
        'autocomplete': 'email', 'placeholder': 'name@example.com',
    }))

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


class EmailVerificationCodeForm(forms.Form):
    code = forms.RegexField(
        regex=r'^\d{6}$', min_length=6, max_length=6,
        label='Код из письма',
        error_messages={'invalid': 'Введите шестизначный код из письма.'},
        widget=forms.TextInput(attrs={
            'autocomplete': 'one-time-code', 'inputmode': 'numeric',
            'pattern': '[0-9]{6}', 'maxlength': '6', 'placeholder': '000000',
        }),
    )



class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['phone_number', 'delivery_address', 'birth_date', 'status']
        labels = {
            'phone_number': 'Телефон',
            'delivery_address': 'Адрес доставки',
            'birth_date': 'Дата рождения',
            'status': 'О себе',
        }
        widgets = {
            'phone_number': forms.TextInput(attrs={'placeholder': '+7 (___) ___-__-__', 'autocomplete': 'tel'}),
            'delivery_address': forms.TextInput(attrs={'placeholder': 'Город, улица, дом'}),
            'birth_date': forms.DateInput(attrs={'type': 'date'}),
            'status': forms.TextInput(attrs={'placeholder': 'Например, фермер из Белгородской области'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            field.required = False
