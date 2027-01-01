import { z } from "zod";
import type { Models } from "./domain";
export type Attribute = Models["PublicAttribute"];
export type Rules = {
  min_value?: number;
  max_value?: number;
  min_length?: number;
  max_length?: number;
  min_items?: number;
  max_items?: number;
};
export function attributes(fields: Attribute[], data: FormData) {
  const result: Record<string, unknown> = Object.create(null);
  for (const a of fields) {
    const key = a.code,
      r = (a.validation_rules || {}) as Rules,
      options = a.options as string[];
    const value = String(data.get(key) ?? "");
    const fail = () => {
      throw Error("مقدار «" + a.label + "» معتبر نیست.");
    };
    if (!value && a.data_type !== "dimension") {
      if (a.is_required) fail();
      continue;
    }
    switch (a.data_type) {
      case "integer":
      case "decimal": {
        const n = Number(value);
        if (
          !/^-?\d+(\.\d+)?$/.test(value) ||
          !Number.isFinite(n) ||
          n < Number(r.min_value ?? -Infinity) ||
          n > Number(r.max_value ?? Infinity) ||
          (a.data_type === "integer" &&
            (!Number.isSafeInteger(n) || value.includes(".")))
        )
          fail();
        result[key] = a.data_type === "integer" ? n : value;
        break;
      }
      case "dimension": {
        const d = Object.fromEntries(
          ["width", "length", "height", "unit"]
            .map((k) => [k, String(data.get(key + "." + k) || "")])
            .filter(([, v]) => v),
        );
        if (!a.is_required && Object.keys(d).length === 1) continue;
        const size = z
          .string()
          .regex(/^\d+(\.\d+)?$/)
          .refine((v) => Number(v) > 0);
        if (
          !z
            .object({
              length: size,
              width: size,
              height: size.optional(),
              unit: z.enum(["mm", "cm", "m"]),
            })
            .safeParse(d).success
        )
          fail();
        result[key] = d;
        break;
      }
      case "single_choice":
        if (!options.includes(value)) fail();
        result[key] = value;
        break;
      case "multi_choice": {
        const values = data.getAll(key).map(String);
        if (
          values.length < (r.min_items ?? 0) ||
          values.length > (r.max_items ?? Infinity) ||
          values.some((v) => !options.includes(v))
        )
          fail();
        result[key] = values;
        break;
      }
      case "boolean":
        if (!["true", "false"].includes(value)) fail();
        result[key] = value === "true";
        break;
      case "color":
        if (!/^#([\da-f]{3}|[\da-f]{6})$/i.test(value)) fail();
        result[key] = value;
        break;
      case "text":
        if (
          value.length < (r.min_length ?? 0) ||
          value.length > (r.max_length ?? Infinity)
        )
          fail();
        result[key] = value;
        break;
      default:
        fail();
    }
  }
  return result;
}
