from django.db import migrations

ROLES = [
    ("owner", "Owner", "Organization owner"),
    ("orderer", "Orderer", "Organization orderer"),
    ("approver", "Approver", "Organization approver"),
]


def seed_roles(apps, schema_editor):
    OrganizationRole = apps.get_model("customers", "OrganizationRole")
    for code, name, description in ROLES:
        OrganizationRole.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "description": description,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("customers", "0003_crm_organizations"),
    ]

    operations = [
        migrations.RunPython(seed_roles, migrations.RunPython.noop),
    ]
