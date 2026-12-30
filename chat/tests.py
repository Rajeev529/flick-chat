import asyncio, hashlib, hmac, json, shutil, tempfile, time
from pathlib import Path
from unittest.mock import patch
from datetime import timedelta
from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.test import Client, SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from . import avatars, consumers
from .models import Ban, Friend, Message, Payment, Profile, Report
from .routing import websocket_urlpatterns

J = "application/json"
def fake_img_dir():  # girl/boy avatars in mixed formats, plus the reserved hero files
    d = Path(tempfile.mkdtemp())
    for n in ("girl1.jpg", "girl2.png", "girl3.jpeg", "boy1.png", "boy2.webp", "boy3.jpg", "girl.png", "boy.png"): (d / n).write_bytes(b"x")
    return d
class Imgs:
    def setUp(self):
        d = fake_img_dir(); p = patch.object(avatars, "IMG", d); p.start(); self.addCleanup(p.stop); self.addCleanup(shutil.rmtree, d, True)
        consumers.QUEUE.clear(); consumers.ONLINE.clear(); consumers.IMG_USED.clear(); consumers.BLOCKS.clear(); consumers.GLOBAL_LOG.clear()
APP = URLRouter(websocket_urlpatterns)

def post(c, url, data): return c.post(url, data, content_type=J)

