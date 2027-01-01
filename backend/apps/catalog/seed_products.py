"""Curated quote-required catalog product definitions for Chapino.

This module is a pure data module: it contains no database access, prices,
supplier metadata, external media URLs, or financial policy values. Apply it
with ``python manage.py seed_catalog_products``.

Every seeded product is published, active, and marked ``quote_required`` so the
official price is always determined through the pricing/quote workflow.
"""

from __future__ import annotations

QUOTE_REQUIRED = "quote_required"


def attr(
    code: str,
    label: str,
    data_type: str,
    *,
    unit: str = "",
    required: bool = False,
    options: list[str] | None = None,
    rules: dict | None = None,
) -> dict:
    return {
        "code": code,
        "label": label,
        "data_type": data_type,
        "unit": unit,
        "is_required": required,
        "options": list(options or []),
        "validation_rules": dict(rules or {}),
    }


def single_attr(
    code: str,
    label: str,
    options: list[str],
    *,
    required: bool = True,
) -> dict:
    return attr(code, label, "single_choice", options=options, required=required)


def multi_attr(
    code: str,
    label: str,
    options: list[str],
    *,
    min_items: int = 0,
    max_items: int | None = None,
    required: bool = False,
) -> dict:
    rules: dict = {}
    if min_items:
        rules["min_items"] = min_items
    if max_items is not None:
        rules["max_items"] = max_items
    return attr(
        code,
        label,
        "multi_choice",
        options=options,
        required=required,
        rules=rules,
    )


def text_attr(
    code: str,
    label: str,
    *,
    min_length: int | None = None,
    max_length: int | None = None,
    required: bool = False,
) -> dict:
    rules: dict = {}
    if min_length is not None:
        rules["min_length"] = min_length
    if max_length is not None:
        rules["max_length"] = max_length
    return attr(code, label, "text", required=required, rules=rules)


def number_attr(
    code: str,
    label: str,
    *,
    min_value: int,
    max_value: int,
    unit: str = "",
    required: bool = True,
) -> dict:
    return attr(
        code,
        label,
        "integer",
        unit=unit,
        required=required,
        rules={"min_value": min_value, "max_value": max_value},
    )


def decimal_attr(
    code: str,
    label: str,
    *,
    min_value: int | float,
    max_value: int | float,
    unit: str = "",
    required: bool = False,
) -> dict:
    return attr(
        code,
        label,
        "decimal",
        unit=unit,
        required=required,
        rules={"min_value": min_value, "max_value": max_value},
    )


def dimension_attr(
    code: str = "dimensions",
    label: str = "ابعاد (طول × عرض × ارتفاع)",
) -> dict:
    return attr(code, label, "dimension", required=True)


def color_attr(code: str = "color", label: str = "رنگ") -> dict:
    return attr(code, label, "color", required=False)


def boolean_attr(code: str, label: str, *, required: bool = False) -> dict:
    return attr(code, label, "boolean", required=required)


def value(code: str, name: str) -> dict:
    return {"code": code, "name": name}


def option(code: str, name: str, *values: dict) -> dict:
    return {"code": code, "name": name, "values": list(values)}


def group(code: str, name: str, *options: dict) -> dict:
    return {"code": code, "name": name, "options": list(options)}


def variant(sku: str, name: str, **option_values: str) -> dict:
    return {"sku": sku, "name": name, "option_values": option_values}


def product(
    category_code: str,
    sku: str,
    name: str,
    slug: str,
    short_description: str,
    description: str,
    production_methods: list[str],
    attributes: list[dict],
    *,
    option_groups: list[dict] | None = None,
    variants: list[dict] | None = None,
) -> dict:
    return {
        "category_code": category_code,
        "sku": sku,
        "name": name,
        "slug": slug,
        "short_description": short_description,
        "description": description,
        "availability_status": QUOTE_REQUIRED,
        "is_active": True,
        "is_published": True,
        "production_methods": list(production_methods),
        "attributes": list(attributes),
        "option_groups": list(option_groups or []),
        "variants": list(variants or []),
    }


