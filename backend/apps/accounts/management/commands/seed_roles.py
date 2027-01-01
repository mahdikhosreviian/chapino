from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

ROLE_GROUPS = [
    "owner",
    "order_manager",
    "prepress",
    "production_operator",
    "warehouse",
    "accountant",
    "support",
    "viewer",
]


class Command(BaseCommand):
    help = (
        "Create the staff role groups from the specification. Permissions are "
        "intentionally not assigned automatically; the owner must map "
        "permissions to roles explicitly (Django admin or a reviewed command)."
    )

    def handle(self, *args, **options):
        created = 0
        for name in ROLE_GROUPS:
            _, was_created = Group.objects.get_or_create(name=name)
            created += int(was_created)
        self.stdout.write(
            self.style.SUCCESS(
                f"Role groups ready ({created} created, "
                f"{len(ROLE_GROUPS) - created} already present)."
            )
        )
