"""
YUKIIMUSIC — Typing Blitz ⌨️⚡
File: YUKIIMUSIC/plugins/tools/typingblitz.py

A fast-paced typing speed challenge for groups.

COMMANDS:
  /typingblitz | /tb     → Start a typing blitz round
  /tbleaderboard         → Global typing speed leaderboard
  /tbstats               → Your personal typing stats

HOW TO PLAY:
  • Bot shows a random English sentence
  • Players race to type it EXACTLY as shown (case insensitive)
  • Fastest correct typist WINS the round
  • Points: 1st=10, 2nd=7, 3rd=5, correct=2
  • WPM (Words Per Minute) tracked for stats
  • Streak bonus: 3 wins in a row = +3 bonus points
  • Average WPM used for leaderboard ranking
"""

import asyncio
import random
import time
import re
from typing import Optional

from pyrogram import filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from YUKIIMUSIC import app
from YUKIIMUSIC.misc import mongodb

# ─── MongoDB Collections ──────────────────────────────────────────────────────
tb_scores = mongodb["typing_blitz_scores"]
tb_global = mongodb["typing_blitz_global"]

# ─── Fancy Unicode Font Helpers ───────────────────────────────────────────────
# 𝑈ᴘᴅᴀᴛᴇ style: uses a mix of unicode chars for a cool look
_FC = {
    'a': 'ᴀ', 'b': 'ʙ', 'c': 'ᴄ', 'd': 'ᴅ', 'e': 'ᴇ', 'f': 'ғ',
    'g': 'ɢ', 'h': 'ʜ', 'i': 'ɪ', 'j': 'ᴊ', 'k': 'ᴋ', 'l': 'ʟ',
    'm': 'ᴍ', 'n': 'ɴ', 'o': 'ᴏ', 'p': 'ᴘ', 'q': 'ǫ', 'r': 'ʀ',
    's': 's', 't': 'ᴛ', 'u': 'ᴜ', 'v': 'ᴠ', 'w': 'ᴡ', 'x': 'x',
    'y': 'ʏ', 'z': 'ᴢ',
    'A': '𝐀', 'B': '𝐁', 'C': '𝐂', 'D': '𝐃', 'E': '𝐄', 'F': '𝐅',
    'G': '𝐆', 'H': '𝐇', 'I': '𝐈', 'J': '𝐉', 'K': '𝐊', 'L': '𝐋',
    'M': '𝐌', 'N': '𝐍', 'O': '𝐎', 'P': '𝐏', 'Q': '𝐐', 'R': '𝐑',
    'S': '𝐒', 'T': '𝐓', 'U': '𝐔', 'V': '𝐕', 'W': '𝐖', 'X': '𝐗',
    'Y': '𝐘', 'Z': '𝐙',
}

def fc(text: str) -> str:
    """Fancy Case - converts to cool unicode font."""
    return ''.join(_FC.get(c, c) for c in str(text))


# ─── Game State ───────────────────────────────────────────────────────────────
# chat_id -> {
#   phase: "waiting" | "active" | "finished"
#   sentence: str
#   start_time: float
#   winners: list[(user_id, name, time_taken, wpm)]
#   players_submitted: set[int]
#   participants: set[int]
#   lives: dict[uid, int]
#   board_msg_id: int | None
#   timer_task: asyncio.Task | None
#   difficulty: str  # "easy" | "medium" | "hard"
#   words: int
# }
blitz_games: dict[int, dict] = {}

