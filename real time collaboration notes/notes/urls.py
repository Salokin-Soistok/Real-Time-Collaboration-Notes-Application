from django.urls import path
from . import views

urlpatterns = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("notes/create/", views.create_note, name="create_note"),
    path("notes/<uuid:note_id>/", views.note_editor, name="note_editor"),
    path("notes/<uuid:note_id>/share/", views.share_settings, name="share_settings"),

    # optional
    path("notes/<uuid:note_id>/versions/", views.versions, name="versions"),
    path("notes/<uuid:note_id>/activity/", views.activity, name="activity"),
]