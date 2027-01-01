/** Small pure helpers for how a chat reads. */

/** How the assistant's menu choices are written into a message (ADR-088). */
const OPTION_MARK = '▫️ ';

/** Splits a menu message into its words and the choices the customer was given. */
export function splitOptions(body: string): { text: string; options: string[] } {
  const lines = body.split('\n');
  let first = lines.length;
  while (first > 0 && lines[first - 1].startsWith(OPTION_MARK)) first--;
  return {
    text: lines.slice(0, first).join('\n'),
    options: lines.slice(first).map((line) => line.slice(OPTION_MARK.length)),
  };
}

export interface TextSegment {
  text: string;
  style: 'plain' | 'bold' | 'italic' | 'strike';
}

// WhatsApp's own markers: *bold*, _italic_, ~strike~. A marker inside a word
// (an email address, a product code) is just a character.
const MARKED = /(?<![\w*_~])([*_~])(?!\s)([^\n]+?)(?<!\s)\1(?![\w*_~])/g;
const STYLES = { '*': 'bold', _: 'italic', '~': 'strike' } as const;

export function formatSegments(body: string): TextSegment[] {
  const segments: TextSegment[] = [];
  let end = 0;
  for (const match of body.matchAll(MARKED)) {
    if (match.index > end) segments.push({ text: body.slice(end, match.index), style: 'plain' });
    segments.push({ text: match[2], style: STYLES[match[1] as keyof typeof STYLES] });
    end = match.index + match[0].length;
  }
  if (end < body.length) segments.push({ text: body.slice(end), style: 'plain' });
  return segments;
}

/** Whole calendar days from `value` to `now`, in the viewer's time zone. */
function daysAgo(value: string, now: Date): number {
  const date = new Date(value);
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  return Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000);
}

/** The line between two days of a chat. */
export function dayLabel(value: string, now = new Date()): string {
  const days = daysAgo(value, now);
  if (days <= 0) return 'Today';
  if (days === 1) return 'Yesterday';
  return new Date(value).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

/** The time beside a chat in the list: a clock today, a date once older. */
export function listTime(value: string, now = new Date()): string {
  const days = daysAgo(value, now);
  if (days <= 0) {
    return new Date(value).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
  }
  if (days === 1) return 'Yesterday';
  return new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

/** Up to two letters for the avatar; empty for a number with no name. */
export function initials(name: string | null | undefined): string {
  return (name ?? '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join('');
}
