from django.urls import path

from . import views

app_name = "eos_wrapped"

urlpatterns = [
    path("", views.index, name="index"),
    path("<int:year>/", views.index, name="index_year"),
    path("<int:year>/user/<int:user_id>/", views.review, name="review"),
    path("<int:year>/ranking/", views.ranking, name="ranking"),
    path("<int:year>/share/", views.share, name="share"),
    path("status/", views.status, name="status"),
    path("status/start/<str:job>/", views.start_job, name="start_job"),
    path("settings/", views.settings, name="settings"),
    path("settings/alliance/", views.set_alliance, name="set_alliance"),
    path("settings/year/<int:year>/", views.toggle_year, name="toggle_year"),
    path("settings/public/", views.set_public_rankings, name="set_public_rankings"),
]
