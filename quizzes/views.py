import random

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import BattleCreateForm
from .models import Language, Question, Battle, Paper, PaperQuestion

User = get_user_model()

PAPER_SIZE = 10
NO_TIME = 10 ** 9  # used when a paper has no duration yet


# ==========================================
# HELPERS
# ==========================================

def _check_user_access(user):
    if not (user.is_active and user.is_approved):
        raise PermissionDenied("Your account is not approved yet.")


def _pick_question_ids(language, size=PAPER_SIZE):
    """Random sample of active question ids for a language."""
    ids = list(
        Question.objects.filter(language=language, is_active=True)
        .values_list("id", flat=True)
    )
    return random.sample(ids, min(size, len(ids)))


def _build_paper(user, language, question_ids, battle=None):
    paper = Paper.objects.create(
        user=user,
        language=language,
        battle=battle,
        total=len(question_ids),
    )
    PaperQuestion.objects.bulk_create([
        PaperQuestion(paper=paper, question_id=qid, order=index)
        for index, qid in enumerate(question_ids)
    ])
    return paper


def _battle_outcome(battle):
    """
    Returns (challenger_paper, opponent_paper, winner).
    winner is a User, or None when the battle is not finished or it is a draw.
    Higher score wins; on equal score the faster finisher wins.
    """
    papers = {p.user_id: p for p in battle.papers.all()}
    ch = papers.get(battle.challenger_id)
    op = papers.get(battle.opponent_id)
    winner = None

    if ch and op and ch.is_completed and op.is_completed:
        if ch.score != op.score:
            winner = battle.challenger if ch.score > op.score else battle.opponent
        else:
            ch_t = ch.duration_seconds if ch.duration_seconds is not None else NO_TIME
            op_t = op.duration_seconds if op.duration_seconds is not None else NO_TIME
            if ch_t != op_t:
                winner = battle.challenger if ch_t < op_t else battle.opponent

    return ch, op, winner


def _sync_battle(battle):
    """Marks the battle completed once both players have submitted."""
    papers = list(battle.papers.all())
    if (
        len(papers) == 2
        and all(p.is_completed for p in papers)
        and battle.status != "completed"
    ):
        battle.status = "completed"
        battle.save(update_fields=["status", "updated_at"])


def _grade_tier(percentage):
    if percentage >= 90:
        return {"label": "Outstanding!", "emoji": "🏆", "color": "#16a34a"}
    if percentage >= 70:
        return {"label": "Great job!", "emoji": "🎉", "color": "#2563eb"}
    if percentage >= 50:
        return {"label": "Keep going!", "emoji": "💪", "color": "#d97706"}
    return {"label": "Review and retry", "emoji": "📖", "color": "#dc2626"}


# ==========================================
# HOME: LANGUAGE PICKER
# ==========================================

@login_required(login_url="login")
def quiz_arena_view(request):
    _check_user_access(request.user)

    languages = list(
        Language.objects.filter(is_active=True)
        .annotate(question_total=Count("questions", filter=Q(questions__is_active=True)))
    )

    my_papers = Paper.objects.filter(
        user=request.user, status="completed", battle__isnull=True
    ).select_related("language")

    best_by_language = {}
    for paper in my_papers:
        best_by_language[paper.language_id] = max(
            best_by_language.get(paper.language_id, 0), paper.percentage
        )

    for language in languages:
        language.best_percentage = best_by_language.get(language.id)

    recent_papers = my_papers[:5]
    pending_battles = Battle.objects.filter(opponent=request.user, status="pending").count()

    return render(request, "quizzes/quiz_arena.html", {
        "languages": languages,
        "recent_papers": recent_papers,
        "pending_battles": pending_battles,
        "paper_size": PAPER_SIZE,
    })


# ==========================================
# SOLO PAPER
# ==========================================

@login_required(login_url="login")
@require_POST
def paper_start_view(request, slug):
    _check_user_access(request.user)

    language = get_object_or_404(Language, slug=slug, is_active=True)
    question_ids = _pick_question_ids(language)

    if not question_ids:
        messages.error(request, f"No questions have been added for {language.name} yet.")
        return redirect("quiz_arena")

    if len(question_ids) < PAPER_SIZE:
        messages.info(
            request,
            f"Only {len(question_ids)} questions are available for {language.name} right now.",
        )

    paper = _build_paper(request.user, language, question_ids)
    return redirect("paper_take", paper_id=paper.id)


