"""
Tail Words - A Discord Word-Chain Game Bot

Each player submits a word that must start with the last letter of the
previous valid word. Valid words earn points based on their Scrabble-like
score; invalid words deduct 10 points.

Commands:
  /setup        (Admin) Set the channel where /submit is available.
  /submit       Submit a word to the chain.
  /stats        View game statistics for yourself or another player.
  /leaderboard  View the server leaderboard for a given statistic.
  /clear        (Admin) Reset all game statistics for a player.
"""

import csv
import json
import os
import sys
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from keep_alive import keep_alive

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORDS_FILE = os.path.join(BASE_DIR, "words.txt")
CSV_FILE = os.path.join(BASE_DIR, "words.csv")
DATA_FILE = os.path.join(BASE_DIR, "game_data.json")

BOT_TOKEN = os.environ.get("BOT_TOKEN")

# Embed colours
COLOUR_DEFAULT = 0x0080FF   # #0080FF — used unless otherwise specified
COLOUR_VALID = 0x00FF00     # #00FF00 — valid submission
COLOUR_INVALID = 0xFF0000   # #FF0000 — invalid submission

# Unlock threshold for average statistics
AVG_UNLOCK_THRESHOLD = 20

# Penalty for an invalid submission
INVALID_PENALTY = 10

# How many recent submissions to track for the "no repeat" rule
RECENT_WINDOW = 100

# ---------------------------------------------------------------------------
# Word data
# ---------------------------------------------------------------------------

valid_words: set[str] = set()
word_scores: dict[str, int] = {}


