from django import forms
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .models import Article, ArticleImage


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = list(data) if isinstance(data, (list, tuple)) else [data]
        if len(files) > 10:
            raise ValidationError('Можно загрузить не больше 10 фотографий.')
        validated = []
        total_size = 0
        for upload in files:
            image = forms.ImageField().clean(upload)
            if image.size > 8 * 1024 * 1024:
                raise ValidationError(f'Файл «{image.name}» больше 8 МБ.')
            total_size += image.size
            if total_size > 80 * 1024 * 1024:
                raise ValidationError('Общий размер фотографий не должен превышать 80 МБ.')
            try:
                image.seek(0)
                with Image.open(image) as picture:
                    if picture.width * picture.height > 20_000_000:
                        raise ValidationError(f'Изображение «{image.name}» слишком большое по разрешению.')
                    picture.verify()
                image.seek(0)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
                raise ValidationError(f'Не удалось безопасно прочитать изображение «{image.name}».')
            validated.append(image)
        return validated


class ArticleForm(forms.ModelForm):
    photos = MultipleImageField(
        required=False,
        label='Фотографии',
        widget=MultipleImageInput(attrs={'accept': 'image/*', 'class': 'photo-input'}),
    )

    class Meta:
        model = Article
        fields = ['title', 'anons', 'full_text', 'city', 'price']
        labels = {
            'title': 'Название объявления',
            'anons': 'Коротко о товаре',
            'full_text': 'Описание',
            'city': 'Город',
            'price': 'Цена',
        }
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'Например, свежий мёд с пасеки'}),
            'anons': forms.Textarea(attrs={'rows': 3, 'maxlength': 500, 'placeholder': 'Что важно знать покупателю?'}),
            'full_text': forms.Textarea(attrs={'rows': 7, 'placeholder': 'Опишите состояние, особенности и условия сделки'}),
            'city': forms.TextInput(attrs={'placeholder': 'Начните вводить город', 'list': 'russian-city-list', 'autocomplete': 'off'}),
            'price': forms.NumberInput(attrs={'min': '1', 'step': '1', 'placeholder': '0'}),
        }

    def clean_price(self):
        price = self.cleaned_data['price']
        if price <= 0:
            raise ValidationError('Цена должна быть больше нуля.')
        return price

    def clean(self):
        return super().clean()

    def clean_photos(self):
        photos = self.cleaned_data.get('photos', [])
        if self.instance and self.instance.pk:
            delete_ids = self.data.getlist('delete_photos') if hasattr(self.data, 'getlist') else []
            existing = ArticleImage.objects.filter(article=self.instance).exclude(pk__in=delete_ids).count()
        else:
            existing = 0
        if existing + len(photos) > 10:
            raise ValidationError('В объявлении может быть не больше 10 фотографий. Удалите лишние или выберите меньше новых.')
        if existing + len(photos) < 1:
            raise ValidationError('Добавьте хотя бы одну фотографию товара.')
        return photos