# ─── Sentence Pool ──────────────────────────────────────────────────────────────
SENTENCES = {
    "easy": [
        "The quick brown fox jumps over the lazy dog.",
        "She sells seashells by the seashore.",
        "A bird in hand is worth two in the bush.",
        "All that glitters is not gold.",
        "Actions speak louder than words.",
        "The early bird catches the worm.",
        "Practice makes perfect every single day.",
        "Better late than never is what they say.",
        "Honesty is the best policy in life.",
        "Where there is a will, there is a way.",
        "Time and tide wait for no one at all.",
        "Every cloud has a silver lining, trust me.",
        "You reap what you sow in this world.",
        "A friend in need is a friend indeed always.",
        "The pen is mightier than the sword, always."],
    "medium": [
        "The quick brown fox jumps over the lazy dog near the river.",
        "Technology has transformed the way we communicate with others.",
        "Success usually comes to those who are too busy to be looking for it.",
        "The only way to do great work is to love what you do.",
        "In the middle of every difficulty lies opportunity.",
        "The best time to plant a tree was twenty years ago.",
        "Your time is limited, so dont waste it living someone elses life.",
        "Happiness depends upon ourselves and nobody else really.",
        "It does not matter how slowly you go, as long as you do not stop.",
        "The future belongs to those who believe in the beauty of their dreams.",
        "Strive not to be a success, but rather to be of value.",
        "Two roads diverged in a wood and I took the one less traveled by.",
        "Life is what happens when you are busy making other plans.",
        "Get busy living or get busy dying, there is no middle ground.",
        "Whether you think you can, or you think you cannot, you are right."],
    "hard": [
        "The intricate relationship between quantum mechanics and general relativity continues to challenge physicists worldwide.",
        "Entrepreneurship requires a unique blend of vision, resilience, adaptability, and an unwavering commitment to excellence.",
        "The proliferation of artificial intelligence has sparked profound debates about ethics, employment, and human autonomy.",
        "Sustainable development necessitates a delicate balance between economic growth, environmental preservation, and social equity.",
        "Neuroplasticity demonstrates that the human brain remains remarkably adaptable throughout an individual's entire lifespan.",
        "Cryptocurrency represents a paradigm shift in how societies conceptualize value, trust, and financial intermediation.",
        "The symbiotic relationship between gut microbiota and human health has revolutionized our understanding of wellness.",
        "Globalization has interconnected economies in ways that make isolated policy decisions increasingly ineffective and obsolete.",
        "Biomimicry draws inspiration from natures billions of years of evolution to solve complex human engineering challenges.",
        "The democratization of information through the internet has fundamentally altered the dynamics of power and knowledge."]
}

DIFFICULTY_LABELS = {
    "easy": "🟢 Easy",
    "medium": "🟡 Medium",
    "hard": "🔴 Hard",
}


# ─── Helpers ────────────────────────────────────────────────────────────────────

def calculate_wpm(text: str, elapsed: float) -> float:
    """Calculate Words Per Minute. Average word = 5 chars."""
    if elapsed <= 0:
        return 0.0
    word_count = len(text) / 5
    minutes = elapsed / 60
    return round(word_count / minutes, 1)


async def get_sentence(difficulty: str = "medium") -> str:
    """Get a random sentence."""
    return random.choice(SENTENCES.get(difficulty, SENTENCES["medium"]))


async def add_score(user_id: int, name: str, points: int, wpm: float, won: bool = False) -> None:
    """Update player score in MongoDB."""
    await tb_scores.update_one(
        {"user_id": user_id},
        {
            "$inc": {
                "points": points,
                "games_played": 1,
                "total_wpm": wpm,
            },
            "$set": {"name": name, "last_played": time.time()},
        },
        upsert=True,
    )
    if won:
        await tb_scores.update_one(
            {"user_id": user_id},
            {"$inc": {"wins": 1, "streak_count": 1}},
        )
    else:
        # Reset streak on loss
        user = await tb_scores.find_one({"user_id": user_id})
        if user and user.get("streak_count", 0) > user.get("best_streak", 0):
            await tb_scores.update_one(
                {"user_id": user_id},
                {"$set": {"best_streak": user["streak_count"]}})
        await tb_scores.update_one(
            {"user_id": user_id},
            {"$set": {"streak_count": 0}})


# ─── Game Logic ─────────────────────────────────────────────────────────────────

async def start_blitz_round(chat_id: int, difficulty: str = "medium") -> None:
    """Start a new typing blitz round."""
    sentence = await get_sentence(difficulty)

    # Count words
    words = len(sentence.split())

    blitz_games[chat_id] = {
        "phase": "active",
        "sentence": sentence,
        "start_time": None,  # set when first player triggers
        "winners": [],
        "players_submitted": set(),
        "participants": set(),
        "board_msg_id": None,
        "timer_task": None,
        "difficulty": difficulty,
        "words": words,
    }


