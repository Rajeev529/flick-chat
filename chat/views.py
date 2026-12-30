from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
import base64, hashlib, hmac, json
import urllib.request
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from datetime import timedelta
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.http import Http404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
import math, random, time
from . import avatars, consumers
from django.db.models import Q
from .models import Ban, Block, Friend, Message, Payment, Profile, Report
from .util import client_ip, gid_pid, ip_pid, user_pid, valid_gid

FAQ = [
 ("Is FlickChat really free?", "Yes. Global chat and random 1-on-1 chat are free and need no signup. VIP adds matching filters."),
 ("Do I need to create an account?", "No. You can chat as a guest with just a display name. An account is optional and lets you keep friends, messages and VIP status."),
 ("Are my messages stored?", "Random and global chats are relayed live and not kept: the global room remembers only the last 30 minutes, photos are never stored. Private messages between friends are kept (up to 100 per chat), and guest accounts with their friends and messages are deleted automatically after 3 days."),
 ("How does random chat work?", "Press Random Chat and we connect you to the next available person. If either of you skips, the search for a new match starts automatically."),
 ("Can I send photos?", "Yes. Photos are view-once: the receiver can open each one a single time, then it is destroyed and never stored."),
 ("Who can use FlickChat?", "Only adults aged 18 and over. Links, social handles and other platform names are blocked, and abusive users can be reported and banned."),
]
def _ld():
    g = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebApplication", "name": "FlickChat", "applicationCategory": "SocialNetworkingApplication", "operatingSystem": "Any",
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}},
        {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ]}]}
    return json.dumps(g).replace("</", "<\\/")

@ensure_csrf_cookie
def home(request):
    return render(request, "index.html", {"v": _ver(), "faq": FAQ, "ld": _ld(), "tsk": settings.TURNSTILE_SITE, "gsc": settings.GSC_VERIFICATION, "ages": range(18, 61)})

def online(request):
    return JsonResponse({"online": len(consumers.ONLINE), "waiting": len(consumers.QUEUE)})

def robots(request):
    host = request.build_absolute_uri("/")
    body = f"User-agent: *\nDisallow: /owner/\nDisallow: /ws/\nDisallow: /api/\nAllow: /\nSitemap: {host}sitemap.xml\n"
    return HttpResponse(body, content_type="text/plain")

class Pages(Sitemap):
    changefreq = "weekly"; priority = 1.0
    def items(self): return ["home", "safety", "privacy", "terms"]
    def location(self, i): return reverse(i)

def _me(u):
    if not u.is_authenticated: return {"auth": False}
    p, _ = Profile.objects.get_or_create(user=u); p.validate()
    return {"auth": True, "name": u.username, "vip": p.is_vip, "interested_in": p.interested_in, "guest": p.is_guest, "guest_days": max(1, math.ceil((p.guest_until - timezone.now()).total_seconds() / 86400)) if p.is_guest else 0, "fr": Friend.objects.filter(b=u, accepted=False, seen=False).count(), "msg": Message.objects.filter(b=u, seen=False).count(), "plans": sorted(settings.VIP_PLANS.items()),
            "vip_until": p.vip_expires_at.strftime("%Y-%m-%d") if p.is_vip else None}

def _body(r):
    try: return json.loads(r.body)
    except ValueError: return {}

def api_me(r):
    purge_guests(); return JsonResponse(_me(r.user))

@require_POST
def api_signup(r):
    d = _body(r); n = str(d.get("username", "")).strip()[:24]; pw = str(d.get("password", ""))
    if len(n) < 3 or len(pw) < 6: return JsonResponse({"error": "Username 3+ chars, password 6+ chars"}, status=400)
    clash = User.objects.filter(username__iexact=n).exclude(pk=r.user.pk if r.user.is_authenticated else 0).first()
    if clash:
        if not Profile.objects.filter(user=clash, guest_until__isnull=False).exists(): return JsonResponse({"error": "Username taken"}, status=400)
        clash.username = _free_username(clash.username); clash.save(update_fields=["username"])   # a real signup wins over a temporary guest's display name
    if r.user.is_authenticated and Profile.objects.filter(user=r.user, guest_until__isnull=False).exists():   # guest -> member, friends and messages are kept
        u = r.user; u.username = n; u.set_password(pw); u.save(); Profile.objects.filter(user=u).update(guest_until=None); login(r, u)
        return JsonResponse(_me(u))
    u = User.objects.create_user(n, password=pw); Profile.objects.create(user=u); login(r, u)
    return JsonResponse(_me(u))