@login_required(login_url="login")
def paper_take_view(request, paper_id):
    _check_user_access(request.user)

    paper = get_object_or_404(
        Paper.objects.select_related("language", "battle"),
        pk=paper_id,
        user=request.user,
    )

    if paper.is_completed:
        return redirect("paper_result", paper_id=paper.id)

    items = list(
        paper.items.select_related("question").prefetch_related("question__choices")
    )

    if request.method == "POST":
        score = 0
        now = timezone.now()

        with transaction.atomic():
            for item in items:
                choices = {c.id: c for c in item.question.choices.all()}
                raw = request.POST.get(f"question_{item.question_id}", "")
                chosen = choices.get(int(raw)) if raw.isdigit() else None

                item.chosen = chosen
                item.is_correct = bool(chosen and chosen.is_correct)
                item.save(update_fields=["chosen", "is_correct"])

                if item.is_correct:
                    score += 1

            paper.score = score
            paper.total = len(items)
            paper.status = "completed"
            paper.finished_at = now
            if paper.started_at is None:
                paper.started_at = now
            paper.save(update_fields=["score", "total", "status", "finished_at", "started_at"])

            if paper.battle_id:
                _sync_battle(paper.battle)

        return redirect("paper_result", paper_id=paper.id)

    # Start the clock the first time the paper is opened
    if paper.started_at is None:
        paper.started_at = timezone.now()
        paper.save(update_fields=["started_at"])

    return render(request, "quizzes/paper_take.html", {
        "paper": paper,
        "items": items,
    })


@login_required(login_url="login")
def paper_result_view(request, paper_id):
    _check_user_access(request.user)

    paper = get_object_or_404(
        Paper.objects.select_related("language", "battle"),
        pk=paper_id,
        user=request.user,
    )

    if not paper.is_completed:
        return redirect("paper_take", paper_id=paper.id)

    review = []
    for item in paper.items.select_related("question").prefetch_related("question__choices"):
        choices = list(item.question.choices.all())
        correct = next((c for c in choices if c.is_correct), None)
        review.append({
            "question": item.question,
            "choices": choices,
            "chosen_id": item.chosen_id,
            "correct_id": correct.id if correct else None,
            "is_right": item.is_correct,
        })

    battle_info = None
    if paper.battle_id:
        battle = paper.battle
        ch, op, winner = _battle_outcome(battle)
        mine = ch if battle.challenger_id == request.user.id else op
        theirs = op if battle.challenger_id == request.user.id else ch
        battle_info = {
            "opponent": battle.opponent if battle.challenger_id == request.user.id else battle.challenger,
            "mine": mine,
            "theirs": theirs,
            "finished": battle.status == "completed",
            "winner": winner,
        }

    return render(request, "quizzes/paper_result.html", {
        "paper": paper,
        "language": paper.language,
        "review": review,
        "tier": _grade_tier(paper.percentage),
        "battle_info": battle_info,
    })


# ==========================================
# LEADERBOARD
# ==========================================

@login_required(login_url="login")
def leaderboard_view(request):
    _check_user_access(request.user)

    languages = Language.objects.filter(is_active=True)
    slug = request.GET.get("lang", "")
    selected = languages.filter(slug=slug).first() if slug else None

    papers = Paper.objects.filter(
        status="completed", battle__isnull=True
    ).select_related("user", "language")
    battles = Battle.objects.filter(status="completed").select_related(
        "challenger", "opponent", "language"
    ).prefetch_related("papers")

    if selected:
        papers = papers.filter(language=selected)
        battles = battles.filter(language=selected)

    rows = {}

    def row_for(user):
        if user.id not in rows:
            rows[user.id] = {
                "user": user,
                "papers": 0,
                "total_points": 0,
                "best_score": 0,
                "best_time": None,
                "best_key": None,
                "wins": 0,
                "battles": 0,
            }
        return rows[user.id]

    for paper in papers:
        row = row_for(paper.user)
        row["papers"] += 1
        row["total_points"] += paper.score

        key = (paper.score, -(paper.duration_seconds or NO_TIME))
        if row["best_key"] is None or key > row["best_key"]:
            row["best_key"] = key
            row["best_score"] = paper.score
            row["best_time"] = paper.duration_seconds

    for battle in battles:
        _, _, winner = _battle_outcome(battle)
        for player in (battle.challenger, battle.opponent):
            row_for(player)["battles"] += 1
        if winner:
            row_for(winner)["wins"] += 1

    if selected:
        ranked = sorted(
            rows.values(),
            key=lambda r: (-r["best_score"], r["best_time"] or NO_TIME),
        )
    else:
        ranked = sorted(rows.values(), key=lambda r: (-r["total_points"], -r["wins"]))

    my_rank = next((i + 1 for i, r in enumerate(ranked) if r["user"].id == request.user.id), None)

    return render(request, "quizzes/leaderboard.html", {
        "languages": languages,
        "selected": selected,
        "ranked": ranked[:30],
        "my_rank": my_rank,
        "total_players": len(ranked),
    })


