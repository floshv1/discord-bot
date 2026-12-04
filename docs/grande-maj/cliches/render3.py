"""Clichés du profil personnalisé : fond splash, collection, succès, section LoL. Données fictives."""

import io
import json
import random
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

OUT = Path(sys.argv[1])
CACHE = Path(sys.argv[2])
CACHE.mkdir(parents=True, exist_ok=True)
src = Path(__file__).with_name("render.py").read_text(encoding="utf-8")
ns: dict = {"__name__": "r1"}
exec(compile(src[: src.index("\npodium()\n")], "render.py", "exec"), ns)
avatar, rrect, bar, save, font, _gradient = ns["avatar"], ns["rrect"], ns["bar"], ns["save"], ns["font"], ns["_gradient"]
TEXT, MUTED, DIM, GOLD, NEON = ns["TEXT"], ns["MUTED"], ns["DIM"], ns["GOLD"], ns["NEON"]
MINT = (62, 207, 142)

CHAMPS = json.loads(Path("bot/cogs/loldle/champions.json").read_text(encoding="utf-8"))


def fetch(url: str, name: str) -> Image.Image | None:
    p = CACHE / name
    if not p.exists():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "discord-bot-mockup"})
            p.write_bytes(urllib.request.urlopen(req, timeout=15).read())
        except OSError:
            return None
    try:
        return Image.open(p).convert("RGB")
    except OSError:
        return None


def splash_bg(champ_id: str, accent=(14, 15, 22)) -> Image.Image:
    sp = fetch(f"https://ddragon.leagueoflegends.com/cdn/img/champion/splash/{champ_id}_0.jpg", f"{champ_id}_splash.jpg")
    base = Image.new("RGBA", (1080, 1350), (*accent, 255))
    if sp:
        sp = ImageOps.fit(sp, (1080, 640), centering=(0.5, 0.3))
        base.paste(sp, (0, 0))
    # fondu vers le fond sombre, pour que le texte reste lisible
    fade = Image.new("L", (1, 1350))
    for y in range(1350):
        fade.putpixel((0, y), 0 if y < 180 else min(255, int((y - 180) / 420 * 255)))
    shade = Image.new("RGBA", (1080, 1350), (*accent, 255))
    shade.putalpha(fade.resize((1080, 1350)))
    base.alpha_composite(shade)
    top = Image.new("RGBA", (1080, 1350), (0, 0, 0, 0))
    ImageDraw.Draw(top).rectangle((0, 0, 1080, 1350), fill=(0, 0, 0, 40))
    base.alpha_composite(top)
    return base


def chip(d, x, y, text, fg, bg, size=28):
    w = d.textlength(text, font=font(size, True)) + 48
    rrect(d, (x, y, x + w, y + 60), bg, 30)
    d.text((x + 24, y + 30), text, font=font(size, True), fill=fg, anchor="lm")
    return x + w + 16


def profile(img, *, name, color, title, frame, accent, banner=None):
    d = ImageDraw.Draw(img)
    if frame:
        rrect(d, (14, 14, 1066, 1336), None, 40, outline=frame, width=14)
    if banner:
        rrect(d, (60, 60, 60 + d.textlength(banner, font=font(24, True)) + 44, 112), (0, 0, 0, 150), 26)
        d.text((82, 86), banner, font=font(24, True), fill=TEXT, anchor="lm")
    avatar(img, 190, 520, 110, name, frame)
    d.text((340, 452), name, font=font(72, True), fill=color)
    d.text((344, 544), title, font=font(36), fill=MUTED)
    for k, (label, val, sub, c) in enumerate(
        [("NIVEAU GLOBAL", "41", "Rôle Niveau 40", accent), ("SAISON 2027", "12", "#4 du serveur", TEXT)]
    ):
        x = 72 + k * 478
        rrect(d, (x, 680, x + 456, 880), (22, 24, 32, 230), 28)
        d.text((x + 36, 710), label, font=font(26, True), fill=DIM)
        d.text((x + 32, 740), val, font=font(96, True), fill=c)
        d.text((x + 230, 790), sub, font=font(24), fill=MUTED)
    d.text((72, 912), "Saison : vers le niveau 13", font=font(28), fill=MUTED)
    d.text((1008, 912), "1 840 / 2 600 XP", font=font(28, True), fill=TEXT, anchor="ra")
    bar(d, 72, 958, 936, 28, 0.71, accent)
    # collection + LoL
    rrect(d, (72, 1018, 530, 1150), (22, 24, 32, 230), 24)
    d.text((102, 1042), "COLLECTION LOLDLE", font=font(22, True), fill=DIM)
    d.text((102, 1072), "47", font=font(52, True), fill=TEXT)
    d.text((178, 1092), "/ 173 champions", font=font(26), fill=MUTED)
    rrect(d, (550, 1018, 1008, 1150), (22, 24, 32, 230), 24)
    d.text((580, 1042), "LOL · CUSTOMS", font=font(22, True), fill=DIM)
    d.text((580, 1072), "Émeraude II", font=font(40, True), fill=MINT)
    d.text((580, 1118), "Poste préféré : Mid", font=font(24), fill=MUTED)
    x = 72
    for text, fg, bg in [("Série de 30 jours", (169, 194, 255), (32, 42, 66, 235)),
                         ("Organisateur", GOLD, (60, 48, 14, 235)),
                         ("S2026 · niv. 34", (255, 160, 210), (70, 26, 56, 235))]:
        x = chip(d, x, 1180, text, fg, bg)
    d.text((540, 1300), "/profil", font=font(22), fill=DIM, anchor="mm")


