# Tail Words — Discord Word-Chain Bot

A Discord bot for the **Tail Words** word-chain game. Each player submits a
word that must start with the last letter of the previous valid word. Valid
words earn points based on their Scrabble-like letter scores; invalid words
cost 10 points.

**Example chain:**  APPLE → ELEPHANT → TIGER → RABBIT → TOMATO → ORANGE

---

## Features

- **Word-chain gameplay** — submit words that continue the chain.
- **Score tracking** — each valid word adds its Scrabble-like score; each
  invalid word deducts 10 points.
- **Player statistics** — Score, All-Time Average, Last 20 Words Average,
  Total Words, Fails, and Accuracy.
- **Server leaderboards** — top 10 rankings for Score, All-Time Average,
  and Last 20 Words Average.
- **Admin controls** — set the game channel and reset player stats.

---

## Commands

| Command | Permissions | Response | Description |
|---|---|---|---|
| `/setup` | Administrator | Private (ephemeral) | Designate the text channel where `/submit` is available. |
| `/submit` | Everyone | Public embed | Submit a word (2–60 letters) to the chain. |
| `/stats` | Everyone | Public embed | View statistics for yourself or another player. |
| `/leaderboard` | Everyone | Public embed | View the server's top 10 for a chosen statistic. |
| `/clear` | Administrator | Private (ephemeral) | Reset all game statistics for a player. |

### Command Arguments

| Command | Argument | Required | Description |
|---|---|---|---|
| `/setup` | `channel` | Yes | Pick from the server's text channels. |
| `/submit` | `word` | Yes | 2–60 characters. |
| `/stats` | `player` | No | Defaults to you. Pick from server members. |
| `/leaderboard` | `stat` | Yes | "Score", "All-Time Average", or "Last 20 Words Average". |
| `/clear` | `player` | Yes | Pick from server members. |

---

## Game Rules

1. **Minimum length** — the word must be at least 2 letters long.
2. **Letters only** — the word may only contain uppercase or lowercase
   letters (A–Z, a–z).
3. **Chain rule** — unless it is the first word in the server, the word
   must start with the last letter of the previous valid submission.
4. **No recent repeats** — the word cannot repeat any word submitted
   within the last 100 submissions.
5. **Valid word list** — the word must exist in `words.txt`.

All words are converted to uppercase before checking.

- **Valid submission:** the word's score (from `words.csv`) is added to the
  player's Score, Total Words increases by 1, and the score is recorded for
  the average statistics.
- **Invalid submission:** 10 points are deducted from the player's Score and
  Fails increases by 1.

### Statistics

| Statistic | Description |
|---|---|
| Score | Total valid word scores minus 10 × fails. |
| All-Time Average | Average word score across all valid submissions. Unlocks at 20 valid submissions. |
| Last 20 Words Average | Average word score of the last 20 valid submissions. Unlocks at 20 valid submissions. |
| Total Words | Number of valid submissions. |
| Fails | Number of invalid submissions. |
| Accuracy | Valid submissions ÷ total submissions × 100 (2 dp). |

---

## Project Structure

```
BlueTile/
├── main.py            # Bot logic — all commands, game rules, stats
├── keep_alive.py      # Flask web server (keeps Render free tier awake)
├── requirements.txt   # Python dependencies
├── words.txt          # Valid word list (360K+ words)
├── words.csv          # Word scores (column A: word, column B: score)
├── Procfile           # Render process definition
├── render.yaml        # Render Blueprint config
├── runtime.txt        # Python version
├── .env.example       # Template for environment variables
├── .env               # Local environment variables (gitignored)
├── .gitignore         # Files excluded from Git
└── game_data.json     # Runtime data (gitignored, created automatically)
```

---

## Local Development

### Prerequisites

