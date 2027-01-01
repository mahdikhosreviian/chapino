from django.db import migrations

GROUPS = [
    ("normal", "Normal"),
    ("permanent", "Permanent"),
    ("partner", "Partner"),
    ("wholesale", "Wholesale"),
    ("organizational", "Organizational"),
]


def seed_groups(apps, schema_editor):
    CustomerGroup = apps.get_model("customers", "CustomerGroup")
    for code, name in GROUPS:
        CustomerGroup.objects.update_or_create(
            code=code,
            defaults={"name": name},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("customers", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_groups, migrations.RunPython.noop),
    ]
