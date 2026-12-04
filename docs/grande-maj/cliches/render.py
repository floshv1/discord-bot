"""Clichés : images que le bot pourrait générer (prototype, hors dépôt). Données fictives."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

from bot.cogs.wrapped.cards import _gradient, font, fmt

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TEXT = (247, 245, 240)
MUTED = (200, 200, 214)
DIM = (150, 152, 170)
GOLD = (232, 185, 49)
NEON = (124, 140, 255)
CARD = (30, 32, 40)

PEOPLE = {
    "Flosh": ((62, 207, 142), "Oracle des paris", GOLD),
    "Lalabarina": ((255, 122, 217), "Reine du vocal", NEON),
    "Nez": ((185, 166, 255), None, None),
    "Kiwi": ((159, 230, 255), "Lutin", None),
    "Mara": (TEXT, None, None),
    "Teo": ((124, 140, 255), "Insomniaque", None),
    "Sacha": (TEXT, None, None),
    "Ilyes": ((255, 122, 89), "Devin du LoLdle", GOLD),
    "Noa": (TEXT, None, None),
    "Jules": ((92, 200, 255), None, None),
}
AV_BG = [(88, 101, 242), (196, 54, 116), (20, 160, 152), (230, 98, 64), (80, 120, 220), (120, 40, 160)]


def avatar(img, cx, cy, r, name, frame=None, ring=6):
    d = ImageDraw.Draw(img)
    if frame:
        f = ring + 6
        d.ellipse((cx - r - f, cy - r - f, cx + r + f, cy + r + f), fill=frame)
        d.ellipse((cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4), fill=(20, 21, 26))
    bg = AV_BG[sum(map(ord, name)) % len(AV_BG)]
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    f = font(int(r * 0.9), True)
    d.text((cx, cy), name[0], font=f, fill=TEXT, anchor="mm")


def rrect(d, box, fill, r=24, outline=None, width=0):
    if fill is not None and len(fill) == 4:  # translucent: blend on a layer, not overwrite alpha
        img = d._image
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(box, radius=r, fill=fill)
        img.alpha_composite(layer)
        return
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def bar(d, x, y, w, h, frac, color):
    rrect(d, (x, y, x + w, y + h), (42, 44, 54), h // 2)
    rrect(d, (x, y, x + max(h, int(w * frac)), y + h), color, h // 2)


def save(img, name):
    img.convert("RGB").save(OUT / name, optimize=True)
    print(name, img.size)


# 1. Podium du classement de saison ------------------------------------------------------------
def podium():
    img = _gradient((18, 22, 40), (64, 90, 200)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((72, 70), "CLASSEMENT · SAISON 2027", font=font(30, True), fill=MUTED)
    d.text((72, 112), "Top 10 de l'XP", font=font(64, True), fill=TEXT)
    names = list(PEOPLE)
    xp = [14200, 12700, 11200, 9700, 8200, 7400, 6100, 5300, 4800, 3900]
    # podium : 2e, 1er, 3e
    spots = [(1, 250, 470, 300), (0, 540, 400, 370), (2, 830, 520, 250)]
    for i, cx, cy, ped in spots:
        name = names[i]
        color, title, frame = PEOPLE[name]
        r = 92 if i == 0 else 74
        avatar(img, cx, cy, r, name, frame)
        d.text((cx, cy + r + 40), name, font=font(40 if i == 0 else 34, True), fill=color, anchor="mm")
        if title:
            d.text((cx, cy + r + 84), title, font=font(24), fill=MUTED, anchor="mm")
        top = 820 - ped + 300
        top = {0: 700, 1: 760, 2: 800}[i]
        rrect(d, (cx - 130, top, cx + 130, 960), (255, 255, 255, 40), 18)
        medal = {0: GOLD, 1: (201, 204, 214), 2: (208, 138, 78)}[i]
        d.text((cx, top + 50), f"#{i + 1}", font=font(56, True), fill=medal, anchor="mm")
        d.text((cx, top + 110), f"niv. {18 - 2 * i}", font=font(30, True), fill=TEXT, anchor="mm")
    y = 990
    for i in range(3, 10):
        name = names[i]
        color, title, frame = PEOPLE[name]
        row_y = y + (i - 3) * 42
        d.text((90, row_y), f"#{i + 1}", font=font(28, True), fill=DIM)
        d.text((170, row_y), name, font=font(28, True), fill=color)
        if title:
            w = d.textlength(name, font=font(28, True))
            d.text((180 + w, row_y + 3), f"« {title} »", font=font(22), fill=DIM)
        d.text((1008, row_y), f"niv. {18 - 2 * i if 18 - 2 * i > 0 else 1} · {fmt(xp[i])} XP", font=font(26), fill=MUTED, anchor="ra")
    d.text((540, 1300), "Mis à jour toutes les heures · /profil pour ta carte", font=font(22), fill=DIM, anchor="mm")
    save(img, "1-podium.png")


# 2. Carte de montée de niveau (format bandeau, lisible dans le fil) -----------------------------
def niveau():
    img = _gradient((20, 20, 24), (120, 40, 160)).convert("RGBA")
    img = img.resize((1080, 540))
    d = ImageDraw.Draw(img)
    avatar(img, 230, 270, 130, "Flosh", GOLD, ring=8)
    d.text((440, 120), "NIVEAU GLOBAL", font=font(30, True), fill=MUTED)
    d.text((432, 150), "40", font=font(190, True), fill=TEXT)
    d.text((440, 370), "Flosh", font=font(44, True), fill=PEOPLE["Flosh"][0])
    d.text((440, 425), "Nouveau rôle : Niveau 40", font=font(30), fill=MUTED)
    rrect(d, (760, 60, 1020, 120), (0, 0, 0, 90), 30)
    d.text((890, 90), "+ 800 pièces", font=font(28, True), fill=GOLD, anchor="mm")
    save(img, "2-niveau.png")


# 3. Profil, avec cadre doré et titre achetés -------------------------------------------------
def profil(name="Flosh", frame=GOLD, title="Oracle des paris", stamp=None, out="3-profil.png"):
    img = _gradient((14, 15, 22), (40, 44, 80)).convert("RGBA")
    d = ImageDraw.Draw(img)
    if frame:
        rrect(d, (14, 14, 1066, 1336), None, 40, outline=frame, width=14)
    color = PEOPLE[name][0]
    avatar(img, 190, 230, 110, name, frame)
    d.text((340, 160), name, font=font(72, True), fill=color)
    if title:
        d.text((344, 252), title, font=font(36), fill=MUTED)
    # niveaux
    for k, (label, val, sub, c) in enumerate(
        [("NIVEAU GLOBAL", "41", "Rôle Niveau 40", NEON), ("SAISON 2027", "12", "#4 du serveur", TEXT)]
    ):
        x = 72 + k * 478
        rrect(d, (x, 400, x + 456, 640), CARD, 28)
        d.text((x + 36, 436), label, font=font(26, True), fill=DIM)
        d.text((x + 32, 470), val, font=font(110, True), fill=c)
        d.text((x + 36, 596), sub, font=font(26), fill=MUTED)
    d.text((72, 690), "Saison : vers le niveau 13", font=font(30), fill=MUTED)
    d.text((1008, 690), "1 840 / 2 600 XP", font=font(30, True), fill=TEXT, anchor="ra")
    bar(d, 72, 740, 936, 34, 0.71, NEON)
    for k, (label, val) in enumerate([("Pièces", "1 750"), ("Messages", "1 204"), ("Vocal", "38 h")]):
        x = 72 + k * 318
        rrect(d, (x, 820, x + 300, 980), CARD, 24)
        d.text((x + 30, 850), label, font=font(26), fill=DIM)
        d.text((x + 30, 892), val, font=font(52, True), fill=TEXT)
    d.text((72, 1030), "BADGES", font=font(26, True), fill=DIM)
    x = 72
    for text, fg, bg in [("S2026 · niv. 34", GOLD, (60, 48, 14)), ("Série LoLdle 30 j", (169, 194, 255), (32, 42, 66))]:
        w = d.textlength(text, font=font(30, True)) + 56
        rrect(d, (x, 1074, x + w, 1140), bg, 33)
        d.text((x + 28, 1107), text, font=font(30, True), fill=fg, anchor="lm")
        x += w + 20
    if stamp:
        rrect(d, (640, 70, 1020, 140), (255, 255, 255, 230), 35)
        d.text((830, 105), stamp, font=font(30, True), fill=(20, 21, 26), anchor="mm")
    d.text((540, 1290), "floshhome · /profil", font=font(22), fill=DIM, anchor="mm")
    save(img, out)


# 5. Souvenir de fin de saison -----------------------------------------------------------------
def souvenir():
    img = _gradient((66, 44, 8), (196, 54, 116)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((540, 110), "FIN DE LA SAISON 2026", font=font(34, True), fill=MUTED, anchor="mm")
    avatar(img, 540, 340, 140, "Flosh", GOLD, ring=10)
    d.text((540, 560), "Flosh", font=font(64, True), fill=TEXT, anchor="mm")
    d.text((540, 720), "34", font=font(240, True), fill=TEXT, anchor="mm")
    d.text((540, 860), "niveau de saison atteint", font=font(36), fill=MUTED, anchor="mm")
    rrect(d, (160, 940, 920, 1140), (0, 0, 0, 70), 32)
    for k, (val, lab) in enumerate([("#4", "du serveur"), ("41", "niveau global"), ("12 300", "pièces gagnées")]):
        cx = 290 + k * 250
        d.text((cx, 1010), val, font=font(54, True), fill=GOLD if k == 0 else TEXT, anchor="mm")
        d.text((cx, 1075), lab, font=font(24), fill=MUTED, anchor="mm")
    d.text((540, 1230), "Badge gagné : S2026 · niv. 34", font=font(32, True), fill=TEXT, anchor="mm")
    d.text((540, 1290), "La saison 2027 commence maintenant", font=font(24), fill=MUTED, anchor="mm")
    save(img, "5-souvenir.png")


podium()
niveau()
profil()
profil(frame=NEON, title="Devin du LoLdle", stamp="APERÇU · 2 000 pièces", out="4-apercu-achat.png")
souvenir()
