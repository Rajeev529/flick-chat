# FlickChat

    pip install -r requirements.txt
    python manage.py migrate && python manage.py createsuperuser
    python manage.py runserver

## Production (single worker; Procfile included)
Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
Env: DEBUG=0, SECRET_KEY, ALLOWED_HOSTS=yourdomain.com, CSRF_TRUSTED_ORIGINS=https://yourdomain.com,
TURNSTILE_SITE/TURNSTILE_SECRET, RAZORPAY_KEY/RAZORPAY_SECRET, VIP_PLANS=30:99,90:249 (days:rupees),
GSC_VERIFICATION.
Use a persistent DB (Postgres) on hosts with ephemeral disks. For >1 worker switch CHANNEL_LAYERS to Redis and move QUEUE/ONLINE out of process memory.

## Tests
Unit tests (17): `python manage.py test chat`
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