def profil_splash():
    img = splash_bg("Ahri")
    profile(img, name="Flosh", color=MINT, title="Oracle des paris", frame=GOLD, accent=NEON,
            banner="Fond : Ahri (collection LoLdle)")
    save(img, "11-profil-splash.png")


def profil_degrade():
    img = _gradient((70, 20, 40), (240, 120, 70)).convert("RGBA")
    shade = Image.new("RGBA", img.size, (14, 15, 22, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(600, 1350):
        sd.line((0, y, 1080, y), fill=(14, 15, 22, min(235, int((y - 600) / 500 * 235))))
    img.alpha_composite(shade)
    profile(img, name="Lalabarina", color=(255, 122, 217), title="Reine du vocal", frame=NEON,
            accent=(255, 160, 90), banner="Fond acheté : Coucher de soleil · accent orange")
    save(img, "12-profil-degrade.png")


def collection():
    ids = [c["id"] for c in CHAMPS]
    with ThreadPoolExecutor(12) as ex:
        icons = list(ex.map(lambda i: fetch(f"https://cdn.communitydragon.org/latest/champion/{i}/square", f"{i}_sq.png"), ids))
    rnd = random.Random(4)
    found = set(rnd.sample(range(len(ids)), 47))
    img = _gradient((10, 40, 60), (14, 15, 22)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((72, 60), "COLLECTION LOLDLE · FLOSH", font=font(28, True), fill=MUTED)
    d.text((72, 98), "47 / 173 champions", font=font(60, True), fill=TEXT)
    d.text((72, 176), "Un LoLdle gagné débloque le champion du jour : son splash devient un fond de profil.",
           font=font(24), fill=MUTED)
    cols, size, gap = 14, 64, 7
    x0, y0 = (1080 - (cols * size + (cols - 1) * gap)) // 2, 240
    for k, icon in enumerate(icons):
        x, y = x0 + (k % cols) * (size + gap), y0 + (k // cols) * (size + gap)
        if icon is None:
            rrect(d, (x, y, x + size, y + size), (40, 42, 52), 8)
            continue
        icon = icon.resize((size, size))
        if k not in found:
            icon = ImageEnhance.Brightness(ImageOps.grayscale(icon).convert("RGB")).enhance(0.25)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), 8, fill=255)
        img.paste(icon, (x, y), mask)
        if k in found:
            d.rounded_rectangle((x, y, x + size - 1, y + size - 1), 8, outline=GOLD if k % 9 == 0 else MINT, width=2)
    y = y0 + ((len(icons) - 1) // cols + 1) * (size + gap) + 24
    d.text((72, y), "Bordure dorée = trouvé en 3 essais ou moins", font=font(24), fill=MUTED)
    save(img, "13-collection.png")


def succes():
    img = _gradient((20, 20, 24), (60, 40, 110)).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((72, 60), "SUCCÈS · FLOSH", font=font(28, True), fill=MUTED)
    d.text((72, 98), "9 / 24 débloqués", font=font(60, True), fill=TEXT)
    d.text((72, 176), "Chaque succès rapporte des pièces. Choisis-en 3 à afficher sur ton profil.", font=font(24), fill=MUTED)
    items = [
        ("Bavard", "500 minutes de messages", 1, None, 300),
        ("Toujours là", "100 h de vocal", 1, None, 500),
        ("Série de 30 jours", "LoLdle sans interruption", 1, None, 800),
        ("Collectionneur", "50 champions", 0, (47, 50), 600),
        ("Premier essai", "Trouver le champion du 1er coup", 1, None, 400),
        ("Organisateur", "Lancer 5 customs", 1, None, 500),
        ("Oracle", "Gagner un pari à cote 4 ou plus", 1, None, 500),
        ("Habitué des customs", "Jouer 50 parties", 0, (31, 50), 800),
        ("Mécène", "Offrir 5 000 pièces", 0, (1200, 5000), 300),
        ("Niveau 50", "Global", 0, (41, 50), 2000),
        ("Couche-tard", "???", 0, None, 300),
        ("Podium", "Finir une semaine dans le top 3", 1, None, 400),
    ]
    for k, (name, desc, done, prog, coins) in enumerate(items):
        col, row = k % 2, k // 2
        x, y = 72 + col * 478, 240 + row * 172
        rrect(d, (x, y, x + 456, y + 152), (34, 36, 48, 235) if done else (24, 25, 32, 200), 24,
              outline=GOLD if done else None, width=3 if done else 0)
        d.text((x + 28, y + 24), name, font=font(32, True), fill=TEXT if done else DIM)
        d.text((x + 28, y + 70), desc, font=font(22), fill=MUTED if done else DIM)
        d.text((x + 428, y + 30), f"+{coins}", font=font(24, True), fill=GOLD if done else DIM, anchor="ra")
        if prog:
            bar(d, x + 28, y + 112, 240, 14, prog[0] / prog[1], NEON)
            d.text((x + 428, y + 104), f"{prog[0]}/{prog[1]}", font=font(22, True), fill=MUTED, anchor="ra")
        elif done:
            d.text((x + 28, y + 106), "Débloqué", font=font(22, True), fill=MINT)
        else:
            d.text((x + 28, y + 106), "Succès caché", font=font(22, True), fill=DIM)
    d.text((540, 1300), "Les compteurs exacts de l'année restent pour le Wrapped", font=font(22), fill=DIM, anchor="mm")
    save(img, "14-succes.png")


profil_splash()
profil_degrade()
collection()
succes()
