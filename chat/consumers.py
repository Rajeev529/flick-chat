import re, time, uuid
from collections import deque
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from . import avatars
from .util import gid_pid, ip_pid, user_pid, valid_gid

BAN = re.compile(
    r"(https?:|www\.|\.(com|in|org|net|io)\b|\bt\.me|\bwa\.me|\bx\.com|@\w+|"
    r"\b(insta(gram)?|ig|snap(chat)?|telegram|whatsapp|discord|facebook|fb|twitter|onlyfans)\b)", re.I)
REACTS = ("heart", "like", "laugh", "wow", "sad", "fire")
RID = re.compile(r"[0-9a-f]{6}\.\d{1,9}")   # message id: <guest-id prefix>.<counter>
WANTS = ("All", "Male", "Female", "Gay", "Lesbian", "Trans")
IDENTS = ("Gay", "Lesbian", "Trans")
MAX_IMG = 400_000            # chars of base64 (~300KB)
FREE_IMAGES, DAY, KEEP = 2, 86400, 1800   # free users: 2 photos / 24h. Global room keeps the last 30 minutes only.
# In-memory state (single process; use Redis + a shared store to scale past one worker).
ONLINE, QUEUE = set(), []
BLOCKS = {}                  # pid -> set of pids it blocked
IMG_USED = {}                # pid -> [photos sent, reset time]
GLOBAL_LOG = deque(maxlen=300)

def recent_global():
    cut = time.time() - KEEP
    while GLOBAL_LOG and GLOBAL_LOG[0]["ts"] < cut: GLOBAL_LOG.popleft()   # drop everything older than 30 min
    return list(GLOBAL_LOG)

def _ip(scope):
    xf = dict(scope.get("headers", [])).get(b"x-forwarded-for", b"").decode().split(",")[0].strip()
    return xf or (scope.get("client") or ["?"])[0]

@database_sync_to_async
def _banned(ip):
    from django.db.models import Q
    from django.utils import timezone
    from .models import Ban
    return Ban.objects.filter(ip=ip).filter(Q(until__isnull=True) | Q(until__gt=timezone.now())).exists()

@database_sync_to_async
def _report(ip, name):  # 3 reports in 24h -> 24h auto-ban
    from datetime import timedelta
    from django.utils import timezone
    from .models import Ban, Report
    Report.objects.create(ip=ip, name=name)
    if Report.objects.filter(ip=ip, at__gt=timezone.now() - timedelta(hours=24)).count() >= 3:
        Ban.objects.update_or_create(ip=ip, defaults={"reason": "reports", "until": timezone.now() + timedelta(hours=24)})

@database_sync_to_async
def _vip(user):
    """Registered/VIP check; auto-resets expired VIP filters; loads the user's saved blocks."""
    if not user.is_authenticated: return False, False, "All", [], False
    from .models import Profile
    p, _ = Profile.objects.get_or_create(user=user); p.validate()
    return True, p.is_vip, p.interested_in, list(user.blocks.values_list("pid", flat=True)), p.is_guest

@database_sync_to_async
def _friend_id(user, username):  # typing pings are only allowed between accepted friends
    from django.db.models import Q
    from django.contrib.auth.models import User
    from .models import Friend
    t = User.objects.filter(username__iexact=username).first()
    ok = t and Friend.objects.filter(accepted=True).filter(Q(a=user, b=t) | Q(a=t, b=user)).exists()
    return t.id if ok else None

def _re(d):  # reply preview, validated
    r = d.get("re")
    if not isinstance(r, dict) or not RID.fullmatch(str(r.get("id", ""))): return None
    return {"id": r["id"], "name": str(r.get("name", ""))[:24], "text": str(r.get("text", ""))[:120]}

@database_sync_to_async
def _save_profile(user, prof):
    from .models import Profile
    Profile.objects.filter(user=user).update(gender=prof["gender"], identity=prof["identity"], country=prof["country"], avatar=prof["avatar"])

