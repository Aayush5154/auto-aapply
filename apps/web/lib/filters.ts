import type { FilterChip, Filters } from "./types";

function dropMatching<T>(values: T[], predicate: (value: T) => boolean): T[] {
  return values.filter((value) => !predicate(value));
}

/**
 * Mirror of the server's chip rendering, used for manual chip removal.
 * Returns a partial filter patch plus the keys the server should replace.
 */
export function removeChip(
  filters: Filters,
  chip: FilterChip,
): { filters: Partial<Filters>; replaceKeys: string[] } {
  const { key, label } = chip;

  switch (key) {
    case "roles":
      return {
        filters: {
          roles: dropMatching(filters.roles ?? [], (role) => titleOf(role) === label),
        },
        replaceKeys: ["roles"],
      };
    case "role_families":
      return {
        filters: { role_families: [] },
        replaceKeys: ["role_families"],
      };
    case "locations": {
      const target = chip.value ?? label;
      return {
        filters: {
          locations: dropMatching(
            filters.locations ?? [],
            (location) =>
              location.city === target ||
              location.state === target ||
              location.country === target,
          ),
        },
        replaceKeys: ["locations"],
      };
    }
    case "work_modes":
      return {
        filters: {
          work_modes: dropMatching(filters.work_modes ?? [], (mode) => titleOf(mode) === label),
        },
        replaceKeys: ["work_modes"],
      };
    case "job_types":
      return {
        filters: {
          job_types: dropMatching(
            filters.job_types ?? [],
            (type) => type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) === label,
          ),
        },
        replaceKeys: ["job_types"],
      };
    case "graduation_years": {
      const year = Number.parseInt(label.replace(/\D/g, ""), 10);
      return {
        filters: {
          graduation_years: dropMatching(filters.graduation_years ?? [], (value) => value === year),
        },
        replaceKeys: ["graduation_years"],
      };
    }
    case "experience_max_months":
      return { filters: { experience_max_months: null }, replaceKeys: ["experience_max_months"] };
    case "experience_min_months":
      return { filters: { experience_min_months: null }, replaceKeys: ["experience_min_months"] };
    case "requires_stipend":
      return { filters: { requires_stipend: false }, replaceKeys: ["requires_stipend"] };
    case "stipend_min":
      return { filters: { stipend_min: null }, replaceKeys: ["stipend_min"] };
    case "salary_min":
      return {
        filters: { salary_min: null, salary_currency: null },
        replaceKeys: ["salary_min", "salary_currency"],
      };
    case "posted_within_days":
      return { filters: { posted_within_days: null }, replaceKeys: ["posted_within_days"] };
    case "skills_required":
      return {
        filters: {
          skills_required: dropMatching(filters.skills_required ?? [], (skill) => skill === label),
        },
        replaceKeys: ["skills_required"],
      };
    case "skills_preferred":
      return {
        filters: {
          skills_preferred: dropMatching(filters.skills_preferred ?? [], (skill) => skill === label),
        },
        replaceKeys: ["skills_preferred"],
      };
    default:
      return { filters: {}, replaceKeys: [] };
  }
}

function titleOf(value: string): string {
  return value.replace(/\b\w/g, (character) => character.toUpperCase());
}