class HttpTests(Imgs, TransactionTestCase):
    def signup(self, n="ann"):
        c = Client(); r = post(c, "/api/signup/", {"username": n, "password": "secret1"}); return c, r

    def test_public_pages_and_seo(self):
        c = Client()
        for u in ("/", "/safety/", "/privacy/", "/terms/", "/robots.txt", "/sitemap.xml", "/api/online/"):
            self.assertEqual(c.get(u).status_code, 200, u)
        self.assertIn(b"Disallow: /owner/", c.get("/robots.txt").content)
        self.assertEqual(c.get("/sitemap.xml").content.count(b"<loc>"), 4)
        h = c.get("/").content.decode()
        self.assertIn("canonical", h); self.assertIn("FAQPage", h); self.assertIn("WebApplication", h)

    def test_assets_are_cache_busted_and_dev_has_no_whitenoise(self):
        from django.conf import settings
        h = Client().get("/").content.decode()
        self.assertRegex(h, r"app\.css\?v=\d+"); self.assertRegex(h, r"app\.js\?v=\d+")
        self.assertRegex(Client().get("/terms/").content.decode(), r"app\.css\?v=\d+")
        import os; dev = os.environ.get("DEBUG", "1") == "1"  # test runner forces settings.DEBUG=False, so read the env
        self.assertEqual(any("whitenoise" in m for m in settings.MIDDLEWARE), not dev)

    def test_signup_login_logout(self):
        c, r = self.signup(); self.assertTrue(r.json()["auth"])
        self.assertEqual(post(Client(), "/api/signup/", {"username": "ann", "password": "secret1"}).status_code, 400)  # duplicate
        self.assertEqual(post(Client(), "/api/signup/", {"username": "ab", "password": "x"}).status_code, 400)  # too short
        post(c, "/api/logout/", {}); self.assertFalse(c.get("/api/me/").json()["auth"])
        self.assertEqual(post(Client(), "/api/login/", {"username": "ann", "password": "bad"}).status_code, 400)
        self.assertTrue(post(Client(), "/api/login/", {"username": "ann", "password": "secret1"}).json()["auth"])

    def test_vip_filter_rules_and_expiry_reset(self):
        c, _ = self.signup(); u = User.objects.get(username="ann")
        self.assertEqual(post(c, "/api/filter/", {"v": "Female"}).status_code, 403)  # not VIP
        p = u.profile; p.vip_expires_at = timezone.now() + timedelta(days=2); p.save()
        for v in ("Female", "Male", "Gay", "Lesbian", "Trans", "All"):
            self.assertEqual(post(c, "/api/filter/", {"v": v}).json()["interested_in"], v)
        self.assertEqual(post(c, "/api/filter/", {"v": "Zzz"}).status_code, 403)
        post(c, "/api/filter/", {"v": "Gay"}); p.refresh_from_db(); p.vip_expires_at = timezone.now() - timedelta(seconds=1); p.save()
        me = c.get("/api/me/").json(); self.assertFalse(me["vip"]); self.assertEqual(me["interested_in"], "All")  # auto-reset

    def test_owner_access_and_vip_controls(self):
        c, _ = self.signup("vipguy")
        self.assertEqual(c.get("/owner/").status_code, 404)  # non-staff
        User.objects.create_superuser("boss", password="secret1"); o = Client(); o.login(username="boss", password="secret1")
        self.assertEqual(o.get("/owner/").status_code, 200)
        o.post("/owner/", {"username": "vipguy", "act": "on", "days": "7"}); self.assertTrue(c.get("/api/me/").json()["vip"])
        o.post("/owner/", {"username": "vipguy", "act": "off"}); self.assertFalse(c.get("/api/me/").json()["vip"])
        self.assertIn(b"User not found", o.post("/owner/", {"username": "nobody", "act": "on"}).content)
        o.post("/owner/", {"act": "ban", "ip": "1.2.3.4"}); self.assertTrue(Ban.objects.filter(ip="1.2.3.4").exists())
        o.post("/owner/", {"act": "unban", "ip": "1.2.3.4"}); self.assertFalse(Ban.objects.filter(ip="1.2.3.4").exists())

    def test_friends_and_dm_rules(self):
        a, _ = self.signup("ann"); b, _ = self.signup("bob"); self.signup("cat")
        self.assertEqual(post(a, "/api/dm/", {"username": "bob", "text": "hi"}).status_code, 403)  # not friends
        self.assertEqual(post(a, "/api/friend/", {"username": "ann"}).status_code, 400)  # self
        post(a, "/api/friend/", {"username": "bob"})
        self.assertEqual(b.get("/api/friends/").json()["requests"], ["ann"])
        post(b, "/api/friend/", {"username": "ann"})
        self.assertEqual(a.get("/api/friends/").json()["friends"], ["bob"])
        tup = lambda r: [(m["mine"], m["text"], m["seen"]) for m in r.json()["m"]]
        self.assertEqual(tup(post(a, "/api/dm/", {"username": "bob", "text": "hello"})), [(True, "hello", False)])
        self.assertEqual(tup(b.get("/api/dm/?u=ann")), [(False, "hello", True)])   # reading marks it seen
        self.assertEqual(tup(a.get("/api/dm/?u=bob")), [(True, "hello", True)])    # sender now sees "seen"
        self.assertEqual(post(a, "/api/dm/", {"username": "bob", "text": "add me on insta"}).status_code, 400)
        self.assertEqual(post(a, "/api/dm/", {"username": "bob", "text": "  "}).status_code, 400)
        self.assertEqual(post(a, "/api/dm/", {"username": "cat", "text": "hi"}).status_code, 403)
        self.assertEqual(Client().get("/api/dm/?u=ann").status_code, 403)
        for i in range(105): post(a, "/api/dm/", {"username": "bob", "text": f"m{i}"})
        self.assertLessEqual(Message.objects.count(), 100)  # retention cap

    @override_settings(RAZORPAY_SECRET="s3", RAZORPAY_KEY="k")
    def test_payments(self):
        c, _ = self.signup(); u = User.objects.get(username="ann")
        self.assertEqual(post(c, "/api/pay/order/", {"days": 7}).status_code, 400)  # unknown plan
        self.assertEqual(post(Client(), "/api/pay/order/", {"days": 30}).status_code, 403)
        Payment.objects.create(order_id="o1", user=u, days=30)
        sig = hmac.new(b"s3", b"o1|p1", hashlib.sha256).hexdigest()
        self.assertEqual(post(c, "/api/pay/verify/", {"order_id": "o1", "payment_id": "p1", "signature": "bad"}).status_code, 400)
        self.assertTrue(post(c, "/api/pay/verify/", {"order_id": "o1", "payment_id": "p1", "signature": sig}).json()["vip"])
        self.assertEqual(post(c, "/api/pay/verify/", {"order_id": "o1", "payment_id": "p1", "signature": sig}).status_code, 400)  # replay
        self.assertEqual(post(Client(), "/api/pay/verify/", {"order_id": "o1"}).status_code, 400)

    def test_friend_notification_kinds(self):
        from unittest.mock import patch
        a, _ = self.signup("ann"); b, _ = self.signup("bob")
        with patch("chat.views._push") as push:
            post(a, "/api/friend/", {"username": "bob"}); post(a, "/api/friend/", {"username": "bob"})  # duplicate
            post(b, "/api/friend/", {"username": "ann"})  # accept
        self.assertEqual([c.args[1]["t"] for c in push.call_args_list], ["freq", "facc"])

    def test_guest_accounts_friends_flush_and_signup_upgrade(self):
        from . import views
        g1, g2 = Client(), Client()
        r1 = post(g1, "/api/guest/", {"name": "Mira", "gender": "Female", "country": "IN"}).json()
        self.assertEqual((r1["auth"], r1["guest"], r1["guest_days"], r1["name"]), (True, True, 3, "Mira"))
        n2 = post(g2, "/api/guest/", {"name": "Mira"}).json()["name"]; self.assertTrue(n2.startswith("Mira-"))   # name taken -> unique suffix
        post(g1, "/api/friend/", {"username": n2}); post(g2, "/api/friend/", {"username": "Mira"})            # guests CAN add friends
        self.assertEqual(post(g1, "/api/dm/", {"username": n2, "text": "hey guest"}).status_code, 200)
        up = post(g1, "/api/signup/", {"username": "mira_real", "password": "secret1"}).json()                # sign up: guest becomes a member
        self.assertFalse(up["guest"]); self.assertEqual(g2.get("/api/friends/").json()["friends"], ["mira_real"])  # friendship + chat kept
        self.assertEqual(len(g2.get(f"/api/dm/?u=mira_real").json()["m"]), 1)
        Profile.objects.filter(user__username=n2).update(guest_until=timezone.now() - timedelta(minutes=1)); views._last_purge = 0
        g2.get("/api/me/"); self.assertFalse(User.objects.filter(username=n2).exists())                         # flushed after 3 days
        self.assertTrue(User.objects.filter(username="mira_real").exists())                                      # members are never flushed
        self.assertEqual(g1.get("/api/friends/").json()["friends"], [])

    def test_dm_reply_react_and_peer_info(self):
        a, _ = self.signup("ann"); b, _ = self.signup("bob"); post(a, "/api/friend/", {"username": "bob"}); post(b, "/api/friend/", {"username": "ann"})
        first = post(a, "/api/dm/", {"username": "bob", "text": "original text"}).json()["m"][0]["id"]
        m = post(b, "/api/dm/", {"username": "ann", "text": "my reply", "reply": first}).json()["m"][-1]
        self.assertEqual((m["re"]["id"], m["re"]["name"], m["re"]["text"]), (first, "ann", "original text"))
        r = post(b, "/api/dm/react/", {"username": "ann", "id": first, "k": "heart"}).json(); self.assertEqual(r["rx"], {"bob": "heart"})
        self.assertEqual(a.get("/api/dm/?u=bob").json()["m"][0]["rx"], {"bob": "heart"})
        self.assertEqual(post(b, "/api/dm/react/", {"username": "ann", "id": first, "k": "heart"}).json()["rx"], {})    # same key again removes it
        self.assertEqual(post(b, "/api/dm/react/", {"username": "ann", "id": first, "k": "poop"}).status_code, 400)
        self.assertIn("avatar", a.get("/api/dm/?u=bob").json()["peer"])

    def test_real_signup_wins_over_a_temporary_guest_name(self):
        g = Client(); post(g, "/api/guest/", {"name": "Bob", "gender": "Male"})
        self.assertEqual(User.objects.filter(username="Bob").count(), 1)
        r = post(Client(), "/api/signup/", {"username": "bob", "password": "secret1"})              # a real person wants "bob"
        self.assertEqual(r.status_code, 200); self.assertEqual(r.json()["name"], "bob")
        guest = User.objects.get(profile__guest_until__isnull=False); self.assertTrue(guest.username.startswith("Bob-"))   # guest renamed, account kept
        self.assertEqual(post(Client(), "/api/signup/", {"username": "BOB", "password": "secret1"}).status_code, 400)       # but a real member's name is protected

    def test_turnstile_noop_without_secret(self):
        self.assertTrue(post(Client(), "/api/human/", {"token": "x"}).json()["ok"])

    def test_avatar_endpoint_jpg_png_webp_and_reserved_hero_files(self):
        c = Client(); seen = set()
        for _ in range(40):
            seen.add(c.get("/api/avatar/?g=Female").json()["avatar"]); seen.add(c.get("/api/avatar/?g=Male").json()["avatar"])
        self.assertEqual(seen, {"img/girl1.jpg", "img/girl2.png", "img/girl3.jpeg", "img/boy1.png", "img/boy2.webp", "img/boy3.jpg"})  # every format joins the pool
        self.assertNotIn("img/girl.png", avatars.pool("Female")); self.assertNotIn("img/boy.png", avatars.pool("Male"))   # hero-only files
        self.assertTrue(avatars.valid("img/girl1.jpg")); self.assertFalse(avatars.valid("img/girl.png")); self.assertFalse(avatars.valid("img/girl9.jpg")); self.assertFalse(avatars.valid("img/../x.jpg"))

    def test_notification_counts_profile_and_blocks(self):
        a, _ = self.signup("ann"); b, _ = self.signup("bob")
        Profile.objects.filter(user__username="ann").update(gender="Female", identity="Lesbian", avatar="img/girl1.jpg", country="IN")
        post(a, "/api/friend/", {"username": "bob"}); self.assertEqual(b.get("/api/me/").json()["fr"], 1)
        post(b, "/api/friends/seen/", {}); self.assertEqual(b.get("/api/me/").json()["fr"], 0)       # seen -> red count goes away
        post(b, "/api/friend/", {"username": "ann"})
        post(a, "/api/dm/", {"username": "bob", "text": "yo"}); self.assertEqual(b.get("/api/me/").json()["msg"], 1)
        fr = b.get("/api/friends/").json(); self.assertEqual(fr["unread"], {"ann": 1}); self.assertEqual(fr["avatars"]["ann"], "img/girl1.jpg")
        b.get("/api/dm/?u=ann"); self.assertEqual(b.get("/api/me/").json()["msg"], 0)
        pr = b.get("/api/profile/?u=ann").json()
        self.assertEqual((pr["name"], pr["gender"], pr["identity"], pr["friend"], pr["want"], pr["avatar"]), ("ann", "Female", "Lesbian", True, "All", "img/girl1.jpg"))
        self.assertEqual(Client().get("/api/profile/?u=ann").status_code, 403)
        self.assertEqual(post(b, "/api/block/", {"username": "ann", "name": "ann"}).status_code, 200)
        self.assertEqual(post(a, "/api/dm/", {"username": "bob", "text": "hi"}).status_code, 403)    # blocked both ways
        self.assertEqual(post(b, "/api/dm/", {"username": "ann", "text": "hi"}).status_code, 403)
        pid = b.get("/api/blocks/").json()["blocks"][0]["pid"]; post(b, "/api/unblock/", {"pid": pid})
        self.assertEqual(post(a, "/api/dm/", {"username": "bob", "text": "hi"}).status_code, 200)
        self.assertEqual(post(Client(), "/api/block/", {"pid": "abcdef012345", "gid": "0123456789abcdef"}).status_code, 200)    # guests can block too
        self.assertEqual(post(Client(), "/api/block/", {"pid": "nope"}).status_code, 400)

    def test_ban_regex(self):
        for bad in ("http://x.com", "www.site", "my insta", "snapchat me", "add @bob", "wa.me/123", "x.com/a", "visit a.io", "FB?"):
            self.assertTrue(consumers.BAN.search(bad), bad)
        for ok in ("hello there", "how are you?", "I love music 😊", "what's up", "big day"):
            self.assertFalse(consumers.BAN.search(ok), ok)

