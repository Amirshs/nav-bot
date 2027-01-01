import os
import json
from datetime import datetime, timezone
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

# ================= BEÁLLÍTÁSOK =================
LEADER_ROLE_ID = 1526771214104920089           # Vezetőségi rang ID (csak ők pontozhatnak és adhatnak Rank Up-ot)
NOTIFY_CHANNEL_ID = 1587652368546140190        # Opcionális értesítő csatorna ID (0 = kikapcsolva)
DATA_FILE = os.getenv("DATA_FILE", "nav_threads.json")

POINT_ACTIONS = {
    "akcio": ("Akcióparancsnokság", 4),
    "tusz": ("Túsztárgyaló", 3),
    "kihallgatas": ("Kihallgatás", 5),
}

# Ranglétra sorrendben:
# role_id: a Rank Up gombhoz használt Discord rang ID (ha 0, csak a naplóban léptet)
RANKS = [
    {"name": "Őrmester",        "role_id": 0, "next_points": 30,   "next_days": 0},
    {"name": "Törzsőrmester",   "role_id": 0, "next_points": 40,   "next_days": 0},
    {"name": "Főtörzsőrmester", "role_id": 0, "next_points": 60,   "next_days": 0},
    {"name": "Zászlós",         "role_id": 0, "next_points": 70,   "next_days": 0},
    {"name": "Törzszászlós",    "role_id": 0, "next_points": 80,   "next_days": 0},
    {"name": "Főtörzszászlós",  "role_id": 0, "next_points": 55,   "next_days": 0},
    {"name": "Hadnagy",         "role_id": 0, "next_points": 73,   "next_days": 22},
    {"name": "Főhadnagy",       "role_id": 0, "next_points": 80,   "next_days": 26},
    {"name": "Százados",        "role_id": 0, "next_points": 85,   "next_days": 30},
    {"name": "Őrnagy",          "role_id": 0, "next_points": 120,  "next_days": 35},
    {"name": "Vezérőrnagy",     "role_id": 0, "next_points": None, "next_days": 0},
]
# ===============================================


def load_data() -> dict:
    if not os.path.exists(DATA_FILE):
        return {}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_data(data: dict) -> None:
    parent = os.path.dirname(DATA_FILE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_file = f"{DATA_FILE}.tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, DATA_FILE)


def is_leader(member: discord.Member | None) -> bool:
    if not isinstance(member, discord.Member) or not LEADER_ROLE_ID:
        return False
    return any(r.id == LEADER_ROLE_ID for r in member.roles)


async def require_leader(interaction: discord.Interaction) -> bool:
    if is_leader(interaction.user if isinstance(interaction.user, discord.Member) else None):
        return True
    msg = "❌ Ezt csak a vezetőségi ranggal rendelkező tagok használhatják."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)
    return False


def get_days_on_rank(entry: dict) -> int:
    ts = entry.get("last_rankup")
    if not ts:
        return 0
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - dt).days)
    except ValueError:
        return 0


def check_rankup_ready(entry: dict) -> tuple[bool, int, int, int, int]:
    idx = max(0, min(entry.get("rank_index", 0), len(RANKS) - 1))
    rank = RANKS[idx]
    req_pts = rank["next_points"]
    req_days = rank["next_days"]
    pts = entry.get("points", 0)
    days = get_days_on_rank(entry)

    if req_pts is None:
        return False, pts, 0, days, 0

    ready = (pts >= req_pts) and (days >= req_days)
    return ready, pts, req_pts, days, req_days


def build_entry_embed(user_id: int, entry: dict) -> discord.Embed:
    idx = max(0, min(entry.get("rank_index", 0), len(RANKS) - 1))
    current_rank = RANKS[idx]
    next_rank = RANKS[idx + 1] if idx + 1 < len(RANKS) else None
    ready, pts, req_pts, days, req_days = check_rankup_ready(entry)

    if not next_rank:
        target_line = "🏆 Elérted a legmagasabb rangot (**Vezérőrnagy**)!"
        status_line = "🟢 Maximum rang elérve"
        color = discord.Color.gold()
        points_line = f"**Pontok:** **{pts}**"
    else:
        req_parts = [f"`{req_pts} pont`"]
        if req_days > 0:
            req_parts.append(f"`{req_days} nap`")
        target_line = f"**Következő rang:** {next_rank['name']} ({', '.join(req_parts)})"

        points_line = f"**Állás:** **{pts} / {req_pts} pont**"
        if req_days > 0:
            points_line += f" | **{days} / {req_days} nap**"

        if ready:
            status_line = "🟢 **Elegendő pontszám (és idő) a Rank Up-hoz!**"
            color = discord.Color.green()
        else:
            missing = []
            if pts < req_pts:
                missing.append(f"`{req_pts - pts}` pont")
            if req_days > 0 and days < req_days:
                missing.append(f"`{req_days - days}` nap")
            status_line = f"🟡 Folyamatban (hiányzik: {', '.join(missing)})"
            color = discord.Color.blurple()

    history = entry.get("history", [])
    lines = "\n".join(f"• {item}" for item in history[-12:]) if history else "*Még nincs rögzített esemény.*"

    return discord.Embed(
        title="📋 NAV Szerepnapló & Ranglétra",
        description=(
            f"**Tag:** <@{user_id}>\n"
            f"**Jelenlegi rang:** {current_rank['name']}\n"
            f"{target_line}\n"
            f"{points_line}\n"
            f"**Állapot:** {status_line}\n\n"
            f"**Gondolatmenet / Rögzített lépések:**\n{lines}"
        ),
        color=color,
    )


