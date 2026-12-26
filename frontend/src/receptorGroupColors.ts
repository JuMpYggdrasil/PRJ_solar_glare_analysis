const GOLDEN_ANGLE_DEG = 137.508;
const START_HUE_DEG = 210;

export function receptorGroupName(name: string): string {
  const separator = name.indexOf("_");
  return separator > 0 ? name.slice(0, separator) : name;
}

export function createReceptorGroupColors(names: Iterable<string>): Map<string, string> {
  const groups = [...new Set(Array.from(names, receptorGroupName))].sort();
  return new Map(groups.map((group, index) => [
    group,
    `hsl(${(START_HUE_DEG + index * GOLDEN_ANGLE_DEG) % 360} 62% 34%)`,
  ]));
}

export function receptorGroupColor(
  name: string,
  colors: ReadonlyMap<string, string>,
): string {
  return colors.get(receptorGroupName(name)) ?? "#1d4ed8";
}