class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.partner = None
        self.prev = None   # last partner: never re-paired right after a skip
        self.mode = "global"
        self.name = "Guest"
        self.profile = {}
        self.ip = _ip(self.scope)
        user = self.scope.get("user") or type("U", (), {"is_authenticated": False})()
        self.reg, self.vip, self.want, blocks, self.guest = await _vip(user)
        self.pid = user_pid(user.id) if self.reg else ip_pid(self.ip)                       # accounts (members AND guest accounts) get a per-account id, so blocking works behind shared WiFi
        self.qkey = ip_pid(self.ip) if (self.guest or not self.reg) else self.pid            # photo quota: per account, but per IP for guests (can't dodge it by making new guests)
        BLOCKS.setdefault(self.pid, set()).update(blocks)
        await self.accept()
        s = self.scope.get("session")
        if settings.TURNSTILE_SECRET and not (s and s.get("human")):
            await self.send_json({"t": "denied"}); return await self.close()
        if await _banned(self.ip):
            await self.send_json({"t": "banned"}); return await self.close()
        ONLINE.add(self)

    async def disconnect(self, code):
        ONLINE.discard(self)
        await self.leave_room()
        await self.channel_layer.group_discard("global", self.channel_name)
        if self.reg: await self.channel_layer.group_discard(f"user_{self.scope['user'].id}", self.channel_name)
        if self.mode == "global": await self.typing(False)

    async def leave_room(self):
        if self in QUEUE: QUEUE.remove(self)
        p, self.partner = self.partner, None
        if p:
            p.partner = None
            self.prev, p.prev = p, self
            await p.send_json({"t": "partner_left"})

    async def receive_json(self, d):
        t = d.get("t")
        if t == "join":
            if not self.reg and valid_gid(d.get("gid")): self.pid = gid_pid(d["gid"])
            self.profile = {k: str(d.get(k, ""))[:24] for k in ("name", "gender", "country", "identity")}
            if self.profile["identity"] not in IDENTS: self.profile["identity"] = ""  # optional, self-declared, never stored for guests
            self.profile["avatar"] = d.get("avatar") if avatars.valid(d.get("avatar")) else avatars.pick(self.profile["gender"])
            self.profile["user"] = self.scope["user"].username if self.reg else ""
            self.profile.update(pid=self.pid, vip=self.vip, want=self.want if self.vip else "All", guest=self.guest)
            self.name = self.profile["name"] or "Guest"
            if self.reg: await _save_profile(self.scope["user"], self.profile)   # powers the profile card for friends
            self.mode = "random" if d.get("mode") == "random" else "global"
            if self.mode == "global":
                await self.channel_layer.group_add("global", self.channel_name)
                await self.send_json({"t": "joined", "mode": "global", "avatar": self.profile.get("avatar", "")})
                items = [m for m in recent_global() if m["p"]["pid"] not in BLOCKS.get(self.pid, ())]
                if items: await self.send_json({"t": "history", "items": items})   # last 30 min so newcomers can catch up
            else:
                await self.find()
        elif t == "find":      # skip / requeue
            await self.leave_room(); await self.find()
        elif t == "leave":
            await self.leave_room()
        elif t == "listen":  # notification-only socket for logged-in users
            if self.reg:
                ONLINE.discard(self)
                await self.channel_layer.group_add(f"user_{self.scope['user'].id}", self.channel_name)
        elif t == "report":
            if self.partner:
                await _report(self.partner.ip, self.partner.name)
                await self.send_json({"t": "reported"})
        elif t == "want":
            if self.vip and d.get("v") in WANTS: self.want = d["v"]; self.profile["want"] = d["v"]
        elif t == "react":
            i, k = d.get("id"), d.get("k")
            if isinstance(i, str) and RID.fullmatch(i) and (k is None or k in REACTS):
                out = {"t": "react", "id": i, "k": k, "pid": self.pid, "name": self.name}
                if self.mode == "random":
                    if self.partner: await self.partner.send_json(out)
                else: await self.channel_layer.group_send("global", {"type": "fan", "out": out, "src": self.channel_name, "pid": self.pid})
        elif t == "opened":   # the receiver opened a view-once photo
            if self.partner: await self.partner.send_json({"t": "opened", "id": str(d.get("id", ""))[:8]})
        elif t == "dmtyping":
            if self.reg:
                tid = await _friend_id(self.scope["user"], str(d.get("to", ""))[:150])
                if tid: await self.channel_layer.group_send(f"user_{tid}", {"type": "notify", "out": {"t": "dmtyping", "from": self.scope["user"].username, "on": bool(d.get("on"))}})
        elif t == "typing":
            await self.typing(bool(d.get("on")))
        elif t == "seen":
            if self.partner and isinstance(d.get("upto"), int): await self.partner.send_json({"t": "seen", "upto": d["upto"]})
        elif t in ("msg", "img"):
            await self.relay(d, t)

    async def find(self):
        await self.send_json({"t": "searching", "avatar": self.profile.get("avatar", "")})
        for other in list(QUEUE):
            if other is not self and other.partner is None and other is not self.prev and self is not other.prev and self.ok(other) and other.ok(self):
                QUEUE.remove(other)
                self.partner, other.partner = other, self
                await self.send_json({"t": "matched", "partner": other.profile})
                await other.send_json({"t": "matched", "partner": self.profile})
                return
        QUEUE.append(self)

    def ok(self, o):  # blocks first, then the VIP gender/identity filter
        if o.pid in BLOCKS.get(self.pid, ()) or self.pid in BLOCKS.get(o.pid, ()): return False
        if not self.vip or self.want == "All": return True
        return o.profile.get("gender" if self.want in ("Male", "Female") else "identity") == self.want

    def quota(self):  # free users: 2 photos per 24h; VIP unlimited. Returns (allowed, left or None)
        if self.vip: return True, None
        now = time.time()
        if len(IMG_USED) > 5000:
            for k in [k for k, v in IMG_USED.items() if v[1] < now]: del IMG_USED[k]
        rec = IMG_USED.get(self.qkey)
        if not rec or rec[1] < now: rec = IMG_USED[self.qkey] = [0, now + DAY]
        if rec[0] >= FREE_IMAGES: return False, 0
        rec[0] += 1
        return True, FREE_IMAGES - rec[0]

    async def typing(self, on):
        out = {"t": "typing", "on": on, "name": self.name, "pid": self.pid}
        if self.mode == "random":
            if self.partner: await self.partner.send_json(out)
        else:
            await self.channel_layer.group_send("global", {"type": "fan", "out": out, "src": self.channel_name, "pid": self.pid})

    async def relay(self, d, t):
        mid = d.get("id"); mid = mid if isinstance(mid, str) and RID.fullmatch(mid) else None
        n = d.get("n"); n = n if isinstance(n, int) and 0 < n < 10**9 else None
        base = {"name": self.name, "avatar": self.profile.get("avatar", ""), "p": self.profile, "ts": time.time()}
        if t == "msg":
            text = str(d.get("text", ""))[:500].strip()
            if not text: return
            if BAN.search(text):
                return await self.send_json({"t": "blocked"})
            out = {"t": "msg", "text": text, "id": mid, "n": n, "re": _re(d), **base}
        else:
            data = str(d.get("data", ""))
            if not data.startswith("data:image/") or len(data) > MAX_IMG:
                return await self.send_json({"t": "blocked"})
            if self.mode == "random" and not self.partner: return
            allowed, left = self.quota()
            if not allowed: return await self.send_json({"t": "img_limit"})
            out = {"t": "img", "data": data, "id": uuid.uuid4().hex[:8], **base}
            await self.send_json({"t": "img_ok", "left": left, "id": out["id"]})
        if self.mode == "random":
            if self.partner: await self.partner.send_json(out)
        else:
            if t == "msg": GLOBAL_LOG.append({k: out[k] for k in ("text", "name", "avatar", "p", "ts", "id", "re")})
            await self.channel_layer.group_send("global", {"type": "fan", "out": out, "src": self.channel_name, "pid": self.pid})

    async def notify(self, e):
        await self.send_json(e["out"])

    async def fan(self, e):
        if e["src"] == self.channel_name or e["pid"] in BLOCKS.get(self.pid, ()): return   # no echo, and blocked users are invisible
        await self.send_json(e["out"])
