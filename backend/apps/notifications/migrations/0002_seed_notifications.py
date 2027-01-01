from django.db import migrations

PROVIDERS = [
    {
        "channel": "in_app",
        "code": "internal",
        "name": "Internal in-app notifications",
        "provider_kind": "in_app_internal",
        "is_active": True,
        "is_default": True,
        "notes": "Seeded internal in-app channel provider.",
    },
    {
        "channel": "email",
        "code": "email_default",
        "name": "Email (disabled)",
        "provider_kind": "disabled",
        "is_active": False,
        "is_default": True,
        "notes": "Disabled until an owner-approved email contract is configured.",
    },
    {
        "channel": "sms",
        "code": "sms_default",
        "name": "SMS (disabled)",
        "provider_kind": "disabled",
        "is_active": False,
        "is_default": True,
        "notes": "Disabled until an owner-approved SMS contract is configured.",
    },
]


def seed_notification_providers(apps, schema_editor):
    NotificationProvider = apps.get_model("notifications", "NotificationProvider")
    for spec in PROVIDERS:
        NotificationProvider.objects.update_or_create(
            code=spec["code"],
            defaults=spec,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            seed_notification_providers, migrations.RunPython.noop
        ),
    ]
