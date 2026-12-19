export function countAxisScale(maximum: number): {
  maximum: number;
  ticks: number[];
} {
  const rawMaximum = Math.max(1, maximum);
  const rawStep = rawMaximum / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const normalized = rawStep / magnitude;
  const multiplier = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  const step = Math.max(1, Math.ceil(multiplier * magnitude));
  const axisMaximum = step * 4;
  return {
    maximum: axisMaximum,
    ticks: [axisMaximum, step * 3, step * 2, step, 0],
  };
}
