# accounts/management/commands/ensure_admin.py
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create the admin superuser from environment variables if it doesn't exist."

    def handle(self, *args, **options):
        User = get_user_model()

        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        firebase_uid = os.environ.get("DJANGO_SUPERUSER_FIREBASE_UID") or f"admin-{username}"

        if not username or not password:
            self.stdout.write("ensure_admin: env vars not set, skipping.")
            return

        user = User.objects.filter(username=username).first()

        if user is None:
            User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
                firebase_uid=firebase_uid,
            )
            self.stdout.write(self.style.SUCCESS(f"Superuser '{username}' created."))
        elif not (user.is_staff and user.is_superuser):
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser"])
            self.stdout.write(self.style.SUCCESS(f"User '{username}' promoted to superuser."))
        else:
            self.stdout.write(f"Superuser '{username}' already exists.")