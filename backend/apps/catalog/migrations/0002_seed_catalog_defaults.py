from django.db import migrations

CATEGORIES = [
    ("paper_office", "چاپ کاغذی و اداری"),
    ("book_publishing", "چاپ کتاب و انتشارات"),
    ("wide_format_advertising", "چاپ عریض و تبلیغاتی"),
    ("packaging_box", "بسته‌بندی و جعبه"),
    ("mug_tableware", "چاپ روی ماگ و ظروف"),
    ("promotional_gifts", "هدایای تبلیغاتی"),
    ("textile_apparel", "چاپ پارچه و پوشاک"),
    ("uv_uv_dtf", "چاپ UV و UV DTF"),
    ("glow_reflective", "چاپ شب‌تاب و رفلکتیو"),
    ("carpet_rug", "چاپ فرش و قالیچه"),
    ("lanyard_bracelet", "بند و دستبند"),
    ("digital_accessories", "محصولات دیجیتال و جانبی"),
    ("engraving_industrial", "حکاکی و چاپ صنعتی"),
    ("decorative_products", "محصولات دکوراتیو"),
    ("design_specialized_services", "طراحی و خدمات تخصصی"),
]

PRODUCTION_METHODS = [
    ("digital", "Digital"),
    ("offset", "Offset"),
    ("eco_solvent", "Eco-solvent / Solvent"),
    ("uv", "UV"),
    ("uv_dtf", "UV DTF"),
    ("sublimation", "Sublimation"),
    ("silkscreen", "Silkscreen"),
    ("thermal", "Thermal"),
    ("laser", "Laser"),
]


def seed_catalog_defaults(apps, schema_editor):
    ProductCategory = apps.get_model("catalog", "ProductCategory")
    ProductionMethod = apps.get_model("catalog", "ProductionMethod")
    for index, (code, name) in enumerate(CATEGORIES, start=1):
        ProductCategory.objects.update_or_create(
            code=code,
            defaults={"name": name, "sort_order": index},
        )
    for index, (code, name) in enumerate(PRODUCTION_METHODS, start=1):
        ProductionMethod.objects.update_or_create(
            code=code,
            defaults={"name": name, "sort_order": index},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_catalog_defaults, migrations.RunPython.noop),
    ]
