"""Clichés « images partout » : customs, anniversaire, vocal, série LoLdle, gros gain. Données fictives."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.argv = [sys.argv[0], sys.argv[1]]
import importlib.util

spec = importlib.util.spec_from_file_location("r1", Path(__file__).with_name("render.py"))
src = Path(__file__).with_name("render.py").read_text(encoding="utf-8")
src = src[: src.index("\npodium()\n")]  # helpers only, no rendering
ns: dict = {"__name__": "r1"}
exec(compile(src, "render.py", "exec"), ns)
avatar, rrect, bar, save, font, fmt = ns["avatar"], ns["rrect"], ns["bar"], ns["save"], ns["font"], ns["fmt"]
_gradient, PEOPLE = ns["_gradient"], ns["PEOPLE"]
TEXT, MUTED, DIM, GOLD, NEON = ns["TEXT"], ns["MUTED"], ns["DIM"], ns["GOLD"], ns["NEON"]
BLUE, RED = (64, 140, 255), (240, 80, 90)


def color(name):
    return PEOPLE.get(name, (TEXT, None, None))[0]


def frame(name):
    return PEOPLE.get(name, (None, None, None))[2]


# 6. Customs : équipes de la soirée -----------------------------------------------------------
def customs():
    img = Image.new("RGBA", (1080, 1350))
    img.alpha_composite(_gradient((10, 30, 80), (20, 20, 30)).convert("RGBA").crop((0, 0, 540, 1350)), (0, 0))
    img.alpha_composite(_gradient((80, 14, 24), (20, 20, 30)).convert("RGBA").crop((0, 0, 540, 1350)), (540, 0))
    d = ImageDraw.Draw(img)
    d.text((540, 80), "CUSTOM DU VENDREDI · 21:00", font=font(30, True), fill=MUTED, anchor="mm")
    d.text((270, 170), "BLEU", font=font(64, True), fill=BLUE, anchor="mm")
    d.text((810, 170), "ROUGE", font=font(64, True), fill=RED, anchor="mm")
    rrect(d, (490, 130, 590, 210), (0, 0, 0, 120), 40)
    d.text((540, 170), "VS", font=font(40, True), fill=TEXT, anchor="mm")
    lanes = ["Top", "Jungle", "Mid", "ADC", "Support"]
    blue = ["Flosh", "Nez", "Teo", "Kiwi", "Noa"]
    red = ["Lalabarina", "Ilyes", "Mara", "Jules", "Sacha"]
    for i, lane in enumerate(lanes):
        y = 300 + i * 190
        d.text((540, y + 10), lane.upper(), font=font(22, True), fill=DIM, anchor="mm")
        for side, name in ((0, blue[i]), (1, red[i])):
            cx = 120 if side == 0 else 960
            avatar(img, cx, y + 60, 58, name, frame(name))
            tx = 210 if side == 0 else 870
            anchor = "la" if side == 0 else "ra"
            d.text((tx, y + 25), name, font=font(40, True), fill=color(name), anchor=anchor)
            d.text((tx, y + 78), f"niv. {12 + (i * 7 + side * 3) % 30}", font=font(26), fill=MUTED, anchor=anchor)
    rrect(d, (240, 1250, 840, 1310), (0, 0, 0, 110), 30)
    d.text((540, 1280), "Équilibre estimé : 51 % · 49 %", font=font(28, True), fill=TEXT, anchor="mm")
    save(img, "6-customs-equipes.png")


# 7. Anniversaire --------------------------------------------------------------------------------
def anniversaire():
    img = _gradient((120, 40, 160), (255, 140, 90)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for x, y, r, c in [(120, 140, 18, GOLD), (960, 220, 14, (159, 230, 255)), (180, 1080, 16, (255, 122, 217)),
                       (900, 1120, 20, GOLD), (80, 640, 10, TEXT), (1000, 640, 12, (62, 207, 142)),
                       (300, 260, 9, TEXT), (820, 400, 9, TEXT)]:
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    d.text((540, 150), "JOYEUX ANNIVERSAIRE", font=font(44, True), fill=TEXT, anchor="mm")
    avatar(img, 540, 450, 170, "Lalabarina", frame("Lalabarina"), ring=10)
    d.text((540, 700), "Lalabarina", font=font(80, True), fill=TEXT, anchor="mm")
    d.text((540, 780), "« Reine du vocal »", font=font(34), fill=MUTED, anchor="mm")
    rrect(d, (180, 870, 900, 1060), (0, 0, 0, 80), 32)
    for k, (val, lab) in enumerate([("24 ans", "aujourd'hui"), ("niv. 47", "global"), ("2 ans", "sur le serveur")]):
        cx = 300 + k * 240
        d.text((cx, 940), val, font=font(46, True), fill=TEXT, anchor="mm")
        d.text((cx, 1000), lab, font=font(24), fill=MUTED, anchor="mm")
    rrect(d, (230, 1130, 850, 1210), (0, 0, 0, 110), 40)
    d.text((540, 1170), "+ 500 pièces offertes par le serveur", font=font(32, True), fill=GOLD, anchor="mm")
    d.text((540, 1240), "Souhaitez-lui dans le fil juste en dessous", font=font(26), fill=TEXT, anchor="mm")
    save(img, "7-anniversaire.png")


# 8. Podium vocal de la semaine (même gabarit que l'XP) -------------------------------------
def vocal():
    img = _gradient((40, 14, 60), (230, 98, 64)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((72, 70), "CLASSEMENT · SEMAINE DU 30/11", font=font(30, True), fill=MUTED)
    d.text((72, 112), "Le plus en vocal", font=font(64, True), fill=TEXT)
    order = ["Lalabarina", "Teo", "Flosh", "Nez", "Ilyes", "Kiwi", "Mara"]
    hrs = [21.5, 18.0, 15.5, 12.0, 9.5, 7.0, 4.5]
    for i, cx, cy, top in [(1, 250, 470, 760), (0, 540, 400, 700), (2, 830, 520, 800)]:
        name = order[i]
        r = 92 if i == 0 else 74
        avatar(img, cx, cy, r, name, frame(name))
        d.text((cx, cy + r + 40), name, font=font(40 if i == 0 else 34, True), fill=color(name), anchor="mm")
        rrect(d, (cx - 130, top, cx + 130, 960), (255, 255, 255, 40), 18)
        medal = {0: GOLD, 1: (201, 204, 214), 2: (208, 138, 78)}[i]
        d.text((cx, top + 50), f"#{i + 1}", font=font(56, True), fill=medal, anchor="mm")
        d.text((cx, top + 110), f"{hrs[i]:.1f} h".replace(".", ","), font=font(30, True), fill=TEXT, anchor="mm")
    for i in range(3, 7):
        y = 1010 + (i - 3) * 52
        d.text((90, y), f"#{i + 1}", font=font(30, True), fill=DIM)
        d.text((170, y), order[i], font=font(30, True), fill=color(order[i]))
        d.text((1008, y), f"{hrs[i]:.1f} h".replace(".", ","), font=font(28), fill=MUTED, anchor="ra")
    d.text((540, 1300), "Seul le temps passé à deux ou plus compte", font=font(22), fill=MUTED, anchor="mm")
    save(img, "8-vocal.png")


# 9. Série LoLdle (bandeau) -------------------------------------------------------------------
def serie():
    img = _gradient((10, 40, 60), (20, 140, 130)).convert("RGBA").resize((1080, 540))
    d = ImageDraw.Draw(img)
    avatar(img, 200, 270, 120, "Ilyes", frame("Ilyes"), ring=8)
    d.text((390, 110), "SÉRIE LOLDLE", font=font(30, True), fill=MUTED)
    d.text((382, 140), "30 jours", font=font(130, True), fill=TEXT)
    d.text((390, 310), "Champion trouvé chaque jour depuis le 4 novembre", font=font(26), fill=MUTED)
    # 30 petites cases = les 30 jours
    for k in range(30):
        x = 390 + (k % 15) * 42
        y = 370 + (k // 15) * 42
        rrect(d, (x, y, x + 34, y + 34), (62, 207, 142) if k != 17 else GOLD, 6)
    d.text((1020, 470), "case dorée = gel de série utilisé", font=font(20), fill=MUTED, anchor="ra")
    save(img, "9-serie-loldle.png")


# 10. Gros gain aux paris (bandeau) ----------------------------------------------------------
def gros_gain():
    img = _gradient((66, 44, 8), (214, 160, 46)).convert("RGBA").resize((1080, 540))
    d = ImageDraw.Draw(img)
    avatar(img, 200, 270, 120, "Flosh", frame("Flosh"), ring=8)
    d.text((390, 90), "GROS COUP AUX PARIS", font=font(30, True), fill=(255, 245, 220))
    d.text((382, 120), "+ 4 800", font=font(130, True), fill=TEXT)
    d.text((390, 285), "pièces sur G2 vs Fnatic", font=font(34, True), fill=TEXT)
    d.text((390, 340), "Mise 1 200 · cote 4,0 · seul à avoir parié sur Fnatic", font=font(26), fill=(255, 245, 220))
    rrect(d, (390, 410, 760, 470), (0, 0, 0, 90), 30)
    d.text((575, 440), "Titre débloqué : Oracle", font=font(26, True), fill=GOLD, anchor="mm")
    save(img, "10-gros-gain.png")


customs()
anniversaire()
vocal()
serie()
gros_gain()
