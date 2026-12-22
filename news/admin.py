from django.contrib import admin


from .models import Article, ArticleImage


class ArticleImageInline(admin.TabularInline):
    model = ArticleImage
    extra = 0

@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'city', 'price', 'currency', 'date')
    list_filter = ('city', 'date')
    search_fields = ('title', 'anons', 'user__username')
    inlines = (ArticleImageInline,)
