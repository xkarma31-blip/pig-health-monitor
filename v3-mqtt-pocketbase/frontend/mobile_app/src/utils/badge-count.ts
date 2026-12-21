/**
 * Compact numeric nav badge.
 *
 * The underlying alert backlog can be tens of thousands, which overflows the
 * tab bar and pushes labels around. The badge shows a capped value; the exact
 * count stays available in the control's accessibility label.
 */
export function formatBadgeCount(count: number | undefined | null): string {
  if (count == null || !Number.isFinite(count) || count <= 0) return '';
  return count > 99 ? '99+' : String(Math.floor(count));
}
