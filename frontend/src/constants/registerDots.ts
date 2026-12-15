import type { RegisterDotColor } from '../types/register.types';
import { PERFORMANCE_LABELS as L } from './performanceLabels';

/** One class per dot colour. Each colour has exactly ONE meaning (see LEGEND). */
export const DOT_CLASS: Record<RegisterDotColor, string> = {
  green: 'bg-[#22C55E]',
  yellow: 'bg-[#EAB308]',
  red: 'bg-[#EF4444]',
  gray: 'bg-[#CBD5E1]',
  outline: 'border-2 border-[#64748B] bg-transparent',
};

/**
 * Backend colours: green = completed on time or inside the 2-day grace period,
 * red = overdue (past the grace period, checked late or never) or rejected,
 * gray = open / future. `yellow` / `outline` remain styled only for older data.
 */
export const DOT_LEGEND: { color: RegisterDotColor; label: string }[] = [
  { color: 'green', label: 'Completed (on time or within 2-day grace)' },
  { color: 'red', label: 'Overdue / Rejected' },
  { color: 'gray', label: 'Open / Future' },
];
