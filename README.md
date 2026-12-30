# FlickChat

Anonymous random + global chat (Django, Channels/WebSockets, vanilla JS).

## Which database runs where

| Where you run it | Database | How it is decided |
|---|---|---|
| **Your own machine** (default) | **SQLite** file `db.sqlite3` | Always, even if a `DATABASE_URL` is lying around |
| **Production on Render** | **Supabase Postgres** | `RENDER=true` (Render sets it) or `DEBUG=0`. Needs `DATABASE_URL`, otherwise the app refuses to start (no silent fallback to a throw-away SQLite file) |

Check it any time: `python manage.py dbinfo` (prints mode, database and tests the connection). On Render the first log line reads
`[flickchat] PRODUCTION | database: Supabase/Postgres <host>:<port>`.
To test Supabase from your laptop on purpose: set `FORCE_DATABASE_URL=1` together with `DATABASE_URL`.

## Run locally (SQLite)

    python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py runserver                             # http://127.0.0.1:8000

Optional: copy `.env.example` to `.env` for local settings (real environment variables always win).

## Deploy: Supabase (database) + Render (web)

**1. Supabase**
1. supabase.com > New project. Choose a region close to your Render region (Render `singapore` pairs well with Supabase `ap-southeast-1` or `ap-south-1` Mumbai). Save the database password.
2. Project > **Connect** > **Session pooler** > copy the URI. It looks like  
   `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-0-<region>.pooler.supabase.com:5432/postgres`
3. Replace `[YOUR-PASSWORD]` with your password. **URL-encode special characters** (`@` = `%40`, `:` = `%3A`, `/` = `%2F`, `#` = `%23`).
   Use the *pooler* string, not the "Direct connection" one: Render's free tier is IPv4 only and the direct host is IPv6 only ("Network is unreachable").
   The Transaction pooler (port 6543) also works; the app already disables prepared statements/cursors for it.

**2. Render** (two ways)
- **Blueprint (easiest):** push this folder to GitHub > Render > *New > Blueprint* > pick the repo. `render.yaml` creates the service. When asked, paste `DATABASE_URL`.
- **Manual:** *New > Web Service*, runtime Python 3, then
  - Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
  - Start command: `python manage.py migrate --noinput && daphne -b 0.0.0.0 -p $PORT --proxy-headers flickchat.asgi:application`
  - Health check path: `/healthz`
  - Environment: `PYTHON_VERSION=3.12.7`, `DEBUG=0`, `SECRET_KEY=<long random string>`, `DATABASE_URL=<Supabase string>`

Migrations run on every start, so tables are created in Supabase automatically on the first deploy.

| Variable | Needed | Purpose |
|---|---|---|
| `DATABASE_URL` | production | Supabase connection string (pooler) |
| `SECRET_KEY` | production | Django secret (Blueprint generates it) |
| `DEBUG` | production | `0` |
| `RENDER_EXTERNAL_HOSTNAME` | automatic | Added to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | custom domain | Comma separated, e.g. `chat.example.com` / `https://chat.example.com` |
| `DB_POOL_MAX` | optional | Max connections FlickChat opens to Supabase (default 10; `0` = pool off) |
| `HSTS_SECONDS` | optional | e.g. `31536000` once HTTPS works |
| `TURNSTILE_SITE/SECRET`, `RAZORPAY_KEY/SECRET`, `VIP_PLANS`, `GSC_VERIFICATION` | optional | Bot check, payments, VIP prices, Search Console |

**Things to know**
- Run **one instance** only: the match queue, online counts, global 30-minute buffer and photo limits live in server memory.
- Render's free plan sleeps after ~15 min without traffic (first visit is slow, and in-memory state resets). Supabase free projects pause after a week of inactivity.
- Supabase stores accounts, friends, DMs, blocks, payments and sessions. Guest accounts are deleted automatically after 3 days.
- Static files are served by WhiteNoise (compressed), no extra setup.

## Tests
Unit tests (40): `python manage.py test chat` (SQLite). They also pass on Postgres: `FORCE_DATABASE_URL=1 DATABASE_URL=postgresql://... python manage.py test chat`.
Browser E2E (100 checks, real Chromium, 2-3 users at once): `pip install playwright && playwright install chromium && bash tests_e2e/run.sh [section ...]`
Sections: home, onboarding, "random chat", "global chat", accounts, vip, mobile. The runner uses a separate temporary database (/tmp) and starts the server on port 8765; it never touches your db.sqlite3. It also creates and removes temporary avatars named girl9001.jpg etc. (needs `pip install pillow`).

## Images (chat/static/img/)
- `girl.png` / `boy.png` (+ `.webp`): home page hero row only.
- **Avatars are automatic.** Put files named `girl<number>` or `boy<number>` with ANY of .png .jpg .jpeg .webp (e.g. `girl1.jpg`, `girl7.jpg`, `boy3.png`). Every file joins the random pool for that gender; each user gets one at random. No code change, no restart. Add `girl8.jpg` and it starts being assigned.

## Troubleshooting
Page looks unstyled or broken (huge icons, grey buttons)? Your browser or folder has OLD files. Delete the old project folder before unzipping, delete any `staticfiles/` folder, then hard-refresh with Ctrl+Shift+R. A red banner appears automatically when this happens.

## Chat rules and features (summary)
- Photos: free users 2 per 24h (per account, or per IP for guests), VIP unlimited. Photos are view-once and never stored.
- Global room keeps only the last 30 minutes (server memory, text only) so newcomers can catch up. Random chats are never stored on the server; the screen and saved chats keep only the last 30 minutes.
- Random chat shows "Connected at <time>", typing bubble, sent/seen ticks, and a friendly popup at 10, 30, 40, 60, 70 ... minutes. Global shows who is typing. Scrolling up stops auto-scroll and shows a "N new messages" button.
- Profile card (avatar, username, gender, interested in, identity, add friend, block) opens from the partner header, global avatars, history, saved chats, friends and inbox.
- Red counts on the menu icon and the Friends / Messages tabs for friend requests and unread messages; they clear when you open them.
- Block hides a user, stops re-matching, and (for accounts) stops DMs and friend requests. Guests are identified by a random id, so blocking works behind shared WiFi.

- Guests get a lightweight account on onboarding (kept 3 days, then deleted with their friends and messages). They can add friends and DM; signing up in the Account panel upgrades the same account and keeps everything. The notice about this shows on the homepage only.
- Messages support reply and reactions (right-click or long-press). Full-screen inbox opens from the expand button in any inbox thread.

## Mobile keyboard
The chat is sized to the *visible* area (visualViewport + `interactive-widget=resizes-content`), so the composer stays glued to the keyboard and the header/messages stay put. The message box is a `<textarea>` (Enter sends, Shift+Enter = new line) with autofill disabled, which removes Android's key/card/location Autofill bar that used to leave a gap above the keyboard.
