export DB_PATH=/tmp/flickchat_e2e.sqlite3   # tests never touch your real db.sqlite3
cd .; pkill -f "[r]unserver 8765"; sleep 0.5
rm -f "$DB_PATH"; python manage.py migrate -v0; python manage.py shell -c "from django.contrib.auth.models import User;from chat.models import Profile;from django.utils import timezone;from datetime import timedelta;u=User.objects.create_user('vipu',password='secret1');Profile.objects.create(user=u,vip_expires_at=timezone.now()+timedelta(days=5))" >/dev/null 2>&1
# temporary test avatars (high numbers so real girl1.jpg / boy1.jpg files are never touched); removed afterwards
python - <<'PY'
from PIL import Image
d="chat/static/img/"; g=Image.open(d+"girl.png").convert("RGB"); b=Image.open(d+"boy.png").convert("RGB")
g.crop((0,0,640,640)).resize((160,160)).save(d+"girl9001.jpg"); g.crop((0,100,640,740)).resize((160,160)).save(d+"girl9002.png")
b.crop((0,0,640,640)).resize((160,160)).save(d+"boy9001.jpg"); b.crop((0,100,640,740)).resize((160,160)).save(d+"boy9002.jpg")
PY
(DEBUG=1 nohup python manage.py runserver 8765 --noreload > /tmp/server.log 2>&1 &)
for i in $(seq 1 20); do curl -s -o /dev/null http://127.0.0.1:8765/ && break; sleep 0.5; done
timeout 250 python -u tests_e2e/e2e.py "$@" > /tmp/e2e.out 2>&1; pkill -f "[r]unserver 8765"
rm -f chat/static/img/girl9001.jpg chat/static/img/girl9002.png chat/static/img/boy9001.jpg chat/static/img/boy9002.jpg
grep -vE "^PASS" /tmp/e2e.out | tail -30; echo "passes: $(grep -c '^PASS' /tmp/e2e.out)"
