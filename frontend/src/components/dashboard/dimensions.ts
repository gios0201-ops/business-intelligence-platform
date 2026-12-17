/**
 * Справочник фильтров берётся из самого ответа Dashboard (`plan_fact`): отдельного endpoint
 * для групп и категорий нет, и заводить его ради выпадающих списков не нужно.
 */

import type { PlanFact } from '../../api/types';

export interface DimensionOption {
  value: string;
  label: string;
}

export interface DimensionOptionGroup {
  label: string;
  options: DimensionOption[];
}

export interface DimensionCatalog {
  groups: DimensionOption[];
  /** Категории выбранной группы; без выбора — все, разложенные по группам. */
  categories: DimensionOptionGroup[];
  /** Группа категории: выбор категории не должен противоречить выбранной группе. */
  groupOfCategory: ReadonlyMap<string, string>;
}

const EMPTY: DimensionCatalog = { groups: [], categories: [], groupOfCategory: new Map() };

export function dimensionCatalog(planFact: PlanFact | null, group: string | null): DimensionCatalog {
  if (!planFact) {
    return EMPTY;
  }
  const groupOfCategory = new Map<string, string>();
  for (const item of planFact.groups) {
    for (const category of item.categories) {
      groupOfCategory.set(category.code, item.code);
    }
  }
  const visible = group === null ? planFact.groups : planFact.groups.filter((item) => item.code === group);
  return {
    groups: planFact.groups.map((item) => ({ value: item.code, label: item.name })),
    categories: visible.map((item) => ({
      label: item.name,
      options: item.categories.map((category) => ({
        value: category.code,
        label: category.name,
      })),
    })),
    groupOfCategory,
  };
}

/** Категория из другой группы при смене группы снимается: противоречивый фильтр — не фильтр. */
export function categoryForGroup(
  catalog: DimensionCatalog,
  group: string | null,
  category: string | null,
): string | null {
  if (category === null || group === null) {
    return category;
  }
  return catalog.groupOfCategory.get(category) === group ? category : null;
}