def load_word_data() -> None:
    """Load the valid-word set and word-score map from disk."""
    global valid_words, word_scores

    # words.txt — one uppercase word per line
    with open(WORDS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            word = line.strip()
            if word:
                valid_words.add(word.upper())

    # words.csv — column A: word, column B: integer score
    with open(CSV_FILE, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if len(row) >= 2:
                word = row[0].strip().upper()
                try:
                    score = int(row[1].strip())
                    word_scores[word] = score
                except (ValueError, IndexError):
                    pass

    print(f"Loaded {len(valid_words):,} valid words "
          f"and {len(word_scores):,} word scores.")


# ---------------------------------------------------------------------------
# Game-data persistence (JSON)
# ---------------------------------------------------------------------------

def _empty_guild_data() -> dict:
    return {
        "channel_id": None,      # int | None  — the designated game channel
        "last_word": None,       # str | None   — last valid word (uppercase)
        "last_letter": None,     # str | None   — required starting letter
        "recent_words": [],      # list[str]    — last RECENT_WINDOW submissions
        "players": {},           # dict[str, dict]
    }


def _empty_player_data() -> dict:
    return {
        "total_valid_score": 0,   # sum of all valid word scores
        "total_words": 0,         # count of valid submissions
        "fails": 0,               # count of invalid submissions
        "last_20_scores": [],     # scores of the last 20 valid submissions
    }


def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {"guilds": {}}


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_guild_data(data: dict, guild_id: int) -> dict:
    key = str(guild_id)
    if key not in data["guilds"]:
        data["guilds"][key] = _empty_guild_data()
    return data["guilds"][key]


def get_player_data(guild_data: dict, user_id: int) -> dict:
    key = str(user_id)
    if key not in guild_data["players"]:
        guild_data["players"][key] = _empty_player_data()
    return guild_data["players"][key]


# ---------------------------------------------------------------------------
# Derived statistics
# ---------------------------------------------------------------------------

def calc_score(pd: dict) -> int:
    """Current score = total valid word scores - penalty * fails."""
    return pd["total_valid_score"] - INVALID_PENALTY * pd["fails"]


def calc_all_time_avg(pd: dict) -> float:
    if pd["total_words"] == 0:
        return 0.0
    return round(pd["total_valid_score"] / pd["total_words"], 2)


def calc_last_20_avg(pd: dict) -> float:
    scores = pd["last_20_scores"]
    if not scores:
        return 0.0
    return round(sum(scores) / len(scores), 2)


def calc_accuracy(pd: dict) -> Optional[float]:
    total = pd["total_words"] + pd["fails"]
    if total == 0:
        return None
    return round(pd["total_words"] / total * 100, 2)


# ---------------------------------------------------------------------------
# Word validation
# ---------------------------------------------------------------------------

def validate_word(word_upper: str, guild_data: dict) -> tuple[bool, str]:
    """
    Check a word (already uppercased) against the five game rules.
    Returns (is_valid, fail_reason).  fail_reason is empty when valid.
    """
    # Rule 1 — length >= 2
    if len(word_upper) < 2:
        return False, "The word must be at least 2 letters long."

    # Rule 2 — only letters
    if not word_upper.isalpha():
        return False, "The word can only contain letters (A-Z, a-z)."

    # Rule 3 — must start with the last letter of the previous valid word
    last_letter = guild_data.get("last_letter")
    if last_letter is not None and word_upper[0] != last_letter:
        last_word = guild_data.get("last_word", "???")
        return (False,
                f"The word must start with the letter '**{last_letter}**' "
                f"(the last letter of the previous word '**{last_word}**').")

    # Rule 4 — not repeated within the last 100 submissions
    recent = guild_data.get("recent_words", [])
    if word_upper in recent:
        return (False,
                "This word has already been submitted within the last "
                f"{RECENT_WINDOW} submissions.")

    # Rule 5 — must exist in the word list
    if word_upper not in valid_words:
        return False, "The word is not in the valid word list."

    return True, ""


# ---------------------------------------------------------------------------
# Bot setup
# ---------------------------------------------------------------------------

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

_command_tree_synced = False


@bot.event
async def on_ready():
    global _command_tree_synced
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    if not _command_tree_synced:
        try:
            synced = await bot.tree.sync()
            _command_tree_synced = True
            print(f"Synced {len(synced)} slash commands.")
        except Exception as e:
            print(f"Failed to sync commands: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# /setup  (admin-only, ephemeral response)
# ---------------------------------------------------------------------------

@bot.tree.command(
    name="setup",
    description="Set the text channel where the /submit command will be available.",
)
@app_commands.describe(
    channel="The text channel to designate as the Tail Words game channel.",
)
@app_commands.checks.has_permissions(administrator=True)
async def setup(interaction: discord.Interaction,
                channel: discord.TextChannel):
    data = load_data()
    guild_data = get_guild_data(data, interaction.guild_id)
    guild_data["channel_id"] = channel.id
    save_data(data)

    await interaction.response.send_message(
        f"✅ **Tail Words** game channel has been set to {channel.mention}.\n"
        f"Players can now use `/submit` in that channel to submit words.",
        ephemeral=True,
    )


@setup.error
async def setup_error(interaction: discord.Interaction,
                      error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message(
            "❌ You need **Administrator** permissions to use this command.",
            ephemeral=True,
        )


# ---------------------------------------------------------------------------
# /submit  (public embed response)
# ---------------------------------------------------------------------------

@bot.tree.command(
    name="submit",
    description="Submit a word to the Tail Words word-chain game.",
)
@app_commands.describe(
    word="The word to submit (2-60 letters). It must continue the chain!",
)
async def submit(interaction: discord.Interaction,
                 word: app_commands.Range[str, 2, 60]):
    # Guild-only
    if interaction.guild is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.", ephemeral=True)
        return

    data = load_data()
    guild_data = get_guild_data(data, interaction.guild_id)

    # Must have been set up first
    if guild_data["channel_id"] is None:
        await interaction.response.send_message(
            "❌ The Tail Words game has not been set up yet. "
            "An admin needs to use `/setup` first.",
            ephemeral=True,
        )
        return

    # Must be used in the designated channel
    if interaction.channel_id != guild_data["channel_id"]:
        await interaction.response.send_message(
            "❌ You can only submit words in the designated Tail Words "
            "game channel.",
            ephemeral=True,
        )
        return

    word_upper = word.upper()
    player_data = get_player_data(guild_data, interaction.user.id)

    # --- validate ---
    is_valid, fail_reason = validate_word(word_upper, guild_data)

    # Record the submission in the recent-words window (valid or not)
    guild_data["recent_words"].append(word_upper)
    if len(guild_data["recent_words"]) > RECENT_WINDOW:
        guild_data["recent_words"].pop(0)

    if is_valid:
        # --- valid submission ---
        ws = word_scores.get(word_upper, 0)

        player_data["total_valid_score"] += ws
        player_data["total_words"] += 1
        player_data["last_20_scores"].append(ws)
        if len(player_data["last_20_scores"]) > 20:
            player_data["last_20_scores"].pop(0)

        guild_data["last_word"] = word_upper
        guild_data["last_letter"] = word_upper[-1]

        save_data(data)

        current_score = calc_score(player_data)

        embed = discord.Embed(
            title="✅ Valid Submission!",
            colour=COLOUR_VALID,
        )
        embed.add_field(name="Player", value=interaction.user.mention,
                        inline=False)
        embed.add_field(name="Word", value=f"**{word_upper}**", inline=True)
        embed.add_field(name="Word Score", value=f"**+{ws}**", inline=True)
        embed.add_field(name="Next Letter",
                        value=f"**{word_upper[-1]}**", inline=True)
        embed.add_field(name="Total Score",
                        value=f"**{current_score}**", inline=False)
        embed.set_footer(text="Tail Words")

        await interaction.response.send_message(embed=embed)

    else:
        # --- invalid submission ---
        player_data["fails"] += 1
        save_data(data)

        current_score = calc_score(player_data)

        embed = discord.Embed(
            title="❌ Invalid Submission!",
            colour=COLOUR_INVALID,
        )
        embed.add_field(name="Player", value=interaction.user.mention,
                        inline=False)
        embed.add_field(name="Word", value=f"**{word_upper}**", inline=True)
        embed.add_field(name="Reason", value=fail_reason, inline=False)
        embed.add_field(name="Penalty",
                        value=f"**-{INVALID_PENALTY} points**", inline=True)
        embed.add_field(name="Total Score",
                        value=f"**{current_score}**", inline=True)
        embed.set_footer(text="Tail Words")

        await interaction.response.send_message(embed=embed)


# ---------------------------------------------------------------------------
# /stats  (public embed response)
# ---------------------------------------------------------------------------

@bot.tree.command(
    name="stats",
    description="View Tail Words game statistics for yourself or another player.",
)
@app_commands.describe(
    player="The player whose statistics you want to view (defaults to you).",
)
async def stats(interaction: discord.Interaction,
                player: Optional[discord.Member] = None):
    if interaction.guild is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.", ephemeral=True)
        return

    if player is None:
        player = interaction.user

    data = load_data()
    guild_data = get_guild_data(data, interaction.guild_id)
    pd = get_player_data(guild_data, player.id)

    score = calc_score(pd)
    total_words = pd["total_words"]
    fails = pd["fails"]
    accuracy = calc_accuracy(pd)

    unlocked = total_words >= AVG_UNLOCK_THRESHOLD

    if unlocked:
        all_time_avg = f"**{calc_all_time_avg(pd):.2f}**"
        last_20_avg = f"**{calc_last_20_avg(pd):.2f}**"
    else:
        all_time_avg = (f"🔒 Unlocks at {AVG_UNLOCK_THRESHOLD} valid "
                        f"submissions (currently {total_words}/"
                        f"{AVG_UNLOCK_THRESHOLD})")
        last_20_avg = (f"🔒 Unlocks at {AVG_UNLOCK_THRESHOLD} valid "
                       f"submissions (currently {total_words}/"
                       f"{AVG_UNLOCK_THRESHOLD})")

    acc_display = f"**{accuracy}%**" if accuracy is not None else "**N/A**"

    embed = discord.Embed(
        title="📊 Player Statistics",
        description=f"Statistics for {player.mention}",
        colour=COLOUR_DEFAULT,
    )
    embed.add_field(name="Score", value=f"**{score}**", inline=True)
    embed.add_field(name="All-Time Average", value=all_time_avg, inline=True)
    embed.add_field(name="Last 20 Words Average",
                    value=last_20_avg, inline=True)
    embed.add_field(name="Total Words", value=f"**{total_words}**",
                    inline=True)
    embed.add_field(name="Fails", value=f"**{fails}**", inline=True)
    embed.add_field(name="Accuracy", value=acc_display, inline=True)

    if player.display_avatar:
        embed.set_thumbnail(url=player.display_avatar.url)

    embed.set_footer(text="Tail Words")

    await interaction.response.send_message(embed=embed)


# ---------------------------------------------------------------------------
# /leaderboard  (public embed response)
# ---------------------------------------------------------------------------

@bot.tree.command(
    name="leaderboard",
    description="View the server leaderboard for a given statistic.",
)
@app_commands.describe(
    stat="The statistic to rank players by.",
)
@app_commands.choices(stat=[
    app_commands.Choice(name="Score", value="score"),
    app_commands.Choice(name="All-Time Average", value="all_time_avg"),
    app_commands.Choice(name="Last 20 Words Average", value="last_20_avg"),
])
async def leaderboard(interaction: discord.Interaction,
                      stat: app_commands.Choice[str]):
    if interaction.guild is None:
        await interaction.response.send_message(
            "❌ This command can only be used in a server.", ephemeral=True)
        return

    data = load_data()
    guild_data = get_guild_data(data, interaction.guild_id)
    players = guild_data["players"]

    # Build a flat list of player stat dicts
    rows = []
    for uid_str, pd in players.items():
        rows.append({
            "user_id": uid_str,
            "score": calc_score(pd),
            "total_words": pd["total_words"],
            "fails": pd["fails"],
            "accuracy": calc_accuracy(pd),
            "all_time_avg": calc_all_time_avg(pd),
            "last_20_avg": calc_last_20_avg(pd),
        })

    show_extra = True

    if stat.value == "score":
        rows.sort(key=lambda r: r["score"], reverse=True)
        title = "🏆 Score Leaderboard"
        value_key = "score"
        value_suffix = " pts"

    elif stat.value == "all_time_avg":
        # Only players who have unlocked this stat (>= 20 valid submissions)
        rows = [r for r in rows if r["total_words"] >= AVG_UNLOCK_THRESHOLD]
        rows.sort(key=lambda r: r["all_time_avg"], reverse=True)
        title = "🏆 All-Time Average Leaderboard"
        value_key = "all_time_avg"
        value_suffix = " avg"

    else:  # last_20_avg
        rows = [r for r in rows if r["total_words"] >= AVG_UNLOCK_THRESHOLD]
        rows.sort(key=lambda r: r["last_20_avg"], reverse=True)
        title = "🏆 Last 20 Words Average Leaderboard"
        value_key = "last_20_avg"
        value_suffix = " avg"
        show_extra = False

    top = rows[:10]

    embed = discord.Embed(title=title, colour=COLOUR_DEFAULT)

    if not top:
        if stat.value == "score":
            embed.description = (
                "No submissions yet. Be the first to play!")
        else:
            embed.description = (
                f"No players have unlocked this statistic yet. "
                f"Players need **{AVG_UNLOCK_THRESHOLD} valid submissions** "
                f"to unlock average statistics.")
    else:
        lines = []
        medals = ["🥇", "🥈", "🥉"]
        for i, r in enumerate(top):
            rank = medals[i] if i < 3 else f"**{i + 1}.**"

            main_val = r[value_key]
            if isinstance(main_val, float):
                main_str = f"{main_val:.2f}"
            else:
                main_str = str(main_val)

            line = f"{rank} <@{r['user_id']}> — **{main_str}{value_suffix}**"

            if show_extra:
                acc = r["accuracy"]
                acc_str = f"{acc}%" if acc is not None else "N/A"
                line += f"  ·  {r['total_words']} words  ·  {acc_str} accuracy"

            lines.append(line)

        embed.description = "\n".join(lines)

    embed.set_footer(text="Tail Words")

    await interaction.response.send_message(embed=embed)


# ---------------------------------------------------------------------------
# /clear  (admin-only, ephemeral response)
# ---------------------------------------------------------------------------

@bot.tree.command(
    name="clear",
    description="Reset all Tail Words game statistics for a player.",
)
@app_commands.describe(
    player="The player whose statistics will be reset.",
)
@app_commands.checks.has_permissions(administrator=True)
async def clear(interaction: discord.Interaction,
                player: discord.Member):
    data = load_data()
    guild_data = get_guild_data(data, interaction.guild_id)
    uid_str = str(player.id)

    if uid_str in guild_data["players"]:
        guild_data["players"][uid_str] = _empty_player_data()
        save_data(data)
        await interaction.response.send_message(
            f"✅ All Tail Words game statistics for {player.mention} "
            f"have been reset to zero.",
            ephemeral=True,
        )
    else:
        await interaction.response.send_message(
            f"ℹ️ {player.mention} has no Tail Words statistics to reset.",
            ephemeral=True,
        )


@clear.error
async def clear_error(interaction: discord.Interaction,
                      error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message(
            "❌ You need **Administrator** permissions to use this command.",
            ephemeral=True,
        )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    if not BOT_TOKEN:
        print("ERROR: BOT_TOKEN environment variable is not set.",
              file=sys.stderr)
        sys.exit(1)

    print("Loading word data...")
    load_word_data()

    print("Starting keep-alive web server...")
    keep_alive()

    print("Starting Discord bot...")
    bot.run(BOT_TOKEN)


if __name__ == "__main__":
    main()