def find_owner_entry(data: dict, thread_id: int):
    for uid, entry in data.items():
        if entry.get("thread_id") == thread_id:
            return uid, entry
    return None, None


async def notify_rankup_ready(interaction: discord.Interaction, uid: str, entry: dict, total: int):
    idx = max(0, min(entry.get("rank_index", 0), len(RANKS) - 1))
    if idx + 1 >= len(RANKS):
        return
    next_name = RANKS[idx + 1]["name"]
    channel = interaction.channel
    if channel:
        await channel.send(
            f"🎉 <@{uid}> – **Elegendő pontszám a Rank Up-hoz!** Következő rang: **{next_name}**"
        )
    if NOTIFY_CHANNEL_ID and interaction.guild:
        notify_ch = interaction.guild.get_channel(NOTIFY_CHANNEL_ID)
        if notify_ch and isinstance(notify_ch, (discord.TextChannel, discord.Thread)):
            mention = channel.mention if channel else ""
            await notify_ch.send(
                f"📢 <@{uid}> készen áll a Rank Up-ra (**{next_name}**, {total} pont) – {mention}"
            )


async def refresh_summary_message(interaction: discord.Interaction, uid: str, entry: dict, summary_message_id: int | None = None):
    channel = interaction.channel
    if not channel:
        return
    target_id = summary_message_id or entry.get("summary_message_id")
    if target_id:
        try:
            msg = await channel.fetch_message(int(target_id))
            await msg.edit(embed=build_entry_embed(int(uid), entry), view=LeaderPointsView())
            return
        except Exception:
            pass
    if isinstance(channel, discord.Thread):
        async for msg in channel.history(limit=25):
            if msg.author == interaction.client.user and msg.embeds and msg.components:
                entry["summary_message_id"] = msg.id
                await msg.edit(embed=build_entry_embed(int(uid), entry), view=LeaderPointsView())
                break


class CustomPointsModal(discord.ui.Modal, title="Egyéb pontszám hozzáadása"):
    points_input = discord.ui.TextInput(
        label="Pontszám (pl. 5 vagy -2)",
        placeholder="Csak egész számot írj be...",
        required=True,
        max_length=5,
    )
    reason_input = discord.ui.TextInput(
        label="Indok",
        placeholder="Pl. Kiemelkedő helytállás az akció során",
        style=discord.TextStyle.short,
        required=True,
        max_length=150,
    )

    def __init__(self, target_message_id: int):
        super().__init__()
        self.target_message_id = target_message_id

    async def on_submit(self, interaction: discord.Interaction):
        if not await require_leader(interaction):
            return

        try:
            pts = int(self.points_input.value.strip())
        except ValueError:
            await interaction.response.send_message(
                "❌ Érvénytelen pontszám! Csak egész számot adj meg (pl. `5` vagy `-2`).",
                ephemeral=True,
            )
            return

        if pts == 0:
            await interaction.response.send_message("A `0` pont nem módosít az álláson.", ephemeral=True)
            return

        if not interaction.channel:
            await interaction.response.send_message("Csatorna nem érhető el.", ephemeral=True)
            return

        data = load_data()
        uid, entry = find_owner_entry(data, interaction.channel.id)
        if not entry:
            await interaction.response.send_message("Ehhez a szálhoz nem találtam naplót.", ephemeral=True)
            return

        reason = self.reason_input.value.strip()
        entry["points"] = max(0, entry.get("points", 0) + pts)
        sign = f"+{pts}" if pts > 0 else str(pts)
        entry.setdefault("history", []).append(
            f"**{sign} pont** – Egyéb: *{reason}* *(vezető: {interaction.user.display_name})*"
        )

        ready, total, _, _, _ = check_rankup_ready(entry)
        rankup_triggered = False
        if ready and not entry.get("notified", False):
            entry["notified"] = True
            rankup_triggered = True
        elif not ready:
            entry["notified"] = False

        save_data(data)
        await refresh_summary_message(interaction, uid, entry, self.target_message_id)
        await interaction.response.send_message(f"Rögzítve: **{sign} pont** – *{reason}*.", ephemeral=True)

        if rankup_triggered:
            await notify_rankup_ready(interaction, uid, entry, total)


