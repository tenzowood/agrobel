from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404
from .models import Article, ArticleImage, SellerFollow, SellerReview
from .forms import ArticleForm
from django.views.generic import DetailView, UpdateView, DeleteView
from django.urls import reverse_lazy
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Avg, Sum, F
from django.conf import settings
import json
from pathlib import Path
from django.core.paginator import Paginator
from django.views.decorators.http import require_POST
from main.security import rate_limit

def russian_city_names():
    cities_file = Path(__file__).parent / 'static' / 'news' / 'russian_cities.json'
    return json.loads(cities_file.read_text(encoding='utf-8'))


class NewsDetailView(DetailView):
    model = Article
    template_name = 'news/details_view.html'
    context_object_name = 'article'

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        article_key = str(self.object.pk)
        viewed_articles = request.session.get('viewed_articles', [])
        if article_key not in viewed_articles:
            Article.objects.filter(pk=self.object.pk).update(view_count=F('view_count') + 1)
            self.object.view_count += 1
            request.session['viewed_articles'] = (viewed_articles + [article_key])[-500:]
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)


@login_required
@rate_limit('listing-create', limit=10, window=3600)
def create(request):
    if request.method == 'POST':
        form = ArticleForm(request.POST, request.FILES)
        if form.is_valid():
            article = form.save(commit=False)
            article.user = request.user
            article.currency = 'RUB'
            article.save()
            for photo in form.cleaned_data['photos']:
                ArticleImage.objects.create(article=article, image=photo)

            messages.success(request, 'Объявление опубликовано.')
            return redirect('news-detail', pk=article.pk)
    else:
        form = ArticleForm()

    return render(request, 'news/create.html', {'form': form, 'russian_cities': russian_city_names()})



class NewsUpdateView(LoginRequiredMixin, UpdateView):
    model = Article
    form_class = ArticleForm
    template_name = 'news/update.html'
    context_object_name = 'article'

    def dispatch(self, request, *args, **kwargs):
        limited_dispatch = rate_limit('listing-update', limit=20, window=3600)(super().dispatch)
        return limited_dispatch(request, *args, **kwargs)

    def get_object(self):
        article = super().get_object()
        if article.user != self.request.user:
            raise Http404("You are not allowed to edit this article.")
        return article

    def form_valid(self, form):
        article = form.save(commit=False)
        article.currency = 'RUB'
        article.save()
        delete_ids = self.request.POST.getlist('delete_photos')
        ArticleImage.objects.filter(article=article, pk__in=delete_ids).delete()
        for photo in form.cleaned_data['photos']:
            ArticleImage.objects.create(article=article, image=photo)
        return redirect('news-detail', pk=article.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['existing_images'] = self.object.images.all()
        context['russian_cities'] = russian_city_names()
        return context

    def form_invalid(self, form):
        messages.error(self.request, "Ошибка при редактировании статьи. Пожалуйста, исправьте поля.")
        return self.render_to_response(self.get_context_data(form=form))
# Представление для удаления статьи
class NewsDeleteView(LoginRequiredMixin, DeleteView):
    model = Article
    template_name = 'news/news-delete.html'
    context_object_name = 'article'

    def dispatch(self, request, *args, **kwargs):
        limited_dispatch = rate_limit('listing-delete', limit=20, window=3600)(super().dispatch)
        return limited_dispatch(request, *args, **kwargs)

    def get_object(self):
        article = super().get_object()
        if article.user != self.request.user:
            raise Http404("You are not allowed to delete this article.")
        return article

    def get_success_url(self):
        return reverse_lazy('news_home')



class NewsBuyView(LoginRequiredMixin, DetailView):
    model = Article
    template_name = 'news/news-buy.html'
    context_object_name = 'article'
    login_url = '/login/'
    def get(self, request, *args, **kwargs):
        article = self.get_object()
        return render(request, self.template_name, {'article': article})



class NewsCheckoutView(LoginRequiredMixin, DetailView):
    model = Article
    template_name = 'news/checkout.html'
    context_object_name = 'article'

    def get(self, request, *args, **kwargs):
        article = self.get_object()
        return render(request, self.template_name, {'article': article})



def news_home(request):
    query = request.GET.get('q', '').strip()
    news = Article.objects.select_related('user').prefetch_related('images').order_by('-date')
    if query:
        news = news.filter(Q(title__icontains=query) | Q(anons__icontains=query) | Q(city__icontains=query))
    page = Paginator(news, 18).get_page(request.GET.get('page'))
    return render(request, 'news/news_home.html', {'news': page, 'query': query})


def public_profile(request, username):
    from django.contrib.auth.models import User
    from django.views.decorators.http import require_POST

    seller = get_object_or_404(User, username=username, is_active=True)
    listings = Article.objects.filter(user=seller).prefetch_related('images').order_by('-date')
    reviews = SellerReview.objects.filter(seller=seller).select_related('author')
    following = request.user.is_authenticated and SellerFollow.objects.filter(seller=seller, follower=request.user).exists()
    can_review = request.user.is_authenticated and request.user != seller
    own_review = reviews.filter(author=request.user).first() if can_review else None
    return render(request, 'news/public_profile.html', {
        'seller': seller,
        'listings': listings,
        'reviews': reviews,
        'rating': reviews.aggregate(value=Avg('rating'))['value'],
        'followers_count': SellerFollow.objects.filter(seller=seller).count(),
        'views_count': listings.aggregate(value=Sum('view_count'))['value'] or 0,
        'following': following,
        'can_review': can_review,
        'own_review': own_review,
    })


@login_required
@require_POST
@rate_limit('seller-follow', limit=60, window=60)
def follow_seller(request, username):
    from django.contrib.auth.models import User
    seller = get_object_or_404(User, username=username, is_active=True)
    if seller != request.user:
        relation, created = SellerFollow.objects.get_or_create(seller=seller, follower=request.user)
        if not created:
            relation.delete()
    return redirect('seller-profile', username=username)


@login_required
@require_POST
@rate_limit('seller-review', limit=20, window=3600)
def review_seller(request, username):
    from django.contrib.auth.models import User
    seller = get_object_or_404(User, username=username, is_active=True)
    try:
        rating = int(request.POST.get('rating', ''))
    except ValueError:
        rating = 0
    text = request.POST.get('text', '').strip()
    if seller == request.user:
        messages.error(request, 'Нельзя оставить отзыв самому себе.')
    elif not 1 <= rating <= 5 or not text or len(text) > 1500:
        messages.error(request, 'Укажите оценку от 1 до 5 и текст до 1500 символов.')
    else:
        SellerReview.objects.update_or_create(
            seller=seller, author=request.user,
            defaults={'rating': rating, 'text': text},
        )
        messages.success(request, 'Отзыв сохранён. Его можно обновить на странице продавца.')
    return redirect('seller-profile', username=username)