async def mk(user=None, mode="random", name="X", gender="", identity="", ip=None, avatar="", gid=""):
    x = WebsocketCommunicator(APP, "/ws/chat/")
    if user: x.scope["user"] = user
    if ip: x.scope["client"] = (ip, 1)
    await x.connect(); await x.send_json_to({"t": "join", "mode": mode, "name": name, "gender": gender, "identity": identity, "avatar": avatar, "gid": gid})
    return x

class SocketTests(Imgs, TransactionTestCase):

    async def test_random_match_chat_skip_requeue(self):
        a = await mk(name="A", ip="9.9.9.1"); self.assertEqual((await a.receive_json_from())["t"], "searching")
        b = await mk(name="B", ip="9.9.9.2"); await b.receive_json_from()
        self.assertEqual((await b.receive_json_from())["partner"]["name"], "A"); await a.receive_json_from()
        await a.send_json_to({"t": "msg", "text": "hi"}); self.assertEqual((await b.receive_json_from())["text"], "hi")
        await a.send_json_to({"t": "msg", "text": "my insta"}); self.assertEqual((await a.receive_json_from())["t"], "blocked")
        self.assertTrue(await b.receive_nothing())  # blocked text never reaches partner
        await a.send_json_to({"t": "find"}); self.assertEqual((await b.receive_json_from())["t"], "partner_left")
        self.assertEqual((await a.receive_json_from())["t"], "searching")
        await a.send_json_to({"t": "leave"}); await a.disconnect(); await b.disconnect()
        self.assertEqual(len(consumers.QUEUE), 0)

    async def test_skip_never_repairs_same_person(self):
        a = await mk(name="A"); await a.receive_json_from(); b = await mk(name="B"); await b.receive_json_from()
        await b.receive_json_from(); await a.receive_json_from()
        await b.send_json_to({"t": "find"})                              # B skips A
        self.assertEqual((await a.receive_json_from())["t"], "partner_left")
        await a.send_json_to({"t": "find"})                              # A auto-requeues
        self.assertEqual((await a.receive_json_from())["t"], "searching"); self.assertEqual((await b.receive_json_from())["t"], "searching")
        self.assertTrue(await a.receive_nothing() and await b.receive_nothing())  # not matched with each other
        c = await mk(name="C"); await c.receive_json_from(); self.assertEqual((await c.receive_json_from())["t"], "matched")

    async def test_avatar_assigned_by_gender_and_spoof_rejected(self):
        a = await mk(name="A", gender="Female", avatar="../../settings.py", ip="1.1.1.1"); self.assertRegex((await a.receive_json_from())["avatar"], r"^img/girl")   # path-traversal attempt -> server assigns a real one and tells the client
        b = await mk(name="B", gender="Male", avatar="img/boy1.png", ip="1.1.1.2"); await b.receive_json_from()
        self.assertRegex((await b.receive_json_from())["partner"]["avatar"], r"^img/girl\d+\.(png|jpe?g|webp)$")   # bad avatar replaced by a girl one
        self.assertEqual((await a.receive_json_from())["partner"]["avatar"], "img/boy1.png")                        # valid avatar kept
        await a.send_json_to({"t": "msg", "text": "hey"}); self.assertRegex((await b.receive_json_from())["avatar"], r"^img/girl")

    async def test_free_users_get_two_photos_vip_unlimited(self):
        a = await mk(name="A", ip="7.7.7.1"); await a.receive_json_from(); b = await mk(name="B", ip="7.7.7.2"); await b.receive_json_from()
        await b.receive_json_from(); await a.receive_json_from(); img = {"t": "img", "data": "data:image/webp;base64,AAAA"}; got = []
        for _ in range(3): await a.send_json_to(img); got.append((await a.receive_json_from())["t"])
        self.assertEqual(got, ["img_ok", "img_ok", "img_limit"])
        u = await sync_to_async(User.objects.create_user)("rich", password="x")
        await sync_to_async(Profile.objects.create)(user=u, vip_expires_at=timezone.now() + timedelta(days=1))
        v = await mk(user=u, name="V", ip="7.7.7.3"); await v.receive_json_from(); w = await mk(name="W", ip="7.7.7.4"); await w.receive_json_from()
        await w.receive_json_from(); await v.receive_json_from(); res = []
        for _ in range(4): await v.send_json_to(img); res.append(await v.receive_json_from())
        self.assertTrue(all(r["t"] == "img_ok" and r["left"] is None for r in res))   # unlimited
        lone = await mk(name="L", ip="7.7.7.5"); await lone.receive_json_from(); await lone.send_json_to(img); self.assertTrue(await lone.receive_nothing())

    async def test_global_keeps_only_last_30_minutes(self):
        consumers.GLOBAL_LOG.append({"ts": time.time() - 1900, "text": "too old", "name": "Z", "avatar": "", "p": {"pid": "p0"}})
        a = await mk(mode="global", name="A", ip="6.6.6.1"); await a.receive_json_from()
        await a.send_json_to({"t": "msg", "text": "fresh one"}); await asyncio.sleep(0.1)
        b = await mk(mode="global", name="B", ip="6.6.6.2"); self.assertEqual((await b.receive_json_from())["t"], "joined")
        h = await b.receive_json_from(); self.assertEqual(h["t"], "history"); self.assertEqual([m["text"] for m in h["items"]], ["fresh one"])
        self.assertEqual(len(consumers.GLOBAL_LOG), 1)   # the old one was cleaned out of memory

    async def test_typing_and_seen_relay(self):
        a = await mk(name="A", ip="4.4.4.1"); await a.receive_json_from(); b = await mk(name="B", ip="4.4.4.2"); await b.receive_json_from()
        await b.receive_json_from(); await a.receive_json_from()
        await a.send_json_to({"t": "typing", "on": True}); t = await b.receive_json_from(); self.assertEqual((t["t"], t["on"], t["name"]), ("typing", True, "A"))
        await a.send_json_to({"t": "msg", "text": "hello", "id": "abcdef.3", "n": 3}); got = await b.receive_json_from(); self.assertEqual((got["id"], got["n"]), ("abcdef.3", 3))
        await b.send_json_to({"t": "seen", "upto": 3}); self.assertEqual(await a.receive_json_from(), {"t": "seen", "upto": 3})
        g1 = await mk(mode="global", name="G1", ip="4.4.4.3"); await g1.receive_json_from(); g2 = await mk(mode="global", name="G2", ip="4.4.4.4"); await g2.receive_json_from()
        await g1.send_json_to({"t": "typing", "on": True}); self.assertEqual((await g2.receive_json_from())["name"], "G1")

    async def test_blocked_users_never_match_and_vanish_from_global(self):
        from .util import ip_pid
        consumers.BLOCKS[ip_pid("5.5.5.1")] = {ip_pid("5.5.5.2")}
        a = await mk(name="A", ip="5.5.5.1"); await a.receive_json_from(); b = await mk(name="B", ip="5.5.5.2"); await b.receive_json_from()
        self.assertTrue(await a.receive_nothing() and await b.receive_nothing())   # blocked pair is never matched
        c = await mk(name="C", ip="5.5.5.3"); await c.receive_json_from(); self.assertEqual((await a.receive_json_from())["t"], "matched")
        g1 = await mk(mode="global", name="G1", ip="5.5.5.4"); await g1.receive_json_from(); g2 = await mk(mode="global", name="G2", ip="5.5.5.5"); await g2.receive_json_from()
        consumers.BLOCKS[ip_pid("5.5.5.5")] = {ip_pid("5.5.5.4")}
        await g1.send_json_to({"t": "msg", "text": "can you see me"}); self.assertTrue(await g2.receive_nothing())

    async def test_guests_on_the_same_wifi_can_still_block_each_other(self):
        from .util import gid_pid
        g1, g2 = "1" * 16, "2" * 16   # same IP (shared WiFi / localhost), different guest ids
        a = await mk(name="A", gid=g1); await a.receive_json_from(); b = await mk(name="B", gid=g2); await b.receive_json_from(); self.assertEqual((await b.receive_json_from())["t"], "matched")
        await a.receive_json_from(); consumers.BLOCKS.setdefault(gid_pid(g1), set()).add(gid_pid(g2))
        await a.send_json_to({"t": "find"}); await a.receive_json_from(); self.assertEqual((await b.receive_json_from())["t"], "partner_left")
        await b.send_json_to({"t": "find"}); await b.receive_json_from(); self.assertTrue(await a.receive_nothing() and await b.receive_nothing())   # blocked: never re-matched

    async def test_reply_react_and_opened_relays(self):
        a = await mk(name="A", ip="3.3.3.1"); await a.receive_json_from(); b = await mk(name="B", ip="3.3.3.2"); await b.receive_json_from(); await b.receive_json_from(); await a.receive_json_from()
        await a.send_json_to({"t": "msg", "text": "hi", "id": "aaaaaa.1", "n": 1}); await b.receive_json_from()
        await b.send_json_to({"t": "react", "id": "aaaaaa.1", "k": "heart"}); r = await a.receive_json_from(); self.assertEqual((r["t"], r["id"], r["k"], r["name"]), ("react", "aaaaaa.1", "heart", "B"))
        await b.send_json_to({"t": "react", "id": "aaaaaa.1", "k": "bomb"}); self.assertTrue(await a.receive_nothing())            # unknown reaction ignored
        await b.send_json_to({"t": "msg", "text": "reply!", "id": "bbbbbb.1", "n": 1, "re": {"id": "aaaaaa.1", "name": "A", "text": "hi"}})
        got = await a.receive_json_from(); self.assertEqual(got["re"], {"id": "aaaaaa.1", "name": "A", "text": "hi"})
        await b.send_json_to({"t": "msg", "text": "bad", "id": "bbbbbb.2", "n": 2, "re": {"id": "<script>", "name": "x", "text": "y"}}); self.assertIsNone((await a.receive_json_from())["re"])
        await a.send_json_to({"t": "img", "data": "data:image/webp;base64,AAAA"}); ok = await a.receive_json_from(); self.assertEqual(ok["t"], "img_ok"); await b.receive_json_from()
        await b.send_json_to({"t": "opened", "id": ok["id"]}); self.assertEqual(await a.receive_json_from(), {"t": "opened", "id": ok["id"]})
        g1 = await mk(mode="global", name="G1", ip="3.3.3.3"); await g1.receive_json_from(); g2 = await mk(mode="global", name="G2", ip="3.3.3.4"); await g2.receive_json_from()
        await g1.send_json_to({"t": "react", "id": "cccccc.1", "k": "fire"}); self.assertEqual((await g2.receive_json_from())["k"], "fire"); self.assertTrue(await g1.receive_nothing())

    async def test_dm_typing_only_between_friends(self):
        from .models import Friend
        ann = await sync_to_async(User.objects.create_user)("ann", password="x"); bob = await sync_to_async(User.objects.create_user)("bob", password="x"); cat = await sync_to_async(User.objects.create_user)("cat", password="x")
        await sync_to_async(Friend.objects.create)(a=ann, b=bob, accepted=True)
        async def listener(u):
            x = WebsocketCommunicator(APP, "/ws/chat/"); x.scope["user"] = u; await x.connect(); await x.send_json_to({"t": "listen"}); return x
        la, lb, lc = await listener(ann), await listener(bob), await listener(cat); await asyncio.sleep(0.2)
        await la.send_json_to({"t": "dmtyping", "to": "bob", "on": True}); self.assertEqual(await lb.receive_json_from(), {"t": "dmtyping", "from": "ann", "on": True})
        await la.send_json_to({"t": "dmtyping", "to": "cat", "on": True}); self.assertTrue(await lc.receive_nothing())   # strangers can't be pinged

    async def test_image_relay_and_limits(self):
        a = await mk(name="A"); await a.receive_json_from(); b = await mk(name="B"); await b.receive_json_from()
        await b.receive_json_from(); await a.receive_json_from()
        await a.send_json_to({"t": "img", "data": "data:image/webp;base64,AAAA"}); m = await b.receive_json_from()
        self.assertEqual(m["t"], "img"); self.assertTrue(m["id"]); self.assertEqual((await a.receive_json_from())["t"], "img_ok")
        await a.send_json_to({"t": "img", "data": "data:image/webp;base64," + "A" * 500_000}); self.assertEqual((await a.receive_json_from())["t"], "blocked")
        await a.send_json_to({"t": "img", "data": "javascript:alert(1)"}); self.assertEqual((await a.receive_json_from())["t"], "blocked")

    async def test_global_room_broadcast_not_echoed(self):
        a = await mk(mode="global", name="A"); self.assertEqual((await a.receive_json_from())["t"], "joined")
        b = await mk(mode="global", name="B"); await b.receive_json_from()
        await a.send_json_to({"t": "msg", "text": "hey all"}); m = await b.receive_json_from()
        self.assertEqual((m["text"], m["name"]), ("hey all", "A")); self.assertTrue(await a.receive_nothing())

    async def test_report_autoban(self):
        a = await mk(name="A", ip="8.8.8.1"); await a.receive_json_from(); b = await mk(name="B", ip="8.8.8.2"); await b.receive_json_from()
        await b.receive_json_from(); await a.receive_json_from()
        for _ in range(3): await a.send_json_to({"t": "report"}); self.assertEqual((await a.receive_json_from())["t"], "reported")
        self.assertEqual(await sync_to_async(Report.objects.count)(), 3)
        z = WebsocketCommunicator(APP, "/ws/chat/"); z.scope["client"] = ("8.8.8.2", 1); await z.connect()
        self.assertEqual((await z.receive_json_from())["t"], "banned")

    async def test_vip_and_identity_filters(self):
        u = await sync_to_async(User.objects.create_user)("vip", password="x")
        def vip(): p = Profile.objects.create(user=u, vip_expires_at=timezone.now() + timedelta(days=1), interested_in="Lesbian"); return p
        await sync_to_async(vip)()
        a = await mk(user=u, name="VIP", gender="Male"); await a.receive_json_from()
        b = await mk(name="B", gender="Female"); await b.receive_json_from()
        d = await mk(name="D", gender="Female", identity="Lesbian"); await d.receive_json_from()
        self.assertEqual((await a.receive_json_from())["partner"]["name"], "D"); self.assertTrue(await b.receive_nothing())
        await a.send_json_to({"t": "find"}); await a.receive_json_from()  # live switch to gender filter
        await a.send_json_to({"t": "want", "v": "Female"}); self.assertTrue(await a.receive_nothing())

    async def test_non_vip_cannot_filter(self):
        a = await mk(name="A", gender="Male"); await a.receive_json_from(); await a.send_json_to({"t": "want", "v": "Female"})
        b = await mk(name="B", gender="Male"); await b.receive_json_from(); self.assertEqual((await b.receive_json_from())["t"], "matched")

    async def test_live_notifications(self):
        u = await sync_to_async(User.objects.create_user)("bob", password="x"); await sync_to_async(Profile.objects.create)(user=u)
        L = WebsocketCommunicator(APP, "/ws/chat/"); L.scope["user"] = u; await L.connect(); await L.send_json_to({"t": "listen"}); await asyncio.sleep(0.2)
        self.assertNotIn(L, [c for c in consumers.ONLINE])
        from .views import _push; await sync_to_async(_push)(u.id, {"t": "dm", "from": "ann"})
        self.assertEqual((await L.receive_json_from())["from"], "ann")


