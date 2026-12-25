from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

class Profile(models.Model):  # only registered users are stored; guests never touch the DB
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    vip_expires_at = models.DateTimeField(null=True, blank=True)
    interested_in = models.CharField(max_length=10, default="All")
    gender = models.CharField(max_length=10, default="", blank=True)       # shown on the profile card
    identity = models.CharField(max_length=10, default="", blank=True)
    country = models.CharField(max_length=24, default="", blank=True)
    avatar = models.CharField(max_length=40, default="", blank=True)
    guest_until = models.DateTimeField(null=True, blank=True, db_index=True)   # guest accounts are deleted after this (3 days)

    @property
    def is_guest(self): return self.guest_until is not None

    @property
    def is_vip(self): return bool(self.vip_expires_at and self.vip_expires_at > timezone.now())

    def validate(self):  # expired or deactivated VIP -> filter resets to All
        if not self.is_vip and self.interested_in != "All":
            self.interested_in = "All"; self.save(update_fields=["interested_in"])

class Report(models.Model):
    ip = models.CharField(max_length=45); name = models.CharField(max_length=24)
    at = models.DateTimeField(auto_now_add=True)

class Ban(models.Model):
    ip = models.CharField(max_length=45, unique=True); reason = models.CharField(max_length=40, blank=True)
    until = models.DateTimeField(null=True, blank=True)  # null = permanent

class Friend(models.Model):  # a -> b request; accepted when b answers
    a = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent")
    b = models.ForeignKey(User, on_delete=models.CASCADE, related_name="got")
    accepted = models.BooleanField(default=False)
    seen = models.BooleanField(default=False)   # recipient has seen the request (drives the red badge)
    class Meta: unique_together = ("a", "b")

class Message(models.Model):  # friend DMs only; trimmed to the latest 100 per pair
    a = models.ForeignKey(User, on_delete=models.CASCADE, related_name="out")
    b = models.ForeignKey(User, on_delete=models.CASCADE, related_name="inbox")
    text = models.CharField(max_length=500)
    seen = models.BooleanField(default=False)   # recipient opened the thread
    reply = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replies")
    rx = models.JSONField(default=dict, blank=True)   # reactions: {username: key}
    at = models.DateTimeField(auto_now_add=True)

class Payment(models.Model):  # one row per Razorpay order; paid flips once, so replays can't re-grant VIP
    order_id = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    days = models.PositiveIntegerField()
    paid = models.BooleanField(default=False)

class Block(models.Model):  # owner blocked the user/guest identified by pid
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="blocks")
    pid = models.CharField(max_length=12); name = models.CharField(max_length=24, default="")
    class Meta: unique_together = ("owner", "pid")
