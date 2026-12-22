from django import template

register = template.Library()

@register.filter
def add_class(value, arg):
    """Добавляет CSS класс к элементу формы."""
    return value.as_widget(attrs={'class': arg})