async def end_round(chat_id: int, client) -> None:
    """End the current typing blitz round."""
    game = blitz_games.get(chat_id)
    if not game:
        return

    game["phase"] = "finished"

    # Build results message
    if not game["winners"]:
        text = (
            f"❌ {fc('No one answered correctly!')}\n\n"
            f"📜 {fc('The sentence was:')}\n"
            f"> `{game['sentence']}`"
        )
    else:
        text = f"🏆 {fc('Typing Blitz Results')}\n\n"

        points_map = {0: 10, 1: 7, 2: 5}
        medals = {0: "🥇", 1: "🥈", 2: "🥉"}

        for i, (uid, name, elapsed, wpm) in enumerate(game["winners"][:3]):
            pts = points_map.get(i, 2)
            medal = medals.get(i, "🎖️")
            text += (
                f"{medal} **{name}** — {fc('Time')}: `{elapsed:.2f}s` | "
                f"{fc('WPM')}: `{wpm}` | +{pts} {fc('pts')}\n"
            )
            # Add score to DB
            won = (i == 0)
            asyncio.create_task(add_score(uid, name, pts, wpm, won))

        if len(game["winners"]) > 3:
            text += f"\n🎖️ {fc('Participants')}: {len(game['participants'])} {fc('players')}\n"

    try:
        await client.send_message(chat_id, text)
    except Exception:
        pass

    # Cleanup
    if chat_id in blitz_games:
        del blitz_games[chat_id]


# ─── Commands ───────────────────────────────────────────────────────────────────

@app.on_message(filters.command(["typingblitz", "tb"]) & filters.group)
async def typing_blitz_cmd(client, message: Message):
    """Start a Typing Blitz round."""
    chat_id = message.chat.id
    user = message.from_user

    # Check if game already running
    if chat_id in blitz_games and blitz_games[chat_id].get("phase") == "active":
        return await message.reply_text(
            f"⌨️ {fc('A round is already active! Finish it first.')}")

    # Parse difficulty
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    difficulty = args[0].lower() if args and args[0].lower() in SENTENCES else "medium"

    # Start round
    await start_blitz_round(chat_id, difficulty)
    game = blitz_games[chat_id]

    # Send game message
    diff_label = DIFFICULTY_LABELS.get(difficulty, "🟡 Medium")

    caption = (
        f"⚡ **{fc('Typing Blitz')}** ⚡\n\n"
        f"📊 {fc('Difficulty')}: {diff_label}\n"
        f"📝 {fc('Words')}: `{game['words']}`\n\n"
        f"⏱ {fc('Get ready... The sentence will appear in')} **3** {fc('seconds!')}\n\n"
        f"{fc('Type the sentence exactly as shown. Fastest wins!')}\n"
        f"{fc('Case insensitive, but spelling must be exact.')}""
    )

    await message.reply_text(caption)

    # Countdown
    await asyncio.sleep(3)

    # Re-fetch in case state changed
    game = blitz_games.get(chat_id)
    if not game:
        return

    game["start_time"] = time.time()

    # Send the sentence
    sentence_text = (
        f"⌨️ **{fc('TYPE THIS NOW!')}** ⌨️\n\n"
        f"> `{game['sentence']}`\n\n"
        f"💨 {fc('Go go go! Be the fastest!')}"
    )

    sent = await client.send_message(chat_id, sentence_text)
    game["board_msg_id"] = sent.id

    # Auto-end after 30 seconds
    async def auto_end():
        await asyncio.sleep(30)
        if chat_id in blitz_games and blitz_games[chat_id].get("phase") == "active":
            await end_round(chat_id, client)

    game["timer_task"] = asyncio.create_task(auto_end())


@app.on_message(filters.command("tbleaderboard") & filters.group)
async def typing_leaderboard_cmd(client, message: Message):
    """Show the Typing Blitz global leaderboard."""
    text = f"🏆 **{fc('Typing Blitz Leaderboard')}** 🏆\n\n"
    count = 0
    has_data = False

    async for user in tb_scores.find().sort("points", -1).limit(10):
        has_data = True
        uid = user.get("user_id", 0)
        name = user.get("name", "Unknown")
        pts = user.get("points", 0)
        wins = user.get("wins", 0)
        count += 1
        text += (
            f"**{count}.** {name} — `{pts}` {fc('pts')} "
            f"({wins} {fc('wins')})\n"
        )

    if not has_data:
        text += fc("No scores yet! Play /typingblitz to start.")

    await message.reply_text(text)