class LeaderPointsView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def apply_action(self, interaction: discord.Interaction, action_key: str):
        if not await require_leader(interaction):
            return

        if not interaction.channel:
            await interaction.response.send_message("Csatorna nem érhető el.", ephemeral=True)
            return

        data = load_data()
        uid, entry = find_owner_entry(data, interaction.channel.id)
        if not entry:
            await interaction.response.send_message("Ehhez a szálhoz nem találtam naplót.", ephemeral=True)
            return

        label, pts = POINT_ACTIONS[action_key]
        entry["points"] = entry.get("points", 0) + pts
        entry.setdefault("history", []).append(
            f"**+{pts} pont** – {label} *(vezető: {interaction.user.display_name})*"
        )

        ready, total, _, _, _ = check_rankup_ready(entry)
        rankup_triggered = False
        if ready and not entry.get("notified", False):
            entry["notified"] = True
            rankup_triggered = True

        save_data(data)
        if interaction.message:
            await interaction.message.edit(embed=build_entry_embed(int(uid), entry), view=self)
        else:
            await refresh_summary_message(interaction, uid, entry)
        await interaction.response.send_message(f"Rögzítve: **+{pts} pont** ({label}).", ephemeral=True)

        if rankup_triggered:
            await notify_rankup_ready(interaction, uid, entry, total)

    @discord.ui.button(label="+4 Akcióparancsnokság", style=discord.ButtonStyle.primary, custom_id="nav_th_akcio", row=0)
    async def btn_akcio(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.apply_action(interaction, "akcio")

    @discord.ui.button(label="+3 Túsztárgyaló", style=discord.ButtonStyle.success, custom_id="nav_th_tusz", row=0)
    async def btn_tusz(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.apply_action(interaction, "tusz")

    @discord.ui.button(label="+5 Kihallgatás", style=discord.ButtonStyle.danger, custom_id="nav_th_kihallgatas", row=0)
    async def btn_kihallgatas(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.apply_action(interaction, "kihallgatas")

    @discord.ui.button(label="Rank Up", style=discord.ButtonStyle.success, emoji="⬆️", custom_id="nav_th_rankup", row=1)
    async def btn_rankup(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await require_leader(interaction):
            return

        if not interaction.channel:
            await interaction.response.send_message("Csatorna nem érhető el.", ephemeral=True)
            return

        data = load_data()
        uid, entry = find_owner_entry(data, interaction.channel.id)
        if not entry:
            await interaction.response.send_message("Nincs adat ehhez a szálhoz.", ephemeral=True)
            return

        idx = entry.get("rank_index", 0)
        if idx + 1 >= len(RANKS):
            await interaction.response.send_message("A tag már elérte a legmagasabb rangot.", ephemeral=True)
            return

        old_rank = RANKS[idx]
        new_rank = RANKS[idx + 1]
        member = interaction.guild.get_member(int(uid)) if interaction.guild else None

        if member and interaction.guild:
            try:
                if old_rank["role_id"]:
                    old_role = interaction.guild.get_role(old_rank["role_id"])
                    if old_role and old_role in member.roles:
                        await member.remove_roles(old_role, reason=f"NAV Rank Up: {interaction.user}")
                if new_rank["role_id"]:
                    new_role = interaction.guild.get_role(new_rank["role_id"])
                    if new_role:
                        await member.add_roles(new_role, reason=f"NAV Rank Up: {interaction.user}")
            except discord.Forbidden:
                await interaction.response.send_message(
                    "⚠️ Nincs elég jogosultságom a rangok kiosztásához! Húzd a bot rangját a NAV rangok fölé.",
                    ephemeral=True,
                )
                return

        entry["rank_index"] = idx + 1
        entry["points"] = 0
        entry["notified"] = False
        entry["last_rankup"] = datetime.now(timezone.utc).isoformat()
        entry.setdefault("history", []).append(
            f"⬆️ **Rank Up:** {old_rank['name']} → **{new_rank['name']}** *(pontok nullázva, vezető: {interaction.user.display_name})*"
        )
        save_data(data)

        if interaction.message:
            await interaction.message.edit(embed=build_entry_embed(int(uid), entry), view=self)
        else:
            await refresh_summary_message(interaction, uid, entry)

        await interaction.response.send_message(
            f"Sikeres Rank Up! <@{uid}> új rangja: **{new_rank['name']}**. Pontok lenullázva."
        )

    @discord.ui.button(label="Egyéb pontszám", style=discord.ButtonStyle.secondary, emoji="✏️", custom_id="nav_th_custom", row=1)
    async def btn_custom(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await require_leader(interaction):
            return
        msg_id = interaction.message.id if interaction.message else 0
        await interaction.response.send_modal(CustomPointsModal(msg_id))

    @discord.ui.button(label="Reset", style=discord.ButtonStyle.secondary, custom_id="nav_th_reset", row=1)
    async def btn_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await require_leader(interaction):
            return

        if not interaction.channel:
            await interaction.response.send_message("Csatorna nem érhető el.", ephemeral=True)
            return

        data = load_data()
        uid, entry = find_owner_entry(data, interaction.channel.id)
        if not entry:
            await interaction.response.send_message("Nincs adat ehhez a szálhoz.", ephemeral=True)
            return

        entry["points"] = 0
        entry["notified"] = False
        entry.setdefault("history", []).append(
            f"🔄 **Pontok nullázva** *(vezető: {interaction.user.display_name})*"
        )
        save_data(data)

        if interaction.message:
            await interaction.message.edit(embed=build_entry_embed(int(uid), entry), view=self)
        else:
            await refresh_summary_message(interaction, uid, entry)

        await interaction.response.send_message("Pontszám lenullázva.", ephemeral=True)


class RankSelect(discord.ui.Select):
    def __init__(self, source_channel_id: int):
        self.source_channel_id = source_channel_id
        options = []
        for idx, r in enumerate(RANKS):
            desc = (
                "Max rang"
                if r["next_points"] is None
                else f"Következő: {r['next_points']} pont" + (f", {r['next_days']} nap" if r["next_days"] > 0 else "")
            )
            options.append(discord.SelectOption(label=r["name"], value=str(idx), description=desc[:100]))
        super().__init__(
            placeholder="Válaszd ki a jelenlegi rendfokozatodat...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        chosen_idx = int(self.values[0])
        guild = interaction.guild
        source_channel = guild.get_channel(self.source_channel_id) if guild else None

        if not isinstance(source_channel, discord.TextChannel):
            await interaction.response.send_message("Nem találtam a közös naplószobát.", ephemeral=True)
            return

        data = load_data()
        uid = str(interaction.user.id)

        existing_id = data.get(uid, {}).get("thread_id")
        if existing_id and guild:
            existing = guild.get_thread(existing_id)
            if existing and not existing.archived:
                await interaction.response.send_message(
                    f"Már van saját részed: {existing.mention}", ephemeral=True
                )
                return

        display_name = interaction.user.display_name if isinstance(interaction.user, discord.Member) else interaction.user.name
        thread_name = f"Napló – {display_name}"[:95]
        thread = await source_channel.create_thread(
            name=thread_name,
            type=discord.ChannelType.public_thread,
            reason=f"NAV szerepnapló szál: {interaction.user}",
        )

        entry = data.get(uid, {
            "points": 0,
            "notified": False,
            "last_rankup": datetime.now(timezone.utc).isoformat(),
            "history": [],
        })
        old_idx = entry.get("rank_index")
        entry["rank_index"] = chosen_idx
        entry["thread_id"] = thread.id
        if not entry.get("last_rankup"):
            entry["last_rankup"] = datetime.now(timezone.utc).isoformat()
        if old_idx is not None and old_idx != chosen_idx:
            entry.setdefault("history", []).append(
                f"📌 **Rang beállítva:** {RANKS[old_idx]['name']} → **{RANKS[chosen_idx]['name']}**"
            )
        else:
            entry.setdefault("history", []).append(
                f"📌 **Kezdő rang beállítva:** **{RANKS[chosen_idx]['name']}**"
            )

        embed = build_entry_embed(interaction.user.id, entry)
        summary_msg = await thread.send(
            content=f"{interaction.user.mention} – ide írd be a szerep elvállalását, a vezetőség lent pontoz és adja a Rank Up-ot.",
            embed=embed,
            view=LeaderPointsView(),
        )
        entry["summary_message_id"] = summary_msg.id
        data[uid] = entry
        save_data(data)

        await interaction.response.edit_message(
            content=f"✅ Kiválasztva: **{RANKS[chosen_idx]['name']}**. Létrejött a saját részed: {thread.mention}",
            view=None,
        )


class RankSelectView(discord.ui.View):
    def __init__(self, source_channel_id: int):
        super().__init__(timeout=180)
        self.add_item(RankSelect(source_channel_id))


class OpenThreadView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Pontgyűjtő létrehozása", style=discord.ButtonStyle.green, emoji="🧵", custom_id="nav_open_thread")
    async def open_thread(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Ezt csak szöveges szobában használhatod.", ephemeral=True)
            return

        data = load_data()
        uid = str(interaction.user.id)
        existing_id = data.get(uid, {}).get("thread_id")
        if existing_id and interaction.guild:
            existing = interaction.guild.get_thread(existing_id)
            if existing and not existing.archived:
                await interaction.response.send_message(f"Már van saját részed: {existing.mention}", ephemeral=True)
                return

        await interaction.response.send_message(
            "Válaszd ki, milyen rendfokozatban vagy jelenleg, és megnyitom a naplószáladat:",
            view=RankSelectView(interaction.channel.id),
            ephemeral=True,
        )


class NavThreadBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        self.add_view(OpenThreadView())
        self.add_view(LeaderPointsView())
        await self.tree.sync()

    async def on_ready(self):
        print(f"NAV Ranglétra Bot online: {self.user}")


bot = NavThreadBot()


@bot.tree.command(name="setup", description="Kihelyezi a szálnyitó panelt (Admin)")
@app_commands.checks.has_permissions(administrator=True)
async def setup(interaction: discord.Interaction):
    if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
        await interaction.response.send_message("Csak szöveges csatornában használható.", ephemeral=True)
        return

    embed = discord.Embed(
        title="🏢 NAV – Közös Szerepnapló & Ranglétra",
        description=(
            "Kattints a gombra, válaszd ki a jelenlegi rendfokozatodat, és létrejön a saját részed!\n"
            "• **Akcióparancsnokság:** 4 pont\n"
            "• **Túsztárgyaló:** 3 pont\n"
            "• **Kihallgatás:** 5 pont\n\n"
            "A **vezetőség** a szálban található gombokkal adja a pontokat és a **Rank Up**-ot."
        ),
        color=discord.Color.dark_blue(),
    )
    await interaction.channel.send(embed=embed, view=OpenThreadView())
    await interaction.response.send_message("Panel kihelyezve.", ephemeral=True)


@bot.tree.command(name="rang_szinkron", description="Átállítja egy tag naplójában a rangot a megadott indexre (Vezetőség)")
async def rang_szinkron(interaction: discord.Interaction, tag: discord.Member, sorszam: int):
    if not await require_leader(interaction):
        return

    if sorszam < 1 or sorszam > len(RANKS):
        await interaction.response.send_message(f"1 és {len(RANKS)} közötti számot adj meg.", ephemeral=True)
        return

    data = load_data()
    entry = data.get(str(tag.id))
    if not entry:
        await interaction.response.send_message("Ennek a tagnak még nincs naplóbejegyzése.", ephemeral=True)
        return

    old_idx = entry.get("rank_index", 0)
    new_idx = sorszam - 1
    entry["rank_index"] = new_idx
    entry["notified"] = False
    entry.setdefault("history", []).append(
        f"🔁 **Vezetői rangmódosítás:** {RANKS[old_idx]['name']} → **{RANKS[new_idx]['name']}** *(vezető: {interaction.user.display_name})*"
    )
    save_data(data)

    thread_id = entry.get("thread_id")
    thread = interaction.guild.get_thread(thread_id) if (interaction.guild and thread_id) else None
    if thread:
        summary_id = entry.get("summary_message_id")
        updated = False
        if summary_id:
            try:
                msg = await thread.fetch_message(int(summary_id))
                await msg.edit(embed=build_entry_embed(tag.id, entry), view=LeaderPointsView())
                updated = True
            except Exception:
                updated = False
        if not updated:
            async for msg in thread.history(limit=25):
                if msg.author == bot.user and msg.embeds and msg.components:
                    entry["summary_message_id"] = msg.id
                    save_data(data)
                    await msg.edit(embed=build_entry_embed(tag.id, entry), view=LeaderPointsView())
                    break

    await interaction.response.send_message(f"{tag.mention} új rangja a naplóban: **{RANKS[new_idx]['name']}**.", ephemeral=True)


bot.run(os.environ["DISCORD_TOKEN"])
