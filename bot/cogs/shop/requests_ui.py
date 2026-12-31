"""Requests on Discord: the forms, the staff card with its buttons, the #vitrine card.

The staff buttons are one `DynamicItem` that decodes `shopreq:<accept|refuse>:<id>` and hands the click
to `ShopCog`, so cards posted before a restart keep working. Every message sent from here goes out with
`AllowedMentions.none()`: the texts are written by members.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from bot.cogs.shop.requests import KINDS, LIMITS, REQUIRED, Kind, Request

CATEGORY = "demande"  # the shop's « Sur demande » page
CATEGORY_LABEL = "✍️ Sur demande"
NO_MENTIONS = discord.AllowedMentions.none()

# Field name → (label, placeholder, paragraph). Lengths come from requests.LIMITS.
FIELDS: dict[Kind, dict[str, tuple[str, str, bool]]] = {
    "title": {"texte": ("Ton titre", "Ex. : Le Roi du Nord", False)},
    "role": {
        "nom": ("Nom du rôle", "Ex. : Chevalier", False),
        "couleur": ("Couleur", "Ex. : #ff8800", False),
    },
    "feature": {
        "titre": ("Titre", "Ex. : Mon dernier montage", False),
        "lien": ("Lien (facultatif)", "https://…", False),
        "texte": ("Quelques mots (facultatif)", "", True),
        "image": ("Image (facultatif)", "https://…/image.png", False),
    },
}

REFUSALS: dict[str, str] = {
    "empty": "Remplis les champs obligatoires.",
    "length": "Un des champs est trop long.",
    "emoji": "Pas d'emoji dans un titre : les images du bot ne savent pas les dessiner.",
    "color": "La couleur doit être au format #RRGGBB (ex. #ff8800).",
    "link": "Le lien doit commencer par http:// ou https://.",
    "image": "L'image doit être une adresse en http:// ou https://.",
    "closed": "La boutique ouvre avec la grande mise à jour.",
    "funds": "Solde insuffisant.",
    "pending": "Tu as déjà une demande de ce type en attente de réponse.",
    "weekly": "Une seule mise en avant par semaine : réessaie lundi.",
    "unavailable": "Les demandes ne sont pas ouvertes (aucun salon staff configuré).",
}

STATUS_COLOUR = {
    "accepted": discord.Colour.green(),
    "refused": discord.Colour.red(),
    "expired": discord.Colour.greyple(),
}

OnFields = Callable[[discord.Interaction, dict[str, str]], Awaitable[None]]


def coins(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " 🪙"


class RequestModal(discord.ui.Modal):
    """The form of one kind of request; hands the raw fields to `on_fields`."""

    def __init__(self, kind: Kind, on_fields: OnFields) -> None:
        spec = KINDS[kind]
        super().__init__(title=f"{spec.name} · {coins(spec.price)}"[:45])
        self.on_fields = on_fields
        self.inputs: dict[str, discord.ui.TextInput] = {}
        for name, (label, placeholder, paragraph) in FIELDS[kind].items():
            field: discord.ui.TextInput = discord.ui.TextInput(
                label=label,
                custom_id=name,
                placeholder=placeholder or None,
                max_length=LIMITS[kind][name],
                required=name in REQUIRED[kind],
                style=discord.TextStyle.paragraph if paragraph else discord.TextStyle.short,
            )
            self.inputs[name] = field
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.on_fields(interaction, {name: field.value for name, field in self.inputs.items()})


class RefuseModal(discord.ui.Modal, title="Refuser la demande"):
    reason: discord.ui.TextInput = discord.ui.TextInput(
        label="Motif (envoyé au membre)", style=discord.TextStyle.paragraph, max_length=200
    )

    def __init__(self, request_id: int) -> None:
        super().__init__()
        self.request_id = request_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("ShopCog")  # type: ignore[attr-defined]
        if cog is None:
            await interaction.response.send_message("La boutique n'est pas chargée.", ephemeral=True)
            return
        await cog.refuse_request(interaction, self.request_id, self.reason.value)


class RequestButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"shopreq:(?P<action>accept|refuse):(?P<id>\d+)"
):
    def __init__(self, action: str, request_id: int) -> None:
        accept = action == "accept"
        super().__init__(
            discord.ui.Button(
                label="Accepter" if accept else "Refuser",
                emoji="✅" if accept else "❌",
                style=discord.ButtonStyle.success if accept else discord.ButtonStyle.danger,
                custom_id=f"shopreq:{action}:{request_id}",
            )
        )
        self.action, self.request_id = action, request_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ) -> RequestButton:
        return cls(match["action"], int(match["id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("ShopCog")  # type: ignore[attr-defined]
        if cog is None:
            await interaction.response.send_message("La boutique n'est pas chargée.", ephemeral=True)
            return
        if self.action == "refuse":
            refusal = await cog.may_decide(interaction, self.request_id)
            if refusal:
                await interaction.response.send_message(refusal, ephemeral=True)
                return
            await interaction.response.send_modal(RefuseModal(self.request_id))
            return
        await cog.accept_request(interaction, self.request_id)


def staff_view(request_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(RequestButton("accept", request_id))
    view.add_item(RequestButton("refuse", request_id))
    return view


_LABELS = {"texte": "Texte", "nom": "Nom", "couleur": "Couleur", "titre": "Titre", "lien": "Lien", "image": "Image"}


def staff_embed(request: Request, member_name: str) -> discord.Embed:
    """The request as the member wrote it, for a moderator to judge."""
    spec = KINDS[request.kind]
    colour = discord.Colour.blurple()
    if request.kind == "role":
        colour = discord.Colour(int(request.content["couleur"].removeprefix("#"), 16))
    embed = discord.Embed(
        title=f"{spec.emoji} Demande : {spec.name}",
        description=f"De **{discord.utils.escape_markdown(member_name)}** · {coins(request.amount)} réservés · "
        f"réponse avant <t:{int(request.expires_at.timestamp())}:R>, sinon remboursée.",
        colour=colour,
    )
    for name, value in request.content.items():
        if value:
            embed.add_field(name=_LABELS.get(name, name), value=value[:1024], inline=name != "texte")
    if request.kind == "feature" and request.content.get("image"):
        embed.set_thumbnail(url=request.content["image"])
    embed.set_footer(text=f"Demande n° {request.id}")
    return embed


def decided_embed(embed: discord.Embed, status: str, text: str) -> discord.Embed:
    """The staff card once decided: same content, the decision added, no more buttons."""
    done = embed.copy()
    done.colour = STATUS_COLOUR.get(status, discord.Colour.greyple())
    done.add_field(name="Décision", value=text[:1024], inline=False)
    return done


def vitrine_embed(request: Request, member: Any) -> discord.Embed:
    content = request.content
    embed = discord.Embed(
        title=content["titre"],
        url=content.get("lien") or None,
        description=content.get("texte") or None,
        colour=discord.Colour.blurple(),
    )
    avatar = getattr(getattr(member, "display_avatar", None), "url", None)
    embed.set_author(name=member.display_name, icon_url=avatar)
    if content.get("image"):
        embed.set_image(url=content["image"])
    embed.set_footer(text="📣 Mise en avant · réagis dans le fil")
    return embed
