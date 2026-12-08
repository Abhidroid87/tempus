// Life areas: each task and goal carries one; it sets the colour, the cover and the chip.
export const AREAS = ["work", "learning", "health", "home", "money", "people", "other"] as const;
export type Area = (typeof AREAS)[number];
export const AREA_LABEL: Record<Area, string> = {
  work: "Work", learning: "Learning", health: "Health", home: "Home", money: "Money", people: "People", other: "Other",
};
export const areaOf = (a?: string | null): Area => (AREAS.includes(a as Area) ? (a as Area) : "other");
export const areaColor = (a?: string | null) => `var(--color-a-${areaOf(a)})`;
