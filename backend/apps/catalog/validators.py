"""Validation helpers for catalog metadata and dynamic attribute schemas.

All rules are declarative JSON whitelists. No user-supplied expression, regex,
or code is ever evaluated. URLs stored in the catalog are metadata only and are
never fetched by the backend.
"""

import math
import re
from urllib.parse import urlparse

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

ATTRIBUTE_DATA_TYPES = {
    "text",
    "integer",
    "decimal",
    "single_choice",
    "multi_choice",
    "boolean",
    "dimension",
    "file",
    "color",
}

_CHOICE_TYPES = {"single_choice", "multi_choice"}
_ALLOWED_RULE_KEYS = {
    "text": {"min_length", "max_length"},
    "integer": {"min_value", "max_value"},
    "decimal": {"min_value", "max_value"},
    "single_choice": set(),
    "multi_choice": {"min_items", "max_items"},
    "boolean": set(),
    "dimension": set(),
    "file": {"allowed_extensions", "max_size_bytes"},
    "color": set(),
}

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_EXTENSION_RE = re.compile(r"^[A-Za-z0-9]{1,10}$")
_url_validator = URLValidator(schemes=["http", "https"])


def validate_metadata_url(value: str) -> None:
    """Accept only absolute http(s) metadata URLs.

    The backend never performs an outbound request to this URL.
    """

    if not isinstance(value, str) or not value:
        raise ValidationError(
            "URL must be a non-empty http:// or https:// address."
        )
    if len(value) > 500:
        raise ValidationError("URL cannot exceed 500 characters.")
    if any(
        ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value
    ):
        raise ValidationError("URL must not contain whitespace or control characters.")
    parsed = urlparse(value)
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.netloc
        or not parsed.hostname
    ):
        raise ValidationError("Only absolute http:// or https:// URLs are allowed.")
    if parsed.username is not None or parsed.password is not None:
        raise ValidationError("URLs must not contain embedded credentials.")
    try:
        _url_validator(value)
    except ValidationError as exc:
        raise ValidationError("Enter a valid http:// or https:// URL.") from exc


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _validate_non_negative_int(
    rules: dict, key: str, errors: list[str]
) -> int | None:
    if key not in rules:
        return None
    value = rules[key]
    if not _is_int(value) or value < 0:
        errors.append(f"{key} must be a non-negative integer.")
        return None
    return value


def _validate_schema_rules(data_type: str, rules: dict) -> None:
    errors: list[str] = []
    allowed = _ALLOWED_RULE_KEYS.get(data_type, set())
    for key in rules:
        if key not in allowed:
            errors.append(
                f"Validation rule '{key}' is not supported for data type '{data_type}'."
            )

    if data_type in {"text", "multi_choice"}:
        min_key = "min_length" if data_type == "text" else "min_items"
        max_key = "max_length" if data_type == "text" else "max_items"
        min_value = _validate_non_negative_int(rules, min_key, errors)
        max_value = _validate_non_negative_int(rules, max_key, errors)
        if (
            rules.get(min_key) is not None
            and rules.get(max_key) is not None
            and min_value is not None
            and max_value is not None
            and min_value > max_value
        ):
            errors.append(f"{min_key} cannot be greater than {max_key}.")
        if data_type == "multi_choice" and max_key in rules and not errors:
            # The options length check happens after options validation.
            pass

    if data_type in {"integer", "decimal"}:
        bounds = {}
        for key in ("min_value", "max_value"):
            if key not in rules:
                continue
            value = rules[key]
            valid = _is_int(value) if data_type == "integer" else _is_number(value)
            if not valid:
                errors.append(f"{key} must be a valid number.")
            else:
                bounds[key] = value
        if (
            "min_value" in bounds
            and "max_value" in bounds
            and bounds["min_value"] > bounds["max_value"]
        ):
            errors.append("min_value cannot be greater than max_value.")

    if data_type == "file":
        if "allowed_extensions" in rules:
            extensions = rules["allowed_extensions"]
            if not isinstance(extensions, list) or not extensions:
                errors.append("allowed_extensions must be a non-empty list.")
            else:
                normalized = []
                for extension in extensions:
                    if not isinstance(extension, str) or not _EXTENSION_RE.fullmatch(
                        extension
                    ):
                        errors.append(
                            "Each allowed extension must be 1-10 alphanumeric characters."
                        )
                        break
                    normalized.append(extension.lower())
                if len(normalized) != len(set(normalized)):
                    errors.append("allowed_extensions must not contain duplicates.")
                elif len(normalized) > 20:
                    errors.append("allowed_extensions cannot contain more than 20 items.")
        if "max_size_bytes" in rules:
            value = rules["max_size_bytes"]
            if not _is_int(value) or value <= 0:
                errors.append("max_size_bytes must be a positive integer.")

    if errors:
        raise ValidationError({"validation_rules": errors})


def validate_attribute_schema(
    data_type: str, options, validation_rules
) -> None:
    """Validate the declarative schema of a ProductAttribute definition."""

    errors: dict[str, list[str]] = {}
    if data_type not in ATTRIBUTE_DATA_TYPES:
        errors["data_type"] = ["Unsupported attribute data type."]

    if not isinstance(options, list):
        errors["options"] = ["Options must be a list."]
        options = []
    else:
        if data_type in _CHOICE_TYPES:
            if not options:
                errors.setdefault("options", []).append(
                    "Choice attributes require at least one option."
                )
            if len(options) > 200:
                errors.setdefault("options", []).append(
                    "Choice attributes cannot have more than 200 options."
                )
            seen = set()
            for option in options:
                if (
                    not isinstance(option, str)
                    or not option.strip()
                    or len(option) > 255
                ):
                    errors.setdefault("options", []).append(
                        "Each option must be a non-empty string up to 255 characters."
                    )
                    break
                if option in seen:
                    errors.setdefault("options", []).append(
                        "Options must be unique."
                    )
                    break
                seen.add(option)
        elif options:
            errors.setdefault("options", []).append(
                "Options are only allowed for choice data types."
            )

    if not isinstance(validation_rules, dict):
        errors["validation_rules"] = ["Validation rules must be a JSON object."]
    else:
        try:
            _validate_schema_rules(data_type, validation_rules)
        except ValidationError as exc:
            errors.update(exc.message_dict)
        if (
            data_type == "multi_choice"
            and isinstance(validation_rules.get("max_items"), int)
            and options
            and validation_rules["max_items"] > len(options)
        ):
            errors.setdefault("validation_rules", []).append(
                "max_items cannot exceed the number of options."
            )

    if errors:
        raise ValidationError(errors)


