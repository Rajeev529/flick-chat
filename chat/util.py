import hashlib, hmac
from django.conf import settings

def pid(key):  # opaque, stable id (so IPs / user ids are never exposed to other users)
    return hmac.new(settings.SECRET_KEY.encode(), key.encode(), hashlib.sha256).hexdigest()[:12]
def user_pid(user_id): return pid(f"u{user_id}")
def ip_pid(ip): return pid(f"ip{ip}")
def client_ip(request):
    return request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "?")
def gid_pid(gid): return pid(f"g{gid}")
def valid_gid(g): import re; return isinstance(g, str) and bool(re.fullmatch(r"[0-9a-f]{16}", g))
