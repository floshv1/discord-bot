"""The achievements (design § 5): a fixed catalogue, unlocked once, paid once, kept across seasons."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Achievement:
    key: str
    name: str
    description: str
    coins: int
    hidden: bool
    metric: str
    threshold: float


def _a(key, name, description, coins, metric, threshold, hidden=False) -> Achievement:
    return Achievement(key, name, description, coins, hidden, metric, threshold)


# Keys are stored in the database: never rename one.
ACHIEVEMENTS: tuple[Achievement, ...] = (
    _a("premiers_mots", "Premiers mots", "50 minutes de messages", 200, "message_minutes", 50),
    _a("bavard", "Bavard", "500 minutes de messages", 500, "message_minutes", 500),
    _a("pilier_du_chat", "Pilier du chat", "2 000 minutes de messages", 1000, "message_minutes", 2000),
    _a("dans_le_vocal", "Dans le vocal", "10 h de vocal", 200, "voice_hours", 10),
    _a("toujours_la", "Toujours là", "100 h de vocal", 500, "voice_hours", 100),
    _a("resident", "Résident", "500 h de vocal", 1000, "voice_hours", 500),
    _a("premier_essai", "Premier essai", "Trouver le LoLdle du premier coup", 400, "loldle_first_try", 1),
    _a("serie_7", "Série de 7 jours", "7 victoires LoLdle d'affilée", 300, "loldle_best_streak", 7),
    _a("serie_30", "Série de 30 jours", "30 victoires LoLdle d'affilée", 800, "loldle_best_streak", 30),
    _a("serie_100", "Série de 100 jours", "100 victoires LoLdle d'affilée", 2000, "loldle_best_streak", 100),
    _a("collectionneur", "Collectionneur", "50 champions dans la collection", 600, "collection", 50),
    _a("encyclopedie", "Encyclopédie", "150 champions dans la collection", 2000, "collection", 150),
    _a("joueur_customs", "Joueur de customs", "10 soirées custom jouées", 300, "customs_played", 10),
    _a("habitue_customs", "Habitué des customs", "50 soirées custom jouées", 800, "customs_played", 50),
    _a("organisateur", "Organisateur", "Organiser 5 customs", 500, "customs_organised", 5),
    _a("oracle", "Oracle", "Gagner un pari à cote 4 ou plus", 500, "bet_odds_4", 1),
    _a("parieur_averti", "Parieur averti", "10 paris gagnés", 400, "bets_won", 10),
    _a("podium", "Podium", "Finir une semaine dans le top 3 vocal", 400, "podium_weeks", 1),
    _a("mecene", "Mécène", "Offrir 5 000 pièces au total", 300, "gifted_total", 5000),
    _a("premier_achat", "Premier achat", "Acheter un objet à la boutique", 100, "purchases", 1),
    _a("niveau_10", "Niveau 10", "Atteindre le niveau global 10", 300, "global_level", 10),
    _a("niveau_25", "Niveau 25", "Atteindre le niveau global 25", 800, "global_level", 25),
    _a("niveau_50", "Niveau 50", "Atteindre le niveau global 50", 2000, "global_level", 50),
    _a("couche_tard", "Couche-tard", "Un message entre 3 h et 5 h du matin", 300, "night_message", 1, hidden=True),
    _a("fidele", "Fidèle", "Venir en vocal 30 jours différents", 500, "voice_days", 30, hidden=True),
)
BY_KEY = {a.key: a for a in ACHIEVEMENTS}


def unlockable(metrics: Mapping[str, float], unlocked: Iterable[str] = ()) -> list[str]:
    """Keys whose threshold the metrics reach and that are not unlocked yet."""
    done = set(unlocked)
    return [a.key for a in ACHIEVEMENTS if a.key not in done and metrics.get(a.metric, 0) >= a.threshold]


def progress_text(unlocked: Iterable[str]) -> str:
    """The /profil « Succès » page. A hidden achievement stays « ??? » until unlocked."""
    done = set(unlocked) & set(BY_KEY)
    lines = [f"🏆 **{len(done)} / {len(ACHIEVEMENTS)} débloqués**"]
    for a in ACHIEVEMENTS:
        if a.key in done:
            lines.append(f"✅ **{a.name}** — {a.description}")
        elif a.hidden:
            lines.append("🔒 ??? — succès caché")
        else:
            lines.append(f"🔒 {a.name} — {a.description} · {a.coins} 🪙")
    return "\n".join(lines)