@require_POST
def api_login(r):
    d = _body(r); u = authenticate(r, username=d.get("username", ""), password=d.get("password", ""))
    if not u: return JsonResponse({"error": "Wrong username or password"}, status=400)
    login(r, u); return JsonResponse(_me(u))

@require_POST
def api_logout(r): logout(r); return JsonResponse({"auth": False})

@require_POST
def api_filter(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    p, _ = Profile.objects.get_or_create(user=r.user); v = _body(r).get("v", "All")
    if v not in consumers.WANTS or (v != "All" and not p.is_vip):
        return JsonResponse({"error": "VIP required"}, status=403)
    p.interested_in = v; p.save(); return JsonResponse(_me(r.user))

def owner(request):
    if not request.user.is_staff: raise Http404
    msg = ""
    if request.method == "POST" and request.POST.get("act") in ("ban", "unban"):
        ip = request.POST.get("ip", "").strip()
        if request.POST["act"] == "ban": Ban.objects.update_or_create(ip=ip, defaults={"until": None, "reason": "owner"}); msg = f"Banned {ip}"
        else: Ban.objects.filter(ip=ip).delete(); msg = f"Unbanned {ip}"
    elif request.method == "POST":
        u = User.objects.filter(username__iexact=request.POST.get("username", "")).first()
        if not u: msg = "User not found"
        else:
            p, _ = Profile.objects.get_or_create(user=u)
            if request.POST.get("act") == "on":
                days = max(1, int(request.POST.get("days") or 30))
                p.vip_expires_at = max(p.vip_expires_at or timezone.now(), timezone.now()) + timedelta(days=days)
                msg = f"VIP on for {u.username} until {p.vip_expires_at:%Y-%m-%d}"
            else:
                p.vip_expires_at = None; p.interested_in = "All"; msg = f"VIP off for {u.username}"
            p.save()
    on = list(consumers.ONLINE); vip = sum(1 for c in on if c.vip); reg = sum(1 for c in on if c.reg)
    ctx = {"msg": msg, "online": len(on), "guests": len(on) - reg, "registered": reg - vip, "vip": vip,
           "rooms": sum(1 for c in on if c.partner) // 2, "queue": len(consumers.QUEUE),
           "reports": Report.objects.order_by("-at")[:30], "bans": Ban.objects.all()[:30],
           "vips": Profile.objects.filter(vip_expires_at__gt=timezone.now()).select_related("user")[:50]}
    return render(request, "owner.html", ctx)

@require_POST
def api_human(r):  # Cloudflare Turnstile verification; no-op when no secret is configured
    if not settings.TURNSTILE_SECRET: return JsonResponse({"ok": True})
    import urllib.parse, urllib.request
    data = urllib.parse.urlencode({"secret": settings.TURNSTILE_SECRET, "response": _body(r).get("token", "")}).encode()
    try: ok = json.load(urllib.request.urlopen("https://challenges.cloudflare.com/turnstile/v0/siteverify", data, timeout=5)).get("success")
    except Exception: ok = False
    if ok: r.session["human"] = True
    return JsonResponse({"ok": bool(ok)}, status=200 if ok else 400)

def api_friends(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    u = r.user
    fs = Friend.objects.filter(accepted=True).filter(Q(a=u) | Q(b=u)).select_related("a", "b")
    friends = [(f.b if f.a == u else f.a).username for f in fs]
    requests = [f.a.username for f in Friend.objects.filter(b=u, accepted=False).select_related("a")]
    av = dict(Profile.objects.filter(user__username__in=friends + requests).values_list("user__username", "avatar"))
    unread = {}
    for n in Message.objects.filter(b=u, seen=False).values_list("a__username", flat=True): unread[n] = unread.get(n, 0) + 1
    return JsonResponse({"friends": friends, "requests": requests, "avatars": av, "unread": unread})

@require_POST
def api_friend(r):  # send a request, or accept if they already requested you
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    t = User.objects.filter(username__iexact=_body(r).get("username", "")).first()
    if not t or t == r.user: return JsonResponse({"error": "User not found"}, status=400)
    if Block.objects.filter(owner=t, pid=user_pid(r.user.id)).exists(): return JsonResponse({"error": "You can't send a request to this user"}, status=403)
    if Block.objects.filter(owner=r.user, pid=user_pid(t.id)).exists(): return JsonResponse({"error": "You blocked this user"}, status=403)
    rev = Friend.objects.filter(a=t, b=r.user).first()
    if rev: rev.accepted = True; rev.save(); kind = "facc"
    else: kind = "freq" if Friend.objects.get_or_create(a=r.user, b=t)[1] else None  # no repeat notifications
    if kind: _push(t.id, {"t": kind, "from": r.user.username})
    return JsonResponse({"ok": True})

PAGES = {
 "safety": ("Safety Guidelines", "Stay safe on FlickChat: never share personal details, report abusive users and skip anyone who makes you uncomfortable.",
  ["Never share your real name, address, phone number, school or workplace with someone you meet here.", "Links, social handles and other-platform keywords are blocked to keep chats anonymous.", "Photos are view-once and are never stored on our servers, but anyone can still screenshot, so only send what you are comfortable sharing.", "Use the report flag or the Skip button whenever a chat feels wrong. Repeated reports lead to an automatic ban.", "FlickChat is strictly 18+."]),
 "privacy": ("Privacy Policy", "How FlickChat handles your data: guest chats are never stored, and only optional accounts are saved.",
  ["Guest accounts (display name, avatar, friends and private messages) are stored for 3 days and then deleted automatically; signing up keeps them.", "Text messages and photos are relayed live and are not saved on our servers.", "If you create an account we store your username, a hashed password and your VIP status.", "When a user is reported we store their IP address to enforce bans.", "The optional identity tag (Gay, Lesbian or Trans) is sensitive: it is used only for matching during your session, is never stored on our servers, and you can leave it blank.", "Replace this draft with text reviewed by a lawyer before launch."]),
 "terms": ("Terms of Use", "The rules for using FlickChat: 18+ only, no harassment, no links or solicitation, no illegal content.",
  ["You must be at least 18 years old to use FlickChat.", "No harassment, hate speech, sexual content involving minors, spam, scams or advertising.", "We may ban users or IP addresses that break these rules.", "The service is provided as is, without guarantees.", "Replace this draft with text reviewed by a lawyer before launch."]),
}
def page(request, slug):
    t, d, ps = PAGES[slug]
    return render(request, "page.html", {"v": _ver(), "title": t, "desc": d, "ps": ps})

def _dm_json(u, t, pair):
    msgs = list(Message.objects.filter(pair).select_related("reply", "reply__a").order_by("-id")[:50])[::-1]
    out = [{"id": f"d{m.id}", "mine": m.a_id == u.id, "text": m.text, "seen": m.seen, "ts": m.at.timestamp(), "rx": m.rx or {},
            "re": {"id": f"d{m.reply_id}", "name": m.reply.a.username, "text": m.reply.text[:120]} if m.reply_id else None} for m in msgs]
    p, _ = Profile.objects.get_or_create(user=t)
    return {"m": out, "peer": {"name": t.username, "avatar": p.avatar, "gender": p.gender, "identity": p.identity, "country": p.country, "vip": p.is_vip, "guest": p.is_guest}}

def _dm_pair(r, username):
    u = r.user; t = User.objects.filter(username__iexact=username).first()
    if not t or not Friend.objects.filter(accepted=True).filter(Q(a=u, b=t) | Q(a=t, b=u)).exists():
        return None, None, JsonResponse({"error": "You can only message friends"}, status=403)
    if Block.objects.filter(owner=t, pid=user_pid(u.id)).exists() or Block.objects.filter(owner=u, pid=user_pid(t.id)).exists():
        return None, None, JsonResponse({"error": "You can't message this user"}, status=403)
    return t, Q(a=u, b=t) | Q(a=t, b=u), None

def api_dm(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    u = r.user; post = r.method == "POST"; d = _body(r) if post else {}
    t, pair, err = _dm_pair(r, d.get("username", "") if post else r.GET.get("u", ""))
    if err: return err
    if post:
        text = str(d.get("text", "")).strip()[:500]
        if not text: return JsonResponse({"error": "Empty message"}, status=400)
        if consumers.BAN.search(text): return JsonResponse({"error": "Links and social handles aren't allowed"}, status=400)
        rep = None
        if str(d.get("reply", "")).startswith("d") and str(d["reply"])[1:].isdigit(): rep = Message.objects.filter(pair, pk=int(d["reply"][1:])).first()
        m = Message.objects.create(a=u, b=t, text=text, reply=rep)
        Message.objects.filter(id__in=list(Message.objects.filter(pair).order_by("-id").values_list("id", flat=True)[100:])).delete()
        me_p, _ = Profile.objects.get_or_create(user=u)
        _push(t.id, {"t": "dm", "from": u.username, "avatar": me_p.avatar, "preview": text[:80], "id": f"d{m.id}"})
    elif Message.objects.filter(a=t, b=u, seen=False).update(seen=True): _push(t.id, {"t": "dmseen", "from": u.username})
    return JsonResponse(_dm_json(u, t, pair))

@require_POST
def api_dm_react(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    d = _body(r); t, pair, err = _dm_pair(r, d.get("username", ""))
    if err: return err
    k = d.get("k"); mid = str(d.get("id", ""))
    m = Message.objects.filter(pair, pk=int(mid[1:])).first() if mid.startswith("d") and mid[1:].isdigit() else None
    if not m or not (k is None or k in consumers.REACTS): return JsonResponse({"error": "Can't react to this"}, status=400)
    rx = dict(m.rx or {})
    if k and rx.get(r.user.username) != k: rx[r.user.username] = k
    else: rx.pop(r.user.username, None)
    m.rx = rx; m.save(update_fields=["rx"]); _push(t.id, {"t": "dmreact", "from": r.user.username})
    return JsonResponse({"ok": True, "rx": rx})

def _push(uid, out):  # live notification to a user's listening sockets
    async_to_sync(get_channel_layer().group_send)(f"user_{uid}", {"type": "notify", "out": out})

@require_POST
def api_pay_order(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    try: days = int(_body(r).get("days", 0))
    except (TypeError, ValueError): days = 0
    if days not in settings.VIP_PLANS: return JsonResponse({"error": "Unknown plan"}, status=400)
    if not (settings.RAZORPAY_KEY and settings.RAZORPAY_SECRET): return JsonResponse({"error": "Payments are not configured yet"}, status=503)
    body = json.dumps({"amount": settings.VIP_PLANS[days] * 100, "currency": "INR", "receipt": f"vip{r.user.id}-{days}"}).encode()
    auth = base64.b64encode(f"{settings.RAZORPAY_KEY}:{settings.RAZORPAY_SECRET}".encode()).decode()
    req = urllib.request.Request("https://api.razorpay.com/v1/orders", body, {"Content-Type": "application/json", "Authorization": "Basic " + auth})
    try: oid = json.load(urllib.request.urlopen(req, timeout=10))["id"]
    except Exception: return JsonResponse({"error": "Could not start payment"}, status=502)
    Payment.objects.create(order_id=oid, user=r.user, days=days)
    return JsonResponse({"order_id": oid, "key": settings.RAZORPAY_KEY})

@require_POST
def api_pay_verify(r):
    d = _body(r); bad = JsonResponse({"error": "Payment could not be verified"}, status=400)
    if not r.user.is_authenticated or not settings.RAZORPAY_SECRET: return bad
    pay = Payment.objects.filter(order_id=str(d.get("order_id", "")), user=r.user, paid=False).first()
    sig = hmac.new(settings.RAZORPAY_SECRET.encode(), f"{d.get('order_id')}|{d.get('payment_id')}".encode(), hashlib.sha256).hexdigest()
    if not pay or not hmac.compare_digest(sig, str(d.get("signature", ""))): return bad
    if Payment.objects.filter(pk=pay.pk, paid=False).update(paid=True):  # atomic: grants once
        p, _ = Profile.objects.get_or_create(user=r.user)
        p.vip_expires_at = max(p.vip_expires_at or timezone.now(), timezone.now()) + timedelta(days=pay.days); p.save()
    return JsonResponse(_me(r.user))

def api_avatar(r): return JsonResponse({"avatar": avatars.pick(r.GET.get("g", ""))})

def _ver():  # cache-buster: changes whenever app.css / app.js change, so browsers never reuse stale copies
    from pathlib import Path
    d = Path(__file__).parent / "static"
    return int(max((d / f).stat().st_mtime for f in ("app.css", "app.js")))

@require_POST
def api_friends_seen(r):  # opening the Friends panel clears the red badge
    if r.user.is_authenticated: Friend.objects.filter(b=r.user, accepted=False, seen=False).update(seen=True)
    return JsonResponse({"ok": True})

def api_profile(r):
    if not r.user.is_authenticated: return JsonResponse({"error": "Log in first"}, status=403)
    t = User.objects.filter(username__iexact=r.GET.get("u", "")).first()
    if not t: return JsonResponse({"error": "User not found"}, status=404)
    p, _ = Profile.objects.get_or_create(user=t); me_pid = user_pid(t.id)
    fr = Friend.objects.filter(accepted=True).filter(Q(a=r.user, b=t) | Q(a=t, b=r.user)).exists()
    return JsonResponse({"name": t.username, "user": t.username, "gender": p.gender, "identity": p.identity, "country": p.country, "avatar": p.avatar,
                         "vip": p.is_vip, "guest": p.is_guest, "want": p.interested_in if p.is_vip else "All", "pid": me_pid, "friend": fr, "self": t == r.user})

@require_POST
def api_block(r):  # works for guests (in memory, by IP) and registered users (saved)
    d = _body(r); import re
    t = User.objects.filter(username__iexact=d.get("username", "")).first() if d.get("username") else None
    pid = user_pid(t.id) if t else str(d.get("pid", ""))
    owner = user_pid(r.user.id) if r.user.is_authenticated else (gid_pid(d["gid"]) if valid_gid(d.get("gid")) else ip_pid(client_ip(r)))
    if not re.fullmatch(r"[0-9a-f]{12}", pid) or pid == owner: return JsonResponse({"error": "Can't block this user"}, status=400)
    consumers.BLOCKS.setdefault(owner, set()).add(pid)
    if r.user.is_authenticated: Block.objects.get_or_create(owner=r.user, pid=pid, defaults={"name": str(d.get("name", ""))[:24]})
    return JsonResponse({"ok": True})

@require_POST
def api_unblock(r):
    pid = str(_body(r).get("pid", ""))
    if r.user.is_authenticated:
        Block.objects.filter(owner=r.user, pid=pid).delete(); consumers.BLOCKS.get(user_pid(r.user.id), set()).discard(pid)
    return JsonResponse({"ok": True})

def api_blocks(r):
    if not r.user.is_authenticated: return JsonResponse({"blocks": []})
    return JsonResponse({"blocks": list(Block.objects.filter(owner=r.user).values("pid", "name"))})

_last_purge = 0
def purge_guests():  # guest accounts live 3 days, then everything they own (friends, messages, blocks) is deleted
    global _last_purge
    if time.time() - _last_purge < 60: return
    _last_purge = time.time(); User.objects.filter(profile__guest_until__lt=timezone.now()).delete()

@require_POST
def api_guest(r):  # creates a guest account on onboarding so guests can add friends and chat privately (kept 3 days)
    purge_guests(); d = _body(r)
    name = " ".join(str(d.get("name", "")).split())[:24] or "Guest"
    fields = {"gender": str(d.get("gender", ""))[:10], "identity": str(d.get("identity", ""))[:10], "country": str(d.get("country", ""))[:24]}
    if r.user.is_authenticated:
        Profile.objects.filter(user=r.user).update(**fields)
        return JsonResponse(_me(r.user))
    u = User.objects.create_user(_free_username(name))   # no password: guests can't log in again, they can only upgrade by signing up
    Profile.objects.create(user=u, guest_until=timezone.now() + timedelta(days=3), **fields); login(r, u)
    return JsonResponse(_me(u))

def healthz(request): return HttpResponse("ok", content_type="text/plain")   # Render health check (no database call)

def _free_username(name):
    uname = name
    for _ in range(20):
        if not User.objects.filter(username__iexact=uname).exists(): return uname
        uname = f"{name[:19]}-{random.randint(100, 999)}"
    return f"{name[:14]}-{random.randint(10000, 99999)}"