class DbConfTests(SimpleTestCase):
    """Local machine -> SQLite. Production (Render) -> Supabase Postgres."""
    URL = "postgresql://postgres.abcd:p%40ss%3Aw%2Frd@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?pgbouncer=true"

    def build(self, env): from flickchat.dbconf import build_database; return build_database(env, "/tmp/proj")

    def test_local_always_uses_sqlite_even_if_database_url_is_set(self):
        cfg, label = self.build({"DATABASE_URL": self.URL})
        self.assertEqual(cfg["ENGINE"], "django.db.backends.sqlite3"); self.assertEqual(str(cfg["NAME"]), "/tmp/proj/db.sqlite3"); self.assertIn("SQLite (local)", label)
        self.assertEqual(str(self.build({"DB_PATH": "/tmp/t.sqlite3"})[0]["NAME"]), "/tmp/t.sqlite3")

    def test_production_without_database_url_refuses_to_start(self):
        from django.core.exceptions import ImproperlyConfigured
        for env in ({"RENDER": "true"}, {"DEBUG": "0"}, {"ENVIRONMENT": "production"}, {"RENDER": "true", "DATABASE_URL": "  "}):
            with self.assertRaises(ImproperlyConfigured): self.build(env)
        with self.assertRaises(ImproperlyConfigured): self.build({"RENDER": "true", "DATABASE_URL": "mysql://u:p@h/db"})

    def test_supabase_pooler_url_is_parsed_for_production(self):
        cfg, label = self.build({"RENDER": "true", "DATABASE_URL": self.URL})
        self.assertEqual((cfg["ENGINE"], cfg["HOST"], cfg["PORT"], cfg["NAME"]), ("django.db.backends.postgresql", "aws-0-ap-south-1.pooler.supabase.com", "6543", "postgres"))
        self.assertEqual((cfg["USER"], cfg["PASSWORD"]), ("postgres.abcd", "p@ss:w/rd"))             # dotted pooler user + URL-encoded password
        self.assertEqual(cfg["OPTIONS"], {"sslmode": "require", "prepare_threshold": None, "pool": {"min_size": 1, "max_size": 10, "timeout": 15}})   # SSL on, pgbouncer flag dropped, pooler-safe, bounded pool
        self.assertTrue(cfg["DISABLE_SERVER_SIDE_CURSORS"]); self.assertEqual(cfg["CONN_MAX_AGE"], 0)
        self.assertIn("production", label); self.assertNotIn("p@ss", label); self.assertNotIn("p%40ss", label)   # label never leaks the password

    def test_port_default_sslmode_override_and_conn_age(self):
        cfg, _ = self.build({"DEBUG": "0", "DATABASE_URL": "postgres://u:p@db.example.com/mydb?sslmode=disable", "DB_CONN_MAX_AGE": "30", "DB_POOL_MAX": "0"})
        self.assertEqual((cfg["PORT"], cfg["NAME"], cfg["OPTIONS"]["sslmode"], cfg["CONN_MAX_AGE"]), ("5432", "mydb", "disable", 30)); self.assertNotIn("pool", cfg["OPTIONS"])   # pool off -> persistent connections allowed

    def test_force_flag_lets_a_laptop_use_supabase_on_purpose(self):
        cfg, label = self.build({"FORCE_DATABASE_URL": "1", "DATABASE_URL": self.URL})
        self.assertEqual(cfg["ENGINE"], "django.db.backends.postgresql"); self.assertIn("forced locally", label)

    def _settings(self, env):  # import the real settings module in a clean process
        import os, subprocess, sys
        base = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "FORCE_DATABASE_URL", "DEBUG", "RENDER", "SECRET_KEY", "ENVIRONMENT", "DB_PATH", "ALLOWED_HOSTS", "RENDER_EXTERNAL_HOSTNAME")}
        code = ("import os,json;os.environ['DJANGO_SETTINGS_MODULE']='flickchat.settings';from django.conf import settings as s;"
                "print(json.dumps({'debug':s.DEBUG,'hosts':s.ALLOWED_HOSTS,'csrf':s.CSRF_TRUSTED_ORIGINS,'wn':any('whitenoise' in m for m in s.MIDDLEWARE),'engine':s.DATABASES['default']['ENGINE'],"
                "'proxy':s.SECURE_PROXY_SSL_HEADER if hasattr(s,'SECURE_PROXY_SSL_HEADER') else None,'cookie':s.SESSION_COOKIE_SECURE,'static':s.STORAGES['staticfiles']['BACKEND']}))")
        r = subprocess.run([sys.executable, "-c", code], env={**base, **env}, capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent.parent))
        return r

    def test_render_production_settings(self):
        r = self._settings({"RENDER": "true", "SECRET_KEY": "x" * 60, "DATABASE_URL": self.URL, "RENDER_EXTERNAL_HOSTNAME": "flickchat.onrender.com"}); self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertFalse(d["debug"]); self.assertEqual(d["hosts"], ["flickchat.onrender.com"]); self.assertEqual(d["csrf"], ["https://flickchat.onrender.com"])
        self.assertTrue(d["wn"] and d["cookie"]); self.assertEqual(d["proxy"], ["HTTP_X_FORWARDED_PROTO", "https"]); self.assertEqual(d["engine"], "django.db.backends.postgresql")
        self.assertIn("CompressedStaticFilesStorage", d["static"])

    def test_production_refuses_missing_secret_key_or_database(self):
        self.assertNotEqual(self._settings({"RENDER": "true", "DATABASE_URL": self.URL, "RENDER_EXTERNAL_HOSTNAME": "a.onrender.com"}).returncode, 0)            # no SECRET_KEY
        self.assertNotEqual(self._settings({"RENDER": "true", "SECRET_KEY": "x" * 60, "RENDER_EXTERNAL_HOSTNAME": "a.onrender.com"}).returncode, 0)             # no DATABASE_URL

    def test_plain_local_run_is_debug_sqlite(self):
        r = self._settings({}); self.assertEqual(r.returncode, 0, r.stderr); d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(d["debug"]); self.assertEqual(d["engine"], "django.db.backends.sqlite3"); self.assertFalse(d["wn"])

class HealthTests(SimpleTestCase):
    def test_healthz_needs_no_database(self):
        r = Client().get("/healthz"); self.assertEqual((r.status_code, r.content), (200, b"ok"))
