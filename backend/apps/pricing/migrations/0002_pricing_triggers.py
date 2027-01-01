"""PostgreSQL-only integrity triggers for pricing.

The owner did not authorize activating `btree_gist` or another extension, so
published-window and tier-overlap safety is implemented with trigger queries
instead of exclusion constraints. See the Sprint 3 report for the residual
limitation (application services still validate under locks).
"""

from django.db import migrations


FORWARD_SQL = [
    # Immutable service-code identity.
    """
    CREATE OR REPLACE FUNCTION pricing_servicecode_code_immutable()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF NEW.code IS DISTINCT FROM OLD.code THEN
            RAISE EXCEPTION 'Pricing service-code codes are immutable';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_servicecode_code_guard_trg
    BEFORE UPDATE ON pricing_pricingservicecode
    FOR EACH ROW EXECUTE FUNCTION pricing_servicecode_code_immutable();
    """,
    # Stable rule identity and target scope.
    """
    CREATE OR REPLACE FUNCTION pricing_rule_identity_immutable()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF (to_jsonb(OLD) - 'description' - 'updated_at')
           IS DISTINCT FROM
           (to_jsonb(NEW) - 'description' - 'updated_at') THEN
            RAISE EXCEPTION 'Pricing rule code, name and target identity are immutable';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_rule_identity_guard_trg
    BEFORE UPDATE ON pricing_pricingrule
    FOR EACH ROW EXECUTE FUNCTION pricing_rule_identity_immutable();
    """,
    # Version lifecycle and content immutability.
    """
    CREATE OR REPLACE FUNCTION pricing_ruleversion_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            IF OLD.status IN ('published', 'retired') THEN
                RAISE EXCEPTION 'Published or retired pricing rule versions cannot be deleted';
            END IF;
            RETURN OLD;
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status = 'retired' THEN
                RAISE EXCEPTION 'A pricing rule version cannot be created as retired';
            END IF;
            RETURN NEW;
        END IF;

        IF OLD.status = 'retired' THEN
            RAISE EXCEPTION 'Retired pricing rule versions are immutable';
        END IF;

        IF OLD.status = 'published' THEN
            IF NEW.status IS DISTINCT FROM 'retired' THEN
                RAISE EXCEPTION 'Published pricing rule versions are immutable except retirement';
            END IF;
            IF (to_jsonb(OLD) - 'status' - 'retired_at' - 'retired_by_id' - 'updated_at')
               IS DISTINCT FROM
               (to_jsonb(NEW) - 'status' - 'retired_at' - 'retired_by_id' - 'updated_at') THEN
                RAISE EXCEPTION 'Retiring a pricing rule version cannot change its content';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.status NOT IN ('draft', 'published') THEN
            RAISE EXCEPTION 'Draft pricing rule versions can only remain draft or be published';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_ruleversion_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricingruleversion
    FOR EACH ROW EXECUTE FUNCTION pricing_ruleversion_guard();
    """,
    # Published-window overlap for the same target and customer group.
    """
    CREATE OR REPLACE FUNCTION pricing_ruleversion_overlap_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        target_product uuid;
        target_service uuid;
        target_group uuid;
    BEGIN
        IF NEW.status <> 'published' THEN
            RETURN NEW;
        END IF;

        SELECT r.product_id, r.service_code_id, r.customer_group_id
          INTO target_product, target_service, target_group
          FROM pricing_pricingrule r
         WHERE r.id = NEW.rule_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A pricing rule version must reference an existing rule';
        END IF;

        IF EXISTS (
            SELECT 1
              FROM pricing_pricingruleversion v
              JOIN pricing_pricingrule r ON r.id = v.rule_id
             WHERE v.status = 'published'
               AND v.id <> NEW.id
               AND r.product_id IS NOT DISTINCT FROM target_product
               AND r.service_code_id IS NOT DISTINCT FROM target_service
               AND r.customer_group_id IS NOT DISTINCT FROM target_group
               AND v.effective_from
                   < COALESCE(NEW.effective_to, 'infinity'::timestamptz)
               AND COALESCE(v.effective_to, 'infinity'::timestamptz)
                   > NEW.effective_from
        ) THEN
            RAISE EXCEPTION 'Published pricing windows must not overlap for the same target and customer group';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_ruleversion_overlap_guard_trg
    BEFORE INSERT OR UPDATE ON pricing_pricingruleversion
    FOR EACH ROW EXECUTE FUNCTION pricing_ruleversion_overlap_guard();
    """,
    # Version-owned child immutability and same-version references.
    """
    CREATE OR REPLACE FUNCTION pricing_version_child_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        owner_status text;
        old_owner_status text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            SELECT v.status INTO owner_status
              FROM pricing_pricingruleversion v
             WHERE v.id = OLD.version_id;
            IF owner_status IS NOT NULL AND owner_status <> 'draft' THEN
                RAISE EXCEPTION 'Children of published or retired pricing versions are immutable';
            END IF;
            RETURN OLD;
        END IF;

        IF TG_OP = 'UPDATE' AND NEW.version_id IS DISTINCT FROM OLD.version_id THEN
            RAISE EXCEPTION 'Pricing version children cannot move between versions';
        END IF;

        SELECT v.status INTO owner_status
          FROM pricing_pricingruleversion v
         WHERE v.id = NEW.version_id;
        IF owner_status IS NULL OR owner_status <> 'draft' THEN
            RAISE EXCEPTION 'Pricing version children can only be written while the version is draft';
        END IF;

        IF TG_OP = 'UPDATE' THEN
            SELECT v.status INTO old_owner_status
              FROM pricing_pricingruleversion v
             WHERE v.id = OLD.version_id;
            IF old_owner_status IS DISTINCT FROM 'draft' THEN
                RAISE EXCEPTION 'Children of published or retired pricing versions are immutable';
            END IF;
        END IF;

        IF TG_TABLE_NAME = 'pricing_pricingcomponent' THEN
            IF NEW.formula_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                  FROM pricing_pricingformula f
                 WHERE f.id = NEW.formula_id
                   AND f.version_id = NEW.version_id
            ) THEN
                RAISE EXCEPTION 'A component formula must belong to its pricing rule version';
            END IF;
        ELSIF TG_TABLE_NAME = 'pricing_pricingcondition' THEN
            IF NEW.component_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                  FROM pricing_pricingcomponent c
                 WHERE c.id = NEW.component_id
                   AND c.version_id = NEW.version_id
            ) THEN
                RAISE EXCEPTION 'A condition component target must belong to its pricing rule version';
            END IF;
            IF NEW.discount_rule_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                  FROM pricing_discountrule d
                 WHERE d.id = NEW.discount_rule_id
                   AND d.version_id = NEW.version_id
            ) THEN
                RAISE EXCEPTION 'A condition discount target must belong to its pricing rule version';
            END IF;
            IF NEW.surcharge_rule_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                  FROM pricing_surchargerule s
                 WHERE s.id = NEW.surcharge_rule_id
                   AND s.version_id = NEW.version_id
            ) THEN
                RAISE EXCEPTION 'A condition surcharge target must belong to its pricing rule version';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_formula_child_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricingformula
    FOR EACH ROW EXECUTE FUNCTION pricing_version_child_guard();
    """,
    """
    CREATE TRIGGER pricing_component_child_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricingcomponent
    FOR EACH ROW EXECUTE FUNCTION pricing_version_child_guard();
    """,
    """
    CREATE TRIGGER pricing_condition_child_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricingcondition
    FOR EACH ROW EXECUTE FUNCTION pricing_version_child_guard();
    """,
    """
    CREATE TRIGGER pricing_discount_child_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_discountrule
    FOR EACH ROW EXECUTE FUNCTION pricing_version_child_guard();
    """,
    """
    CREATE TRIGGER pricing_surcharge_child_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_surchargerule
    FOR EACH ROW EXECUTE FUNCTION pricing_version_child_guard();
    """,
    # Tier ownership, same-version formula and non-overlapping ranges.
    """
    CREATE OR REPLACE FUNCTION pricing_tier_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        owner_status text;
        old_owner_status text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            SELECT v.status INTO owner_status
              FROM pricing_pricingcomponent c
              JOIN pricing_pricingruleversion v ON v.id = c.version_id
             WHERE c.id = OLD.component_id;
            IF owner_status IS NOT NULL AND owner_status <> 'draft' THEN
                RAISE EXCEPTION 'Tiers of published or retired components are immutable';
            END IF;
            RETURN OLD;
        END IF;

        IF TG_OP = 'UPDATE' AND NEW.component_id IS DISTINCT FROM OLD.component_id THEN
            RAISE EXCEPTION 'Pricing tiers cannot move between components';
        END IF;

        SELECT v.status INTO owner_status
          FROM pricing_pricingcomponent c
          JOIN pricing_pricingruleversion v ON v.id = c.version_id
         WHERE c.id = NEW.component_id;
        IF owner_status IS NULL OR owner_status <> 'draft' THEN
            RAISE EXCEPTION 'Pricing tiers can only be written while the version is draft';
        END IF;

        IF TG_OP = 'UPDATE' THEN
            SELECT v.status INTO old_owner_status
              FROM pricing_pricingcomponent c
              JOIN pricing_pricingruleversion v ON v.id = c.version_id
             WHERE c.id = OLD.component_id;
            IF old_owner_status IS DISTINCT FROM 'draft' THEN
                RAISE EXCEPTION 'Tiers of published or retired components are immutable';
            END IF;
        END IF;

        IF NEW.formula_id IS NOT NULL AND NOT EXISTS (
            SELECT 1
              FROM pricing_pricingformula f
              JOIN pricing_pricingcomponent c ON c.version_id = f.version_id
             WHERE f.id = NEW.formula_id
               AND c.id = NEW.component_id
        ) THEN
            RAISE EXCEPTION 'A tier formula must belong to the component version';
        END IF;

        IF EXISTS (
            SELECT 1
              FROM pricing_pricingtier t
             WHERE t.component_id = NEW.component_id
               AND t.id <> NEW.id
               AND t.min_quantity < COALESCE(NEW.max_quantity, 2147483648)
               AND COALESCE(t.max_quantity, 2147483648) > NEW.min_quantity
        ) THEN
            RAISE EXCEPTION 'Pricing tier ranges must not overlap within a component';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_tier_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricingtier
    FOR EACH ROW EXECUTE FUNCTION pricing_tier_guard();
    """,
    # Quote header: lifecycle-only updates and no deletion.
    """
    CREATE OR REPLACE FUNCTION pricing_pricequote_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Price quotes cannot be deleted';
        END IF;

        IF OLD.status <> 'issued' THEN
            IF (to_jsonb(OLD) - 'updated_at')
               IS DISTINCT FROM
               (to_jsonb(NEW) - 'updated_at') THEN
                RAISE EXCEPTION 'Finalized price quotes are immutable';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.status NOT IN ('issued', 'accepted', 'cancelled', 'superseded') THEN
            RAISE EXCEPTION 'Invalid price quote status transition';
        END IF;

        IF (to_jsonb(OLD)
                - 'status' - 'accepted_by_id' - 'accepted_at'
                - 'cancelled_by_id' - 'cancelled_at'
                - 'cancellation_reason' - 'updated_at')
           IS DISTINCT FROM
           (to_jsonb(NEW)
                - 'status' - 'accepted_by_id' - 'accepted_at'
                - 'cancelled_by_id' - 'cancelled_at'
                - 'cancellation_reason' - 'updated_at') THEN
            RAISE EXCEPTION 'Price quote content, customer, validity and snapshot are immutable';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_pricequote_guard_trg
    BEFORE UPDATE OR DELETE ON pricing_pricequote
    FOR EACH ROW EXECUTE FUNCTION pricing_pricequote_guard();
    """,
    # Quote items and applied rule references are append-only.
    """
    CREATE OR REPLACE FUNCTION pricing_quoteitem_immutable()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Price quote items are immutable';
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_quoteitem_guard_trg
    BEFORE UPDATE OR DELETE ON pricing_pricequoteitem
    FOR EACH ROW EXECUTE FUNCTION pricing_quoteitem_immutable();
    """,
    """
    CREATE OR REPLACE FUNCTION pricing_quoteitem_ruleversion_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF NOT EXISTS (
                SELECT 1
                  FROM pricing_pricingruleversion v
                 WHERE v.id = NEW.rule_version_id
                   AND v.status = 'published'
            ) THEN
                RAISE EXCEPTION 'Applied pricing rule versions must be published';
            END IF;
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Applied pricing rule references are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_quoteitem_ruleversion_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_pricequoteitemruleversion
    FOR EACH ROW EXECUTE FUNCTION pricing_quoteitem_ruleversion_guard();
    """,
    # Adjustments are append-only and item targets must share the quote.
    """
    CREATE OR REPLACE FUNCTION pricing_priceadjustment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF NEW.item_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                  FROM pricing_pricequoteitem i
                 WHERE i.id = NEW.item_id
                   AND i.quote_id = NEW.quote_id
            ) THEN
                RAISE EXCEPTION 'An adjustment item must belong to the same quote';
            END IF;
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Price adjustments are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_priceadjustment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON pricing_priceadjustment
    FOR EACH ROW EXECUTE FUNCTION pricing_priceadjustment_guard();
    """,
    # Idempotency records are append-only.
    """
    CREATE OR REPLACE FUNCTION pricing_idempotency_append_only()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Pricing idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER pricing_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON pricing_pricingidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION pricing_idempotency_append_only();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS pricing_servicecode_code_guard_trg ON pricing_pricingservicecode;",
    "DROP TRIGGER IF EXISTS pricing_rule_identity_guard_trg ON pricing_pricingrule;",
    "DROP TRIGGER IF EXISTS pricing_ruleversion_guard_trg ON pricing_pricingruleversion;",
    "DROP TRIGGER IF EXISTS pricing_ruleversion_overlap_guard_trg ON pricing_pricingruleversion;",
    "DROP TRIGGER IF EXISTS pricing_formula_child_guard_trg ON pricing_pricingformula;",
    "DROP TRIGGER IF EXISTS pricing_component_child_guard_trg ON pricing_pricingcomponent;",
    "DROP TRIGGER IF EXISTS pricing_condition_child_guard_trg ON pricing_pricingcondition;",
    "DROP TRIGGER IF EXISTS pricing_discount_child_guard_trg ON pricing_discountrule;",
    "DROP TRIGGER IF EXISTS pricing_surcharge_child_guard_trg ON pricing_surchargerule;",
    "DROP TRIGGER IF EXISTS pricing_tier_guard_trg ON pricing_pricingtier;",
    "DROP TRIGGER IF EXISTS pricing_pricequote_guard_trg ON pricing_pricequote;",
    "DROP TRIGGER IF EXISTS pricing_quoteitem_guard_trg ON pricing_pricequoteitem;",
    "DROP TRIGGER IF EXISTS pricing_quoteitem_ruleversion_guard_trg ON pricing_pricequoteitemruleversion;",
    "DROP TRIGGER IF EXISTS pricing_priceadjustment_guard_trg ON pricing_priceadjustment;",
    "DROP TRIGGER IF EXISTS pricing_idempotency_guard_trg ON pricing_pricingidempotencyrecord;",
    "DROP FUNCTION IF EXISTS pricing_servicecode_code_immutable();",
    "DROP FUNCTION IF EXISTS pricing_rule_identity_immutable();",
    "DROP FUNCTION IF EXISTS pricing_ruleversion_guard();",
    "DROP FUNCTION IF EXISTS pricing_ruleversion_overlap_guard();",
    "DROP FUNCTION IF EXISTS pricing_version_child_guard();",
    "DROP FUNCTION IF EXISTS pricing_tier_guard();",
    "DROP FUNCTION IF EXISTS pricing_pricequote_guard();",
    "DROP FUNCTION IF EXISTS pricing_quoteitem_immutable();",
    "DROP FUNCTION IF EXISTS pricing_quoteitem_ruleversion_guard();",
    "DROP FUNCTION IF EXISTS pricing_priceadjustment_guard();",
    "DROP FUNCTION IF EXISTS pricing_idempotency_append_only();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
