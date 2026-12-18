
from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),

    path(
        "rewrite/",
        views.rewrite,
        name="rewrite"
    ),

    path(
        "download-report/<int:document_id>/",
        views.download_plagiarism_report,
        name="download_report"
    ),
]