# ==========================================
# 1 VS 1 BATTLES
# ==========================================

@login_required(login_url="login")
def battle_list_view(request):
    _check_user_access(request.user)
    me = request.user

    battles = (
        Battle.objects.filter(Q(challenger=me) | Q(opponent=me))
        .select_related("language", "challenger", "opponent")
        .prefetch_related("papers")
    )

    rows = []
    for battle in battles:
        ch, op, winner = _battle_outcome(battle)
        i_am_challenger = battle.challenger_id == me.id
        rows.append({
            "battle": battle,
            "opponent": battle.opponent if i_am_challenger else battle.challenger,
            "my_paper": ch if i_am_challenger else op,
            "their_paper": op if i_am_challenger else ch,
            "winner": winner,
            "needs_my_response": battle.status == "pending" and not i_am_challenger,
            "waiting_for_them": battle.status == "pending" and i_am_challenger,
        })

    return render(request, "quizzes/battle_list.html", {
        "form": BattleCreateForm(),
        "incoming": [r for r in rows if r["needs_my_response"]],
        "outgoing": [r for r in rows if r["waiting_for_them"]],
        "live": [r for r in rows if r["battle"].status == "active"],
        "finished": [r for r in rows if r["battle"].status == "completed"],
        "declined": [r for r in rows if r["battle"].status == "declined"],
    })


@login_required(login_url="login")
@require_POST
def battle_create_view(request):
    _check_user_access(request.user)

    form = BattleCreateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a language and enter a valid 10-digit mobile number.")
        return redirect("battle_list")

    language = form.cleaned_data["language"]
    mobile = form.cleaned_data["opponent_mobile"]

    if not mobile.isdigit():
        messages.error(request, "Mobile number should contain digits only.")
        return redirect("battle_list")

    if mobile == request.user.mobile_number:
        messages.error(request, "You can't challenge yourself.")
        return redirect("battle_list")

    opponent = User.objects.filter(
        mobile_number=mobile, is_approved=True, is_active=True
    ).first()
    if not opponent:
        messages.error(request, "No approved user found with that mobile number.")
        return redirect("battle_list")

    if not Question.objects.filter(language=language, is_active=True).exists():
        messages.error(request, f"No questions are available for {language.name} yet.")
        return redirect("battle_list")

    already_open = Battle.objects.filter(
        language=language,
        challenger=request.user,
        opponent=opponent,
        status__in=["pending", "active"],
    ).exists()
    if already_open:
        messages.warning(request, f"You already have an open {language.name} battle with {opponent.full_name}.")
        return redirect("battle_list")

    Battle.objects.create(language=language, challenger=request.user, opponent=opponent)
    messages.success(request, f"Challenge sent to {opponent.full_name}. They need to accept it.")
    return redirect("battle_list")


@login_required(login_url="login")
@require_POST
def battle_accept_view(request, battle_id):
    _check_user_access(request.user)

    battle = get_object_or_404(Battle, pk=battle_id, opponent=request.user, status="pending")
    question_ids = _pick_question_ids(battle.language)

    if not question_ids:
        messages.error(request, "This language has no questions available right now.")
        return redirect("battle_list")

    # Both players get the exact same questions
    with transaction.atomic():
        _build_paper(battle.challenger, battle.language, question_ids, battle=battle)
        _build_paper(battle.opponent, battle.language, question_ids, battle=battle)
        battle.status = "active"
        battle.save(update_fields=["status", "updated_at"])

    messages.success(request, "Battle accepted! Good luck.")
    return redirect("battle_list")


@login_required(login_url="login")
@require_POST
def battle_decline_view(request, battle_id):
    _check_user_access(request.user)

    battle = get_object_or_404(Battle, pk=battle_id, opponent=request.user, status="pending")
    battle.status = "declined"
    battle.save(update_fields=["status", "updated_at"])
    messages.info(request, "Challenge declined.")
    return redirect("battle_list")