PRODUCTS = [
    # ------------------------------------------------------------------
    # 1. چاپ کاغذی و اداری (paper_office)
    # ------------------------------------------------------------------
    product(
        "paper_office",
        "CH-PO-01",
        "کارت ویزیت",
        "business-card",
        "کارت ویزیت لمینتی، گلاسه یا کرافت با امکان چاپ یک‌رو و دورو.",
        "کارت ویزیت برای معرفی کسب‌وکار و ارائه اطلاعات تماس استفاده می‌شود. "
        "جنس کاغذ، اندازه، تیراژ و امکانات تکمیلی را در درخواست استعلام مشخص کنید تا قیمت رسمی اعلام شود.",
        ["offset", "digital"],
        [
            single_attr(
                "paper_type",
                "نوع کاغذ",
                ["گلاسه ۳۰۰ گرم", "لمینت مات", "لمینت براق", "کرافت"],
            ),
            single_attr(
                "size",
                "اندازه کارت",
                ["۸.۵×۴.۸ سانتی‌متر", "۹×۵ سانتی‌متر", "۹×۵.۵ سانتی‌متر"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=100000,
                unit="عدد",
            ),
            boolean_attr("double_sided", "چاپ دورو"),
            multi_attr(
                "finish",
                "امکانات تکمیلی",
                ["سلفون مات", "سلفون براق", "طلاکوب", "برجسته‌سازی"],
                max_items=2,
            ),
        ],
        option_groups=[
            group(
                "finish",
                "پایان‌بندی",
                option(
                    "lamination",
                    "نوع روکش",
                    value("matte", "سلفون مات"),
                    value("glossy", "سلفون براق"),
                    value("spot_uv", "یووی موضعی"),
                ),
            )
        ],
        variants=[
            variant("CH-PO-01-MATTE", "کارت ویزیت با روکش مات", lamination="matte"),
            variant("CH-PO-01-GLOSS", "کارت ویزیت با روکش براق", lamination="glossy"),
        ],
    ),
    product(
        "paper_office",
        "CH-PO-02",
        "سربرگ و پاکت اداری",
        "letterhead-envelope",
        "سربرگ رسمی سازمانی و پاکت اداری هماهنگ با هویت بصری کسب‌وکار.",
        "سربرگ و پاکت اداری برای مکاتبات رسمی و ارائه هویت سازمانی چاپ می‌شوند. "
        "نوع کاغذ، اندازه و تعداد رنگ را برای دریافت پیش‌فاکتور مشخص کنید.",
        ["offset", "digital"],
        [
            single_attr(
                "paper_type",
                "نوع کاغذ",
                ["تحریر ۸۰ گرم", "گلاسه ۱۲۰ گرم", "کرافت"],
            ),
            single_attr("size", "اندازه", ["A4", "A5", "B5"]),
            single_attr("color_mode", "تعداد رنگ چاپ", ["چهاررنگ", "تک‌رنگ"]),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=50000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "paper_office",
        "CH-PO-03",
        "بروشور و تراکت",
        "brochure-flyer",
        "بروشور چندلت، تراکت تک‌برگی و اقلام تبلیغاتی کاغذی.",
        "بروشور و تراکت برای معرفی خدمات، محصولات و کمپین‌های تبلیغاتی به کار می‌روند. "
        "نوع کاغذ، اندازه، نوع تا و تیراژ سفارش را در استعلام مشخص کنید.",
        ["offset", "digital"],
        [
            single_attr(
                "paper_type",
                "نوع کاغذ",
                ["گلاسه ۱۳۵ گرم", "گلاسه ۱۷۰ گرم", "گلاسه ۲۰۰ گرم", "تحریر"],
            ),
            single_attr("size", "اندازه", ["A4", "A5", "A3", "DL"]),
            single_attr(
                "folding",
                "نوع تا",
                ["بدون تا", "دو‌لت", "سه‌لت", "چهار‌لت"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=100000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "paper_office",
        "CH-PO-04",
        "برچسب و لیبل اداری",
        "office-labels",
        "لیبل‌های چسبی اداری و بسته‌بندی در جنس‌ها و اندازه‌های مختلف.",
        "برچسب‌ها برای شناسایی پرونده‌ها، محصولات و بسته‌بندی‌ها استفاده می‌شوند. "
        "جنس لیبل، اندازه، تیراژ و جهت رول را برای اعلام قیمت دقیق مشخص کنید.",
        ["thermal", "digital", "offset"],
        [
            single_attr(
                "material",
                "جنس لیبل",
                ["کاغذی", "شفاف", "متالایز", "ضدآب"],
            ),
            single_attr(
                "label_size",
                "اندازه لیبل",
                ["۵×۲.۵ سانتی‌متر", "۷×۵ سانتی‌متر", "۱۰×۷ سانتی‌متر"],
            ),
            single_attr(
                "roll_direction",
                "جهت رول",
                ["افقی", "عمودی"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=500,
                max_value=200000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 2. چاپ کتاب و انتشارات (book_publishing)
    # ------------------------------------------------------------------
    product(
        "book_publishing",
        "CH-BP-01",
        "چاپ کتاب",
        "book-printing",
        "چاپ کتاب با انواع قطع، کاغذ و صحافی شومیز یا جلد سخت.",
        "چاپ کتاب برای نشر عمومی، کتاب‌های دانشگاهی و آثار ادبی انجام می‌شود. "
        "تعداد صفحات، قطع، نوع کاغذ، نوع صحافی و تیراژ را در استعلام وارد کنید.",
        ["offset", "digital"],
        [
            number_attr(
                "page_count",
                "تعداد صفحات",
                min_value=16,
                max_value=2000,
                unit="صفحه",
            ),
            single_attr(
                "book_size",
                "قطع کتاب",
                ["رقعی", "وزیری", "رحلی", "جیبی", "A5"],
            ),
            single_attr(
                "paper_type",
                "نوع کاغذ",
                ["تحریر ۷۰ گرم", "تحریر ۸۰ گرم", "گلاسه ۱۱۵ گرم"],
            ),
            single_attr(
                "binding",
                "نوع صحافی",
                ["شومیز", "جلد سخت", "فنر", "منگنه"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=50000,
                unit="نسخه",
            ),
        ],
        option_groups=[
            group(
                "cover",
                "جلد",
                option(
                    "binding",
                    "نوع صحافی",
                    value("paperback", "شومیز"),
                    value("hardcover", "جلد سخت"),
                ),
            )
        ],
        variants=[
            variant("CH-BP-01-PB", "کتاب شومیز", binding="paperback"),
            variant("CH-BP-01-HC", "کتاب جلد سخت", binding="hardcover"),
        ],
    ),
    product(
        "book_publishing",
        "CH-BP-02",
        "مجله و سالنامه",
        "magazine-yearbook",
        "چاپ مجله، کاتالوگ و سالنامه با صحافی و کاغذ متناسب با محتوا.",
        "مجله و سالنامه برای انتشار دوره‌ای، گزارش سالانه و کاتالوگ محصولات چاپ می‌شوند. "
        "تعداد صفحات، قطع و نوع صحافی را در درخواست استعلام مشخص کنید.",
        ["offset", "digital"],
        [
            number_attr(
                "page_count",
                "تعداد صفحات",
                min_value=16,
                max_value=1000,
                unit="صفحه",
            ),
            single_attr(
                "book_size",
                "قطع",
                ["A4", "A5", "رحلی", "وزیری"],
            ),
            single_attr(
                "paper_type",
                "نوع کاغذ",
                ["گلاسه ۱۱۵ گرم", "گلاسه ۱۳۵ گرم", "تحریر ۸۰ گرم"],
            ),
            single_attr(
                "binding",
                "نوع صحافی",
                ["شومیز", "جلد سخت", "فنر"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=30000,
                unit="نسخه",
            ),
        ],
    ),
    product(
        "book_publishing",
        "CH-BP-03",
        "جلد و صحافی کتاب",
        "book-cover-binding",
        "طراحی و اجرای جلد سخت، شومیز و صحافی‌های ویژه کتاب.",
        "جلد و صحافی، دوام و ظاهر نهایی کتاب را تعیین می‌کند. "
        "نوع جلد، امکانات تکمیلی، قطع و تیراژ را برای استعلام قیمت مشخص کنید.",
        ["offset", "digital"],
        [
            single_attr(
                "cover_type",
                "نوع جلد",
                ["جلد سخت", "شومیز", "جلد چرمی"],
            ),
            multi_attr(
                "cover_finish",
                "تکمیلات جلد",
                ["سلفون مات", "سلفون براق", "طلاکوب", "UV موضعی"],
                max_items=3,
            ),
            single_attr(
                "book_size",
                "قطع کتاب",
                ["رقعی", "وزیری", "رحلی", "A4"],
            ),
            color_attr("cover_color", "رنگ جلد"),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=50000,
                unit="نسخه",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 3. چاپ عریض و تبلیغاتی (wide_format_advertising)
    # ------------------------------------------------------------------
    product(
        "wide_format_advertising",
        "CH-WF-01",
        "بنر و بیلبورد",
        "banner-billboard",
        "چاپ بنر، بیلبورد و تابلوهای تبلیغاتی در ابعاد بزرگ.",
        "بنر و بیلبورد برای تبلیغات محیطی، فروشگاهی و رویدادها استفاده می‌شود. "
        "ابعاد، جنس پارچه، تیراژ و نیاز به نصب را در استعلام مشخص کنید.",
        ["eco_solvent", "uv"],
        [
            dimension_attr("dimensions", "ابعاد بنر (طول × عرض)"),
            single_attr(
                "material",
                "جنس بنر",
                ["بنر مش", "بنر وینیل", "بک‌لایت", "پارچه‌ای"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=1000,
                unit="عدد",
            ),
            boolean_attr("installation", "نیاز به نصب"),
        ],
    ),
    product(
        "wide_format_advertising",
        "CH-WF-02",
        "استیکر و برچسب عریض",
        "wide-sticker",
        "استیکرهای عریض تبلیغاتی، شیشه‌ای و کف‌چسب برای فضاهای تجاری.",
        "استیکر و برچسب عریض برای ویترین، خودرو، دیوار و کف فضاهای تجاری چاپ می‌شود. "
        "ابعاد، جنس، روکش و تعداد را برای دریافت قیمت مشخص کنید.",
        ["eco_solvent", "uv"],
        [
            dimension_attr("dimensions", "ابعاد استیکر"),
            single_attr(
                "material",
                "جنس استیکر",
                ["وینیل", "شفاف", "متالایز", "نصب شیشه‌ای"],
            ),
            single_attr(
                "lamination",
                "روکش",
                ["بدون روکش", "مات", "براق"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "wide_format_advertising",
        "CH-WF-03",
        "استند رول‌آپ و نمایشگاهی",
        "rollup-stand",
        "استندهای نمایشگاهی رول‌آپ، پاپ‌آپ و پرتابل با گرافیک اختصاصی.",
        "استندهای نمایشگاهی برای غرفه‌ها، همایش‌ها و نمایشگاه‌های تجاری به کار می‌روند. "
        "نوع استند، اندازه، جنس گرافیک و تعداد را در استعلام وارد کنید.",
        ["eco_solvent", "uv"],
        [
            single_attr(
                "display_size",
                "اندازه استند",
                [
                    "۸۵×۲۰۰ سانتی‌متر",
                    "۱۰۰×۲۰۰ سانتی‌متر",
                    "۱۲۰×۲۰۰ سانتی‌متر",
                    "پاپ‌آپ",
                ],
            ),
            single_attr(
                "stand_type",
                "نوع استند",
                ["رول‌آپ", "پاپ‌آپ", "پرتابل", "پشت‌تاب"],
            ),
            single_attr(
                "graphic_material",
                "جنس گرافیک",
                ["بنر وینیل", "بک‌لایت", "پارچه"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=500,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 4. بسته‌بندی و جعبه (packaging_box)
    # ------------------------------------------------------------------
    product(
        "packaging_box",
        "CH-PK-01",
        "جعبه مقوایی",
        "cardboard-box",
        "جعبه‌های مقوایی فروشگاهی، پستی و تاشو با چاپ اختصاصی.",
        "جعبه مقوایی برای بسته‌بندی محصولات خرده‌فروشی، ارسال پستی و هدایای تبلیغاتی استفاده می‌شود. "
        "نوع جعبه، ابعاد، جنس مقوا، تعداد رنگ و تیراژ را مشخص کنید.",
        ["offset", "digital", "uv"],
        [
            single_attr(
                "box_type",
                "نوع جعبه",
                ["جعبه فروشگاهی", "جعبه کشویی", "جعبه پستی", "جعبه تاشو"],
            ),
            dimension_attr("dimensions", "ابعاد جعبه (طول × عرض × ارتفاع)"),
            single_attr(
                "material",
                "جنس مقوا",
                ["مقوای پشت طوسی", "ایندربرد", "کرافت", "گلاسه"],
            ),
            number_attr(
                "print_colors",
                "تعداد رنگ چاپ",
                min_value=1,
                max_value=6,
                unit="رنگ",
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=100000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "packaging_box",
        "CH-PK-02",
        "جعبه هارد‌باکس",
        "rigid-box",
        "جعبه‌های هارد‌باکس لوکس با روکش، فوم و تکمیلات ویژه هدیه.",
        "جعبه هارد‌باکس برای بسته‌بندی هدایای سازمانی، محصولات لوکس و ست‌های هدیه مناسب است. "
        "ابعاد، جنس روکش، نوع فوم و تکمیلات جلد را برای استعلام مشخص کنید.",
        ["offset", "digital", "uv"],
        [
            dimension_attr("dimensions", "ابعاد جعبه (طول × عرض × ارتفاع)"),
            single_attr(
                "cover_material",
                "جنس روکش",
                ["کاغذ کتان", "سلفون مخملی", "چرم مصنوعی", "گلاسه"],
            ),
            single_attr(
                "insert_type",
                "نوع فوم یا آستر",
                ["فوم", "مقوایی", "مخمل", "بدون فوم"],
                required=False,
            ),
            multi_attr(
                "cover_finish",
                "تکمیلات جلد",
                ["طلاکوب", "دبوس", "UV موضعی", "برجسته‌سازی"],
                max_items=3,
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=50,
                max_value=20000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "packaging_box",
        "CH-PK-03",
        "ساک دستی و بسته‌بندی کاغذی",
        "paper-bag-packaging",
        "ساک دستی کاغذی، لمینتی و پاکت‌های بسته‌بندی با چاپ اختصاصی.",
        "ساک دستی و بسته‌بندی کاغذی برای فروشگاه‌ها، رویدادها و هدایای تبلیغاتی چاپ می‌شود. "
        "نوع ساک، ابعاد، جنس، نوع دسته و تیراژ را در استعلام وارد کنید.",
        ["offset", "digital"],
        [
            single_attr(
                "bag_type",
                "نوع ساک",
                ["ساک دستی کاغذی", "ساک دستی لمینتی", "پاکت کرافت"],
            ),
            dimension_attr("dimensions", "ابعاد ساک (طول × عرض × ارتفاع)"),
            single_attr(
                "material",
                "جنس کاغذ",
                ["کرافت", "گلاسه", "لمینتی"],
            ),
            single_attr(
                "handle_type",
                "نوع دسته",
                ["دسته کاغذی", "دسته پارچه‌ای", "دسته ریبونی"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=30000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 5. چاپ روی ماگ و ظروف (mug_tableware)
    # ------------------------------------------------------------------
    product(
        "mug_tableware",
        "CH-MG-01",
        "ماگ سفید",
        "white-mug",
        "ماگ سرامیکی سفید با چاپ یک‌طرفه، دور کامل یا دوطرفه.",
        "ماگ سفید یکی از رایج‌ترین هدایای تبلیغاتی و محصولات سفارشی است. "
        "اندازه ماگ، محل چاپ، تیراژ و نیاز به جعبه هدیه را مشخص کنید.",
        ["sublimation", "uv"],
        [
            single_attr(
                "mug_size",
                "اندازه ماگ",
                ["۱۱ اونس", "۱۵ اونس", "ماگ جادویی"],
            ),
            single_attr(
                "print_area",
                "محل چاپ",
                ["یک‌طرفه", "دور کامل", "دوطرفه"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=10000,
                unit="عدد",
            ),
            boolean_attr("gift_box", "جعبه هدیه"),
        ],
        option_groups=[
            group(
                "print",
                "چاپ",
                option(
                    "placement",
                    "محل چاپ",
                    value("one_side", "یک‌طرفه"),
                    value("wrap", "دور کامل"),
                ),
            )
        ],
        variants=[
            variant("CH-MG-01-ONE", "ماگ سفید یک‌طرفه", placement="one_side"),
            variant("CH-MG-01-WRAP", "ماگ سفید دور کامل", placement="wrap"),
        ],
    ),
    product(
        "mug_tableware",
        "CH-MG-02",
        "ماگ رنگی و دو‌جداره",
        "colored-double-wall-mug",
        "ماگ‌های رنگی، دو‌جداره و حرارتی مناسب هدایای سازمانی.",
        "ماگ رنگی و دو‌جداره برای هدایای تبلیغاتی و فروشگاهی استفاده می‌شود. "
        "نوع ماگ، رنگ، محل چاپ و تعداد را برای دریافت قیمت مشخص کنید.",
        ["sublimation", "uv"],
        [
            single_attr(
                "mug_type",
                "نوع ماگ",
                ["دو‌جداره", "رنگی", "ماگ حرارتی", "ماگ سرامیکی"],
            ),
            single_attr(
                "mug_color",
                "رنگ ماگ",
                ["سفید", "مشکی", "آبی", "قرمز", "صورتی"],
            ),
            single_attr(
                "print_area",
                "محل چاپ",
                ["یک‌طرفه", "دور کامل", "دوطرفه"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=10000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "mug_tableware",
        "CH-MG-03",
        "ظروف سفالی و کاسه",
        "ceramic-tableware",
        "چاپ روی کاسه، بشقاب، لیوان سرامیکی و ظروف تزئینی.",
        "ظروف سفالی و سرامیکی با چاپ رنگی، لعاب‌کاری یا حکاکی لیزری سفارشی می‌شوند. "
        "نوع ظرف، شیوه تزئین، رنگ و تعداد را در استعلام وارد کنید.",
        ["sublimation", "uv"],
        [
            single_attr(
                "item_type",
                "نوع ظرف",
                ["کاسه", "بشقاب", "لیوان سرامیکی", "گلدان"],
            ),
            single_attr(
                "decoration_type",
                "شیوه تزئین",
                ["چاپ رنگی", "لعاب‌کاری", "حکاکی لیزری"],
            ),
            color_attr("color", "رنگ"),
            number_attr(
                "quantity",
                "تعداد",
                min_value=5,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 6. هدایای تبلیغاتی (promotional_gifts)
    # ------------------------------------------------------------------
    product(
        "promotional_gifts",
        "CH-PG-01",
        "خودکار و جای‌خودکاری",
        "promotional-pen",
        "خودکار، روان‌نویس و ماژیک تبلیغاتی با چاپ یا حکاکی لوگو.",
        "خودکار و جای‌خودکاری از پرکاربردترین هدایای تبلیغاتی سازمان‌ها هستند. "
        "نوع خودکار، روش چاپ، تعداد رنگ و تیراژ را مشخص کنید.",
        ["silkscreen", "uv"],
        [
            single_attr(
                "pen_type",
                "نوع خودکار",
                ["خودکار پلاستیکی", "خودکار فلزی", "روان‌نویس", "ماژیک"],
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ تامپو", "حکاکی لیزری", "چاپ سیلک"],
            ),
            number_attr(
                "print_colors",
                "تعداد رنگ چاپ",
                min_value=1,
                max_value=4,
                unit="رنگ",
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=100,
                max_value=100000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "promotional_gifts",
        "CH-PG-02",
        "فلش مموری هدیه",
        "promotional-usb",
        "فلش مموری تبلیغاتی با بدنه‌های مختلف و چاپ یا حکاکی اختصاصی.",
        "فلش مموری هدیه برای هدایای سازمانی، نمایشگاه‌ها و بسته‌های تبلیغاتی مناسب است. "
        "ظرفیت، جنس بدنه، روش چاپ و تعداد را در استعلام وارد کنید.",
        ["uv", "silkscreen", "laser"],
        [
            single_attr(
                "capacity",
                "ظرفیت",
                ["۸ گیگابایت", "۱۶ گیگابایت", "۳۲ گیگابایت", "۶۴ گیگابایت"],
            ),
            single_attr(
                "body_material",
                "جنس بدنه",
                ["پلاستیکی", "فلزی", "چوبی", "چرمی"],
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ UV", "حکاکی لیزری", "چاپ سیلک"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=20,
                max_value=20000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "promotional_gifts",
        "CH-PG-03",
        "ست هدیه تبلیغاتی",
        "promotional-gift-set",
        "ست‌های هدیه سازمانی شامل خودکار، دفتر، ماگ و اقلام انتخابی.",
        "ست هدیه تبلیغاتی برای قدردانی از مشتریان، کارکنان و شرکای تجاری تهیه می‌شود. "
        "اقلام ست، نوع بسته‌بندی، محل درج لوگو و تعداد را مشخص کنید.",
        ["silkscreen", "uv", "laser"],
        [
            multi_attr(
                "set_items",
                "اقلام ست",
                [
                    "خودکار",
                    "دفتر یادداشت",
                    "ماگ",
                    "فلش مموری",
                    "جاکلیدی",
                    "پاوربانک",
                ],
                min_items=1,
                max_items=6,
                required=True,
            ),
            single_attr(
                "packaging_type",
                "نوع بسته‌بندی",
                ["جعبه مقوایی", "جعبه هارد‌باکس", "کیسه پارچه‌ای"],
            ),
            single_attr(
                "logo_position",
                "محل درج لوگو",
                ["روی جلد", "روی هر آیتم", "هر دو"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=5000,
                unit="ست",
            ),
            text_attr(
                "gift_note",
                "یادداشت هدیه",
                max_length=500,
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 7. چاپ پارچه و پوشاک (textile_apparel)
    # ------------------------------------------------------------------
    product(
        "textile_apparel",
        "CH-TX-01",
        "تیشرت و پوشاک",
        "printed-tshirt",
        "چاپ تیشرت، هودی و لباس کار با روش‌های سیلک، UV DTF و سابلیمیشن.",
        "تیشرت و پوشاک چاپی برای تیم‌ها، رویدادها و هدایای تبلیغاتی تولید می‌شود. "
        "نوع پوشاک، سایزبندی، محل چاپ، تعداد رنگ و تیراژ را مشخص کنید.",
        ["silkscreen", "uv_dtf", "sublimation"],
        [
            single_attr(
                "garment_type",
                "نوع پوشاک",
                ["تیشرت نخی", "تیشرت پلی‌استر", "هودی", "لباس کار"],
            ),
            multi_attr(
                "sizes",
                "سایزبندی",
                ["S", "M", "L", "XL", "XXL"],
                min_items=1,
                max_items=5,
                required=True,
            ),
            single_attr(
                "print_area",
                "محل چاپ",
                ["سینه", "پشت", "آستین", "تمام‌قد"],
            ),
            number_attr(
                "print_colors",
                "تعداد رنگ چاپ",
                min_value=1,
                max_value=8,
                unit="رنگ",
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=10000,
                unit="عدد",
            ),
        ],
        option_groups=[
            group(
                "garment",
                "پوشاک",
                option(
                    "color",
                    "رنگ لباس",
                    value("white", "سفید"),
                    value("black", "مشکی"),
                    value("navy", "سرمه‌ای"),
                ),
            )
        ],
        variants=[
            variant("CH-TX-01-WHITE", "تیشرت سفید", color="white"),
            variant("CH-TX-01-BLACK", "تیشرت مشکی", color="black"),
            variant("CH-TX-01-NAVY", "تیشرت سرمه‌ای", color="navy"),
        ],
    ),
    product(
        "textile_apparel",
        "CH-TX-02",
        "شال و روسری",
        "printed-scarf",
        "چاپ شال، روسری و پارچه‌های تزئینی با طرح اختصاصی.",
        "شال و روسری چاپی برای هدایای تبلیغاتی و محصولات پوشاکی سفارشی تولید می‌شود. "
        "جنس پارچه، ابعاد، نوع طرح و تعداد را در استعلام وارد کنید.",
        ["sublimation", "uv_dtf"],
        [
            single_attr(
                "fabric_type",
                "جنس پارچه",
                ["ابریشم", "کرپ", "پنبه‌ای", "پلی‌استر"],
            ),
            dimension_attr("dimensions", "ابعاد شال"),
            single_attr(
                "print_pattern",
                "نوع طرح",
                ["طرح اختصاصی", "طرح تکراری", "طرح تمام‌رنگی"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=20,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "textile_apparel",
        "CH-TX-03",
        "کیف و لباس چاپی",
        "printed-bag-apparel",
        "چاپ کیف پارچه‌ای، کنفی، کیف پول و لباس‌های ورزشی.",
        "کیف و لباس چاپی برای هدایای تبلیغاتی، فروشگاه‌ها و رویدادهای ورزشی مناسب است. "
        "نوع محصول، جنس، روش چاپ و تعداد را مشخص کنید.",
        ["silkscreen", "uv_dtf", "sublimation"],
        [
            single_attr(
                "item_type",
                "نوع محصول",
                ["کیف پارچه‌ای", "کیف کنفی", "کیف پول", "لباس ورزشی"],
            ),
            single_attr(
                "material",
                "جنس",
                ["پارچه کتان", "کنف", "نئوپرن", "پارچه پلی‌استر"],
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ سیلک", "چاپ UV DTF", "چاپ حرارتی"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=20,
                max_value=10000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 8. چاپ UV و UV DTF (uv_uv_dtf)
    # ------------------------------------------------------------------
    product(
        "uv_uv_dtf",
        "CH-UV-01",
        "چاپ UV روی اجسام",
        "uv-object-printing",
        "چاپ UV با کیفیت بالا روی پلاستیک، فلز، شیشه، چوب و سرامیک.",
        "چاپ UV روی اجسام امکان چاپ مستقیم و بادوام روی سطوح مختلف را فراهم می‌کند. "
        "نوع جسم، ابعاد، تعداد طرف‌های چاپ و تیراژ را در استعلام وارد کنید.",
        ["uv", "uv_dtf"],
        [
            single_attr(
                "object_type",
                "نوع جسم",
                ["پلاستیک", "فلز", "شیشه", "چوب", "سرامیک"],
            ),
            dimension_attr("object_dimensions", "ابعاد جسم"),
            single_attr(
                "print_sides",
                "تعداد طرف‌های چاپ",
                ["یک‌طرفه", "دوطرفه"],
            ),
            single_attr(
                "surface_coating",
                "پوشش سطح",
                ["پرایمر", "بدون پرایمر"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=20000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "uv_uv_dtf",
        "CH-UV-02",
        "استیکر UV DTF",
        "uv-dtf-sticker",
        "استیکرهای UV DTF براق، مات، طلایی، نقره‌ای و شب‌تاب.",
        "استیکر UV DTF برای انتقال طرح روی سطوح مختلف بدون نیاز به تجهیزات چاپ مستقیم استفاده می‌شود. "
        "اندازه، نوع انتقال، نوع برش و تعداد را مشخص کنید.",
        ["uv_dtf", "uv"],
        [
            single_attr(
                "sticker_size",
                "اندازه استیکر",
                ["A6", "A5", "A4", "A3", "سفارشی"],
            ),
            single_attr(
                "transfer_type",
                "نوع انتقال",
                ["براق", "مات", "طلایی", "نقره‌ای", "شب‌تاب"],
            ),
            single_attr(
                "cut_type",
                "نوع برش",
                ["برش دور", "برش دایکات", "شیت کامل"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=10,
                max_value=50000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "uv_uv_dtf",
        "CH-UV-03",
        "پلاک و تابلو UV",
        "uv-plaque-sign",
        "پلاک و تابلوهای اکریلیک، فلزی، شیشه‌ای و چوبی با چاپ UV.",
        "پلاک و تابلو UV برای تابلوهای اداری، راهنما و پلاک‌های تزئینی ساخته می‌شود. "
        "جنس پلاک، ابعاد، ضخامت و تعداد را در استعلام مشخص کنید.",
        ["uv", "laser"],
        [
            single_attr(
                "plaque_material",
                "جنس پلاک",
                ["اکریلیک", "فلز", "شیشه", "چوب"],
            ),
            dimension_attr("dimensions", "ابعاد پلاک"),
            decimal_attr(
                "thickness_mm",
                "ضخامت",
                min_value=1,
                max_value=30,
                unit="میلی‌متر",
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 9. چاپ شب‌تاب و رفلکتیو (glow_reflective)
    # ------------------------------------------------------------------
    product(
        "glow_reflective",
        "CH-GR-01",
        "استیکر شب‌تاب",
        "glow-sticker",
        "استیکرهای شب‌تاب و فسفرسانس با درخشش در تاریکی.",
        "استیکر شب‌تاب برای علائم ایمنی، تزئینات و محصولات تبلیغاتی استفاده می‌شود. "
        "جنس، ابعاد، رنگ درخشش و تعداد را در استعلام وارد کنید.",
        ["digital", "uv"],
        [
            single_attr(
                "material",
                "جنس استیکر",
                ["وینیل شب‌تاب", "کاغذی شب‌تاب", "متالایز"],
            ),
            dimension_attr("dimensions", "ابعاد استیکر"),
            single_attr(
                "glow_color",
                "رنگ درخشش",
                ["سبز", "آبی", "زرد", "نارنجی"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=10,
                max_value=20000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "glow_reflective",
        "CH-GR-02",
        "لباس و بنر رفلکتیو",
        "reflective-apparel-banner",
        "چاپ لباس کار، جلیقه و بنر با متریال رفلکتیو ایمنی.",
        "پارچه و بنر رفلکتیو برای لباس کار، جلیقه‌های ایمنی و تابلوهای هشداردهنده استفاده می‌شود. "
        "نوع محصول، ابعاد، کلاس رفلکتیو و تعداد را مشخص کنید.",
        ["silkscreen", "thermal", "eco_solvent"],
        [
            single_attr(
                "product_type",
                "نوع محصول",
                ["لباس کار", "جلیقه", "بنر", "نوار رفلکتیو"],
            ),
            dimension_attr("dimensions", "ابعاد"),
            single_attr(
                "reflective_level",
                "کلاس رفلکتیو",
                ["کلاس ۱", "کلاس ۲", "کلاس ۳"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=5,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "glow_reflective",
        "CH-GR-03",
        "تابلو و متریال شب‌تاب",
        "photoluminescent-sign",
        "تابلوهای ایمنی، خروج و مسیر فرار با متریال شب‌تاب.",
        "تابلو و متریال شب‌تاب برای علائم ایمنی، خروج اضطراری و مسیرهای فرار در ساختمان‌ها به کار می‌رود. "
        "نوع تابلو، ابعاد، جنس و تعداد را در استعلام وارد کنید.",
        ["uv", "digital", "silkscreen"],
        [
            single_attr(
                "sign_type",
                "نوع تابلو",
                ["تابلو ایمنی", "تابلو خروج", "مسیر فرار", "علائم راهنمایی"],
            ),
            dimension_attr("dimensions", "ابعاد تابلو"),
            single_attr(
                "material",
                "جنس تابلو",
                ["اکریلیک", "آلومینیوم", "وینیل", "فسفرسانس"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 10. چاپ فرش و قالیچه (carpet_rug)
    # ------------------------------------------------------------------
    product(
        "carpet_rug",
        "CH-CR-01",
        "فرش و قالیچه چاپی",
        "printed-carpet",
        "فرش، قالیچه و فرش کودک با طرح اختصاصی و چاپ تمام‌رنگی.",
        "فرش و قالیچه چاپی برای فضاهای تجاری، هدایای تبلیغاتی و دکوراسیون منزل استفاده می‌شود. "
        "نوع فرش، ابعاد، جنس الیاف و تعداد را مشخص کنید.",
        ["sublimation", "digital"],
        [
            single_attr(
                "carpet_type",
                "نوع فرش",
                ["قالیچه", "فرش بزرگ", "فرش کودک", "فرش ماشینی"],
            ),
            dimension_attr("dimensions", "ابعاد فرش"),
            single_attr(
                "material",
                "جنس الیاف",
                ["پلی‌استر", "اکریلیک", "نایلون", "پشم"],
            ),
            single_attr(
                "pile_height",
                "ارتفاع پرز",
                ["کوتاه", "متوسط", "بلند"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=500,
                unit="عدد",
            ),
        ],
        option_groups=[
            group(
                "size",
                "اندازه",
                option(
                    "size",
                    "اندازه فرش",
                    value("small", "قالیچه ۱×۱.۵"),
                    value("medium", "فرش ۲×۳"),
                    value("large", "فرش ۳×۴"),
                ),
            )
        ],
        variants=[
            variant("CH-CR-01-S", "قالیچه چاپی", size="small"),
            variant("CH-CR-01-M", "فرش چاپی متوسط", size="medium"),
            variant("CH-CR-01-L", "فرش چاپی بزرگ", size="large"),
        ],
    ),
    product(
        "carpet_rug",
        "CH-CR-02",
        "موکت و کفپوش تبلیغاتی",
        "promotional-floor-mat",
        "کفپوش و موکت تبلیغاتی برای ورودی فروشگاه‌ها و رویدادها.",
        "موکت و کفپوش تبلیغاتی برای برندسازی در ورودی فروشگاه‌ها، نمایشگاه‌ها و رویدادها استفاده می‌شود. "
        "ابعاد، جنس، نوع لبه و تعداد را در استعلام وارد کنید.",
        ["sublimation", "eco_solvent"],
        [
            dimension_attr("dimensions", "ابعاد کفپوش"),
            single_attr(
                "material",
                "جنس کفپوش",
                ["نمدی", "پلی‌استر", "لاستیکی", "قابل شست‌وشو"],
            ),
            single_attr(
                "edge_finish",
                "نوع لبه",
                ["دوخت لبه", "لبه گرد", "بدون حاشیه"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=10,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "carpet_rug",
        "CH-CR-03",
        "رانر و فرش راهرو",
        "carpet-runner",
        "رانر و فرش راهرو برای راهروهای هتل، اداره و فروشگاه.",
        "رانر و فرش راهرو برای پوشش راهروها و فضاهای پرتردد با طرح اختصاصی چاپ می‌شود. "
        "ابعاد، جنس، نوع پشت‌فرش و تعداد را مشخص کنید.",
        ["sublimation", "digital"],
        [
            dimension_attr("dimensions", "ابعاد رانر"),
            single_attr(
                "material",
                "جنس الیاف",
                ["پلی‌استر", "پلی‌آمید", "پشم"],
            ),
            single_attr(
                "backing",
                "پشت‌فرش",
                ["ضدلغزش", "استاندارد", "ضخیم"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=1000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 11. بند و دستبند (lanyard_bracelet)
    # ------------------------------------------------------------------
    product(
        "lanyard_bracelet",
        "CH-LB-01",
        "بند کارت و لانیارد",
        "lanyard-card-holder",
        "بند گردن، بند کارت و لانیارد با چاپ تمام‌رنگی و متعلقات متنوع.",
        "بند کارت و لانیارد برای کارکنان، همایش‌ها و نمایشگاه‌ها استفاده می‌شود. "
        "عرض بند، نوع متعلقات، سبک چاپ و تعداد را در استعلام مشخص کنید.",
        ["sublimation", "silkscreen"],
        [
            single_attr(
                "lanyard_width",
                "عرض بند",
                ["۱۰ میلی‌متر", "۱۵ میلی‌متر", "۲۰ میلی‌متر"],
            ),
            single_attr(
                "accessory_type",
                "نوع محصول",
                ["بند گردن", "بند کارت", "بند کلید", "قفل کارت"],
            ),
            single_attr(
                "print_style",
                "سبک چاپ",
                ["چاپ تمام‌رنگی", "چاپ یک‌رو", "حکاکی"],
            ),
            single_attr(
                "hook_type",
                "نوع قفل",
                ["قفل فلزی", "قفل پلاستیکی", "کارابین"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=50,
                max_value=50000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "lanyard_bracelet",
        "CH-LB-02",
        "دستبند و مچ‌بند",
        "printed-wristband",
        "دستبندهای سیلیکونی، پارچه‌ای و کاغذی مناسب رویدادها.",
        "دستبند و مچ‌بند برای ورود به رویدادها، هدایای تبلیغاتی و کمپین‌ها استفاده می‌شود. "
        "جنس، اندازه، نوع چاپ و تعداد را مشخص کنید.",
        ["sublimation", "silkscreen"],
        [
            single_attr(
                "wristband_material",
                "جنس دستبند",
                ["سیلیکون", "پارچه‌ای", "کاغذی", "مرواریدی"],
            ),
            single_attr(
                "size",
                "اندازه",
                ["کودک", "بزرگسال", "سفارشی"],
            ),
            single_attr(
                "print_type",
                "نوع چاپ",
                ["چاپ رنگی", "حکاکی", "برجسته"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=50,
                max_value=100000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "lanyard_bracelet",
        "CH-LB-03",
        "بند کلید و آویز",
        "key-strap",
        "بند کلید، آویز و بند گردن تبلیغاتی با چاپ اختصاصی.",
        "بند کلید و آویز برای هدایای تبلیغاتی، کلیدهای سازمانی و رویدادها تولید می‌شود. "
        "جنس، نوع اتصال، روش چاپ و تعداد را در استعلام وارد کنید.",
        ["silkscreen", "uv", "sublimation"],
        [
            single_attr(
                "material",
                "جنس",
                ["پلی‌استر", "نایلون", "چرم", "فلز"],
            ),
            single_attr(
                "attachment",
                "نوع اتصال",
                ["حلقه کلید", "کارابین", "بند گردن"],
            ),
            single_attr(
                "print_type",
                "روش چاپ",
                ["چاپ UV", "چاپ سیلک", "حکاکی لیزری"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=50,
                max_value=50000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 12. محصولات دیجیتال و جانبی (digital_accessories)
    # ------------------------------------------------------------------
    product(
        "digital_accessories",
        "CH-DA-01",
        "پاوربانک چاپی",
        "printed-power-bank",
        "پاوربانک‌های تبلیغاتی با ظرفیت و جنس بدنه مختلف.",
        "پاوربانک چاپی برای هدایای سازمانی، نمایشگاه‌ها و بسته‌های تبلیغاتی استفاده می‌شود. "
        "ظرفیت، جنس بدنه، روش چاپ و تعداد را مشخص کنید.",
        ["uv", "laser", "silkscreen"],
        [
            single_attr(
                "capacity",
                "ظرفیت",
                [
                    "۵۰۰۰ میلی‌آمپر",
                    "۱۰۰۰۰ میلی‌آمپر",
                    "۲۰۰۰۰ میلی‌آمپر",
                ],
            ),
            single_attr(
                "body_material",
                "جنس بدنه",
                ["پلاستیک", "آلومینیوم", "چرم"],
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ UV", "چاپ سیلک", "حکاکی لیزری"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=10000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "digital_accessories",
        "CH-DA-02",
        "قاب موبایل و لپ‌تاپ",
        "printed-device-case",
        "قاب گوشی، تبلت و لپ‌تاپ با چاپ اختصاصی UV و UV DTF.",
        "قاب موبایل و لپ‌تاپ چاپی برای فروشگاه‌ها، هدایای تبلیغاتی و سفارش‌های اختصاصی تولید می‌شود. "
        "نوع دستگاه، مدل دقیق، روش چاپ و تعداد را در استعلام وارد کنید.",
        ["uv", "uv_dtf"],
        [
            single_attr(
                "device_type",
                "نوع دستگاه",
                ["قاب گوشی", "قاب تبلت", "قاب لپ‌تاپ", "کاور"],
            ),
            text_attr(
                "device_model",
                "مدل دستگاه",
                min_length=1,
                max_length=100,
                required=True,
            ),
            single_attr(
                "print_type",
                "نوع چاپ",
                ["چاپ UV", "چاپ UV DTF", "چاپ سیلک"],
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=10000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "digital_accessories",
        "CH-DA-03",
        "هدفون و اسپیکر تبلیغاتی",
        "promotional-audio",
        "هدفون، اسپیکر بلوتوثی و هندزفری تبلیغاتی با چاپ لوگو.",
        "هدفون و اسپیکر تبلیغاتی برای هدایای سازمانی و کمپین‌های برندینگ استفاده می‌شود. "
        "نوع محصول، روش چاپ، نوع بسته‌بندی و تعداد را مشخص کنید.",
        ["uv", "laser", "silkscreen"],
        [
            single_attr(
                "product_type",
                "نوع محصول",
                ["هدفون", "اسپیکر بلوتوثی", "میکروفون", "هندزفری"],
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ UV", "چاپ سیلک", "حکاکی لیزری"],
            ),
            single_attr(
                "packaging",
                "نوع بسته‌بندی",
                ["جعبه ساده", "جعبه هدیه", "کیسه پارچه‌ای"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تیراژ",
                min_value=10,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 13. حکاکی و چاپ صنعتی (engraving_industrial)
    # ------------------------------------------------------------------
    product(
        "engraving_industrial",
        "CH-EI-01",
        "پلاک صنعتی و فلزی",
        "industrial-metal-plaque",
        "پلاک‌های آلومینیومی، استیل و برنجی با حکاکی لیزری یا چاپ سیلک.",
        "پلاک صنعتی و فلزی برای شناسایی تجهیزات، ماشین‌آلات و تابلوهای فنی استفاده می‌شود. "
        "جنس، ابعاد، روش حکاکی، ضخامت و تعداد را در استعلام وارد کنید.",
        ["laser", "silkscreen"],
        [
            single_attr(
                "material",
                "جنس پلاک",
                ["آلومینیوم", "استیل", "برنج", "مس"],
            ),
            dimension_attr("dimensions", "ابعاد پلاک"),
            single_attr(
                "engraving_method",
                "روش حکاکی",
                ["حکاکی لیزری", "چاپ سیلک", "حکاکی مکانیکی"],
            ),
            single_attr(
                "plate_thickness",
                "ضخامت پلاک",
                ["۰.۵ میلی‌متر", "۱ میلی‌متر", "۲ میلی‌متر", "۳ میلی‌متر"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=20000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "engraving_industrial",
        "CH-EI-02",
        "حکاکی روی چوب و سنگ",
        "wood-stone-engraving",
        "حکاکی لیزری و UV روی چوب، سنگ، شیشه، چرم و اکریلیک.",
        "حکاکی روی چوب و سنگ برای تابلوهای یادبود، هدایای اختصاصی و قطعات تزئینی انجام می‌شود. "
        "جنس، ابعاد، عمق حکاکی و تعداد را در استعلام مشخص کنید.",
        ["laser", "uv"],
        [
            single_attr(
                "material",
                "جنس قطعه",
                ["چوب", "سنگ", "شیشه", "چرم", "اکریلیک"],
            ),
            dimension_attr("dimensions", "ابعاد قطعه"),
            single_attr(
                "engraving_depth",
                "عمق حکاکی",
                ["سطحی", "نیم‌عمیق", "عمیق"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=5000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "engraving_industrial",
        "CH-EI-03",
        "شماره‌گذاری و حکاکی قطعات",
        "part-number-engraving",
        "شماره‌گذاری، حکاکی و علامت‌گذاری قطعات صنعتی و تجهیزات.",
        "شماره‌گذاری و حکاکی قطعات برای ردیابی، شناسایی و کنترل کیفیت تجهیزات صنعتی استفاده می‌شود. "
        "جنس قطعه، ابعاد، نوع علامت‌گذاری، بازه شماره سریال و تعداد را مشخص کنید.",
        ["laser", "uv"],
        [
            single_attr(
                "part_material",
                "جنس قطعه",
                ["فلز", "پلاستیک", "چوب", "شیشه"],
            ),
            dimension_attr("dimensions", "ابعاد قطعه"),
            single_attr(
                "marking_type",
                "نوع علامت‌گذاری",
                ["حکاکی لیزری", "چاپ UV", "برچسب صنعتی"],
            ),
            text_attr(
                "serial_range",
                "بازه شماره سریال",
                min_length=1,
                max_length=200,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=50000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 14. محصولات دکوراتیو (decorative_products)
    # ------------------------------------------------------------------
    product(
        "decorative_products",
        "CH-DP-01",
        "تابلو و پوستر دکوراتیو",
        "decorative-poster",
        "پوستر و تابلوهای دکوراتیو در اندازه‌ها و قاب‌های مختلف.",
        "تابلو و پوستر دکوراتیو برای منزل، دفتر کار و فضاهای تجاری چاپ و قاب‌بندی می‌شود. "
        "اندازه، جنس چاپ، نوع قاب و تعداد را در استعلام وارد کنید.",
        ["digital", "uv", "offset"],
        [
            single_attr(
                "poster_size",
                "اندازه پوستر",
                ["A3", "A2", "A1", "۵۰×۷۰", "۷۰×۱۰۰"],
            ),
            single_attr(
                "print_material",
                "جنس چاپ",
                ["کاغذ گلاسه", "بوم", "فوم‌برد", "شاسی"],
            ),
            single_attr(
                "frame_type",
                "نوع قاب",
                ["بدون قاب", "قاب چوبی", "قاب فلزی", "قاب شیشه‌ای"],
            ),
            boolean_attr("varnish", "روکش محافظ"),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=2000,
                unit="عدد",
            ),
        ],
        option_groups=[
            group(
                "frame",
                "قاب",
                option(
                    "frame_type",
                    "نوع قاب",
                    value("none", "بدون قاب"),
                    value("wood", "قاب چوبی"),
                    value("metal", "قاب فلزی"),
                ),
            )
        ],
        variants=[
            variant("CH-DP-01-WOOD", "پوستر دکوراتیو با قاب چوبی", frame_type="wood"),
            variant("CH-DP-01-METAL", "پوستر دکوراتیو با قاب فلزی", frame_type="metal"),
        ],
    ),
    product(
        "decorative_products",
        "CH-DP-02",
        "تابلوی چوبی و بوم",
        "wooden-canvas-art",
        "تابلوهای چوبی، بوم نقاشی و ام‌دی‌اف با چاپ و پوشش اختصاصی.",
        "تابلوی چوبی و بوم برای آثار هنری، عکس‌های خانوادگی و دکوراسیون داخلی استفاده می‌شود. "
        "جنس پایه، ابعاد، پوشش نهایی و تعداد را مشخص کنید.",
        ["uv", "laser"],
        [
            single_attr(
                "base_material",
                "جنس پایه",
                ["چوب", "بوم نقاشی", "ام‌دی‌اف", "شاسی"],
            ),
            dimension_attr("dimensions", "ابعاد تابلو"),
            single_attr(
                "finish",
                "پوشش نهایی",
                ["روغن جلا", "مات", "براق", "بدون پوشش"],
                required=False,
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=1000,
                unit="عدد",
            ),
        ],
    ),
    product(
        "decorative_products",
        "CH-DP-03",
        "ساعت و آینه چاپی",
        "printed-clock-mirror",
        "ساعت دیواری و آینه دکوراتیو با چاپ UV و سابلیمیشن.",
        "ساعت و آینه چاپی برای دکوراسیون منزل، هدایای تبلیغاتی و فضاهای تجاری تولید می‌شود. "
        "نوع محصول، قطر، روش چاپ و تعداد را در استعلام وارد کنید.",
        ["uv", "sublimation", "laser"],
        [
            single_attr(
                "product_type",
                "نوع محصول",
                ["ساعت دیواری", "آینه دکوراتیو", "تابلو ساعت", "آینه تبلیغاتی"],
            ),
            number_attr(
                "diameter_cm",
                "قطر",
                min_value=15,
                max_value=150,
                unit="سانتی‌متر",
            ),
            single_attr(
                "print_method",
                "روش چاپ",
                ["چاپ UV", "چاپ سابلیمیشن", "حکاکی لیزری"],
            ),
            number_attr(
                "quantity",
                "تعداد",
                min_value=1,
                max_value=2000,
                unit="عدد",
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # 15. طراحی و خدمات تخصصی (design_specialized_services)
    # ------------------------------------------------------------------
    product(
        "design_specialized_services",
        "CH-DS-01",
        "طراحی هویت بصری و لوگو",
        "brand-identity-design",
        "طراحی لوگو، ست اداری و کتاب برند برای کسب‌وکارها.",
        "خدمات هویت بصری شامل طراحی لوگو، ست اداری و راهنمای برند است. "
        "اقلام تحویلی، تعداد بازبینی‌ها، توضیح برند و قالب تحویل را مشخص کنید.",
        ["digital"],
        [
            multi_attr(
                "deliverable_types",
                "اقلام تحویلی",
                [
                    "لوگو",
                    "ست اداری",
                    "کتاب برند",
                    "بسته قالب شبکه‌های اجتماعی",
                    "راهنمای رنگ",
                ],
                min_items=1,
                max_items=5,
                required=True,
            ),
            number_attr(
                "revision_count",
                "تعداد نوبت بازبینی",
                min_value=1,
                max_value=10,
                unit="نوبت",
            ),
            text_attr(
                "brand_description",
                "توضیح برند و نیازها",
                min_length=10,
                max_length=2000,
                required=True,
            ),
            single_attr(
                "delivery_format",
                "قالب تحویل",
                ["PDF", "فایل لایه‌باز", "هر دو"],
                required=False,
            ),
        ],
    ),
    product(
        "design_specialized_services",
        "CH-DS-02",
        "طراحی بسته‌بندی",
        "packaging-design",
        "طراحی ساختار و گرافیک جعبه، پاکت، ساک دستی و بسته‌بندی.",
        "طراحی بسته‌بندی شامل طراحی ساختار، دایکات و گرافیک نهایی بسته است. "
        "نوع بسته، تعداد طرح‌ها، نیاز به دایکات و توضیح برند را وارد کنید.",
        ["digital"],
        [
            single_attr(
                "package_type",
                "نوع بسته‌بندی",
                ["جعبه", "پاکت", "ساک دستی", "بطری", "قوطی"],
            ),
            number_attr(
                "structure_count",
                "تعداد طرح‌ها",
                min_value=1,
                max_value=20,
                unit="طرح",
            ),
            boolean_attr("dieline_required", "نیاز به فایل دایکات"),
            text_attr(
                "brand_notes",
                "توضیح برند و نیازها",
                min_length=10,
                max_length=2000,
                required=True,
            ),
        ],
    ),
    product(
        "design_specialized_services",
        "CH-DS-03",
        "خدمات پیش از چاپ و آماده‌سازی فایل",
        "prepress-file-preparation",
        "آماده‌سازی، اصلاح و بررسی فنی فایل‌ها پیش از چاپ.",
        "خدمات پیش از چاپ شامل بررسی فایل، تبدیل پروفایل رنگی و آماده‌سازی نهایی برای تولید است. "
        "کاربرد فایل، قالب مبدأ، تعداد صفحات و پروفایل رنگی را مشخص کنید.",
        ["digital"],
        [
            single_attr(
                "file_purpose",
                "کاربرد فایل",
                [
                    "چاپ افست",
                    "چاپ دیجیتال",
                    "چاپ عریض",
                    "بسته‌بندی",
                    "حکاکی",
                ],
            ),
            single_attr(
                "source_format",
                "قالب فایل مبدأ",
                ["PDF", "AI", "PSD", "CDR", "سایر"],
            ),
            number_attr(
                "page_count",
                "تعداد صفحات",
                min_value=1,
                max_value=500,
                unit="صفحه",
            ),
            single_attr(
                "color_profile",
                "پروفایل رنگی",
                ["CMYK", "RGB", "Grayscale"],
                required=False,
            ),
            text_attr(
                "notes",
                "توضیحات تکمیلی",
                max_length=1000,
            ),
        ],
    ),
]
