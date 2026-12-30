from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection

class Command(BaseCommand):
    help = "Shows which database this run uses (SQLite locally, Supabase Postgres in production) and checks the connection."
    def handle(self, *a, **o):
        self.stdout.write(f"mode      : {'PRODUCTION' if settings.PRODUCTION else 'local'}")
        self.stdout.write(f"database  : {settings.DB_LABEL}")
        try:
            with connection.cursor() as c:
                c.execute("select 1")
            self.stdout.write(self.style.SUCCESS(f"connection: OK ({connection.vendor})"))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"connection: FAILED - {e}"))