- Python 3.11+
- A Discord bot application (create one at the
  [Discord Developer Portal](https://discord.com/developers/applications))

### Steps

1. **Clone the repository**
   ```bash
   git clone https://github.com/<your-username>/BlueTile.git
   cd BlueTile
   ```

2. **Create a virtual environment and install dependencies**
   ```bash
   python -m venv venv
   source venv/bin/activate        # Linux / macOS
   # venv\Scripts\activate         # Windows
   pip install -r requirements.txt
   ```

3. **Set your bot token**
   ```bash
   cp .env.example .env
   # Edit .env and replace the placeholder with your bot token
   ```

4. **Run the bot**
   ```bash
   python main.py
   ```

5. **Invite the bot to your server**

   Go to the [Discord Developer Portal](https://discord.com/developers/applications)
   → your application → **OAuth2 → URL Generator**.

   - **Scopes:** `bot`, `applications.commands`
   - **Bot Permissions:** `Send Messages`, `Embed Links`, `Read Message History`
   - Copy the generated URL and open it in your browser to invite the bot.

   > Slash commands may take up to 1 hour to appear globally after the bot
   > first starts. If you need them immediately, try restarting your Discord
   > client (Ctrl+R).

---

## Deploy to Render (via GitHub)

### Step 1 — Push to GitHub

1. Create a new repository on
   [GitHub](https://github.com/new) (e.g. `BlueTile`).

2. Initialize and push:
   ```bash
   git init
   git add .
   git commit -m "Initial commit: Tail Words Discord bot"
   git branch -M main
   git remote add origin https://github.com/<your-username>/BlueTile.git
   git push -u origin main
   ```

   > **Important:** The `.env` file is in `.gitignore` and will **not** be
   > pushed. Your bot token stays private.

### Step 2 — Create a Web Service on Render

1. Go to [render.com](https://render.com) and sign in (or create an account).

2. Click **New +** → **Web Service**.

3. Connect your GitHub account and select the `BlueTile` repository.

4. Configure the service:

   | Setting | Value |
   |---|---|
   | **Name** | `tail-words-bot` (or any name you like) |
   | **Runtime** | Python 3 |
   | **Build Command** | `pip install -r requirements.txt` |
   | **Start Command** | `python main.py` |
   | **Instance Type** | Free |

5. Add the **environment variable**:

   - Scroll to the **Environment** section.
   - Click **Add Environment Variable**.
   - **Key:** `BOT_TOKEN`
   - **Value:** your Discord bot token
   - (The `PYTHON_VERSION` variable is optional — Render auto-detects from
     `runtime.txt`.)

6. Click **Create Web Service**.

   Render will build and deploy your bot. Watch the logs — once you see
   `Logged in as ...` and `Synced N slash commands`, the bot is live.

### Step 3 — Keep the bot awake (free tier)

Render's free web services sleep after 15 minutes of inactivity. To keep
the bot online 24/7, set up a periodic ping using a free uptime monitor:

1. Create a free account on
   [UptimeRobot](https://uptimerobot.com/) (or
   [cron-job.org](https://cron-job.org/)).

2. Add a new HTTP monitor:
   - **URL:** `https://<your-service-name>.onrender.com/` (your Render URL)
   - **Interval:** every 5 minutes

This pings the Flask keep-alive server every 5 minutes, preventing Render
from sleeping the service.

> **Note:** Render's free tier spins down services during periods of
> inactivity even with pings (between 12 AM and 6 AM UTC). For true 24/7
> uptime, upgrade to a paid plan.

---

## Notes

- **Data persistence:** Game data is stored in `game_data.json` on the
  server's filesystem. On Render's free tier, the filesystem is ephemeral —
  data is lost when the service is redeployed or restarted. For production
  use, consider connecting a database (e.g. Render PostgreSQL, MongoDB
  Atlas, or Supabase).

- **Word data:** `words.txt` contains 360,000+ valid words.
  `words.csv` maps each word to its Scrabble-like score. Both files are
  loaded into memory at startup (~10 MB RAM).

- **Security:** The bot token is loaded from the `BOT_TOKEN` environment
  variable. Never hardcode tokens in source files or commit `.env` to Git.

---

## Tech Stack

- [discord.py](https://discordpy.readthedocs.io/) 2.3+ — Discord API
  wrapper with native slash command support
- [Flask](https://flask.palletsprojects.com/) — lightweight keep-alive web
  server
- [Render](https://render.com/) — cloud hosting platform