def _fail_value(message: str):
    raise ValidationError({"value": [message]})


def _extension_from_name(name: str) -> str | None:
    if "." not in name:
        return None
    extension = name.rsplit(".", 1)[-1].strip()
    return extension.lower() or None


def validate_attribute_value(
    data_type: str, options, validation_rules, value
) -> None:
    """Validate a preset/default ProductAttributeValue against its schema."""

    rules = validation_rules if isinstance(validation_rules, dict) else {}
    options = options if isinstance(options, list) else []

    if data_type == "text":
        if not isinstance(value, str):
            _fail_value("Value must be a string.")
        rules_min = rules.get("min_length")
        rules_max = rules.get("max_length")
        if rules_min is not None and len(value) < rules_min:
            _fail_value(f"Value must be at least {rules_min} characters.")
        if rules_max is not None and len(value) > rules_max:
            _fail_value(f"Value must be at most {rules_max} characters.")
        return

    if data_type == "integer":
        if not _is_int(value):
            _fail_value("Value must be an integer.")
        if rules.get("min_value") is not None and value < rules["min_value"]:
            _fail_value(f"Value must be at least {rules['min_value']}.")
        if rules.get("max_value") is not None and value > rules["max_value"]:
            _fail_value(f"Value must be at most {rules['max_value']}.")
        return

    if data_type == "decimal":
        if not _is_number(value):
            _fail_value("Value must be a finite number.")
        if rules.get("min_value") is not None and value < rules["min_value"]:
            _fail_value(f"Value must be at least {rules['min_value']}.")
        if rules.get("max_value") is not None and value > rules["max_value"]:
            _fail_value(f"Value must be at most {rules['max_value']}.")
        return

    if data_type == "single_choice":
        if not isinstance(value, str) or value not in options:
            _fail_value("Value must be one of the defined options.")
        return

    if data_type == "multi_choice":
        if not isinstance(value, list):
            _fail_value("Value must be a list of options.")
        if any(not isinstance(item, str) for item in value):
            _fail_value("Every item must be a string option.")
        if len(value) != len(set(value)):
            _fail_value("Values must not contain duplicates.")
        if any(item not in options for item in value):
            _fail_value("Every item must be one of the defined options.")
        if rules.get("min_items") is not None and len(value) < rules["min_items"]:
            _fail_value(f"Value must contain at least {rules['min_items']} items.")
        if rules.get("max_items") is not None and len(value) > rules["max_items"]:
            _fail_value(f"Value must contain at most {rules['max_items']} items.")
        return

    if data_type == "boolean":
        if not isinstance(value, bool):
            _fail_value("Value must be a boolean.")
        return

    if data_type == "dimension":
        if not isinstance(value, dict):
            _fail_value("Value must be an object with dimension fields.")
        allowed_keys = {"length", "width", "height", "unit"}
        unknown = set(value) - allowed_keys
        if unknown:
            _fail_value("Dimension value contains unsupported fields.")
        for required in ("length", "width"):
            if required not in value or not _is_number(value[required]) or value[required] <= 0:
                _fail_value(f"{required} must be a positive number.")
        if "height" in value and (
            not _is_number(value["height"]) or value["height"] <= 0
        ):
            _fail_value("height must be a positive number.")
        if "unit" in value and (
            not isinstance(value["unit"], str)
            or not value["unit"].strip()
            or len(value["unit"]) > 20
        ):
            _fail_value("unit must be a non-empty string up to 20 characters.")
        return

    if data_type == "color":
        if not isinstance(value, str) or not _HEX_COLOR_RE.fullmatch(value):
            _fail_value("Color must be a hex value such as #RRGGBB or #RGB.")
        return

    if data_type == "file":
        if not isinstance(value, dict):
            _fail_value("File metadata must be a JSON object.")
        allowed_keys = {"name", "url", "size_bytes"}
        if set(value) - allowed_keys:
            _fail_value("File metadata contains unsupported fields.")
        name = value.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 255:
            _fail_value("File metadata requires a non-empty name up to 255 characters.")
        if "url" in value:
            if not isinstance(value["url"], str):
                _fail_value("File URL must be a string.")
            try:
                validate_metadata_url(value["url"])
            except ValidationError as exc:
                _fail_value(str(exc.messages[0]))
        if "size_bytes" in value:
            size = value["size_bytes"]
            if not _is_int(size) or size <= 0:
                _fail_value("size_bytes must be a positive integer.")
        extensions = rules.get("allowed_extensions")
        if extensions:
            extension = _extension_from_name(name)
            if extension is None or extension not in {
                item.lower() for item in extensions
            }:
                _fail_value("File extension is not allowed by the attribute schema.")
        max_size = rules.get("max_size_bytes")
        if max_size is not None and "size_bytes" in value and value["size_bytes"] > max_size:
            _fail_value(f"File size cannot exceed {max_size} bytes.")
        return

    _fail_value("Value does not match a supported attribute data type.")
