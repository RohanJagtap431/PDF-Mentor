from django.urls import path
from . import views

urlpatterns = [
    # Home: language picker
    path("quiz-arena/", views.quiz_arena_view, name="quiz_arena"),

    # Solo paper
    path("quiz-arena/<slug:slug>/start/", views.paper_start_view, name="paper_start"),
    path("quiz-arena/paper/<int:paper_id>/", views.paper_take_view, name="paper_take"),
    path("quiz-arena/paper/<int:paper_id>/result/", views.paper_result_view, name="paper_result"),

    # Leaderboard
    path("quiz-arena/leaderboard/", views.leaderboard_view, name="quiz_leaderboard"),

    # 1 vs 1 battles
    path("quiz-arena/battles/", views.battle_list_view, name="battle_list"),
    path("quiz-arena/battles/new/", views.battle_create_view, name="battle_create"),
    path("quiz-arena/battles/<int:battle_id>/accept/", views.battle_accept_view, name="battle_accept"),
    path("quiz-arena/battles/<int:battle_id>/decline/", views.battle_decline_view, name="battle_decline"),
]