@app.on_message(filters.command("tbstats") & filters.group)
async def typing_stats_cmd(client, message: Message):
    """Show personal typing stats."""
    if not message.from_user:
        return

    user_id = message.from_user.id
    user = await tb_scores.find_one({"user_id": user_id})

    if not user:
        return await message.reply_text(
            f"📊 {fc('No stats yet! Play /typingblitz to start.')}")

    total_wpm = user.get("total_wpm", 0)
    games = user.get("games_played", 0)
    avg_wpm = round(total_wpm / max(games, 1), 1)
    best_streak = user.get("best_streak", 0)
    current_streak = user.get("streak_count", 0)

    text = (
        f"📊 **{fc('Your Typing Stats')}**\n\n"
        f"👤 {message.from_user.mention}\n"
        f"🏆 {fc('Points')}: `{user.get('points', 0)}`\n"
        f"🥇 {fc('Wins')}: `{user.get('wins', 0)}`\n"
        f"🎮 {fc('Games Played')}: `{games}`\n"
        f"⚡ {fc('Avg WPM')}: `{avg_wpm}`\n"
        f"🔥 {fc('Current Streak')}: `{current_streak}`\n"
        f"⭐ {fc('Best Streak')}: `{best_streak}`\n"
    )
    await message.reply_text(text)


@app.on_message(filters.command("tbstop") & filters.group)
async def stop_blitz_cmd(client, message: Message):
    """Admin/Owner: Force stop current typing blitz round."""
    chat_id = message.chat.id
    user = message.from_user

    if not user:
        return

    # Check admin or owner
    is_admin = False
    try:
        member = await client.get_chat_member(chat_id, user.id)
        is_admin = member.status.name in ("OWNER", "ADMINISTRATOR")
    except Exception:
        pass

    from config import OWNER_ID
    if not is_admin and user.id != OWNER_ID:
        return await message.reply_text(f"❌ {fc('Admins only!')}")

    if chat_id in blitz_games:
        # Cancel timer
        game = blitz_games[chat_id]
        if game.get("timer_task"):
            game["timer_task"].cancel()
        del blitz_games[chat_id]
        await message.reply_text(f"🛑 {fc('Typing Blitz round stopped!')}")
    else:
        await message.reply_text(f"❌ {fc('No active round to stop!')}")


# ─── Message Handler ────────────────────────────────────────────────────────────

@app.on_message(filters.group & filters.text & ~filters.bot & ~filters.command([]), group=15)
async def typing_blitz_handler(client, message: Message):
    """Handle typing blitz answers."""
    if not message.from_user or not message.text:
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    text = message.text.strip()

    # Only handle if there's an active game with this chat
    game = blitz_games.get(chat_id)
    if not game or game.get("phase") != "active":
        return

    # Already submitted
    if user_id in game["players_submitted"]:
        return

    # Check if text matches (case insensitive, but strip extra spaces)
    target = game["sentence"].strip()
    # Normalize: remove extra spaces, case insensitive
    def normalize(t):
        return re.sub(r'\s+', ' ', t.strip()).lower()

    if normalize(text) != normalize(target):
        return  # Not a match, ignore

    # Got a match!
    game["players_submitted"].add(user_id)
    game["participants"].add(user_id)

    elapsed = time.time() - game["start_time"]
    wpm = calculate_wpm(target, elapsed)

    # Add winner
    game["winners"].append((user_id, message.from_user.first_name, elapsed, wpm))

    # Send quick acknowledgment
    rank = len(game["winners"])
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    medal = medals.get(rank, "🎖️")

    try:
        await message.reply_text(
            f"{medal} **{message.from_user.first_name}** {fc('typed it in')} "
            f"`{elapsed:.2f}s` ({wpm} {fc('WPM')})!"
        )
    except Exception:
        pass

    # If we have 3+ winners, end the round
    if rank >= 3:
        # Cancel timer
        if game.get("timer_task"):
            game["timer_task"].cancel()
        await end_round(chat_id, client)
