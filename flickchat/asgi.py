import os
from django.core.asgi import get_asgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "flickchat.settings")
django_asgi = get_asgi_application()
from django.conf import settings
print(f"[flickchat] {'PRODUCTION' if settings.PRODUCTION else 'local'} | database: {settings.DB_LABEL}", flush=True)
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from chat.routing import websocket_urlpatterns
application = ProtocolTypeRouter({"http": django_asgi, "websocket": AuthMiddlewareStack(URLRouter(websocket_urlpatterns))})
