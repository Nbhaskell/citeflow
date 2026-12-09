// Money arrives as integer cents and is shown without ever becoming a float.

const MINUS = "−"; // a real minus sign, which a screen reader says as "minus"

/** 388000 -> "$3,880.00". */
export function dollars(cents: number): string {
  const absolute = BigInt(Math.abs(cents));
  const whole = (absolute / 100n)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fraction = (absolute % 100n).toString().padStart(2, "0");
  return `${cents < 0 ? MINUS : ""}$${whole}.${fraction}`;
}

/** What a person typed ("3,880", "$3880.5") as cents, or null when it is not an amount. */
export function parseDollars(text: string): number | null {
  const clean = text.trim().replace(/^\$/, "").replace(/,/g, "");
  const match = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(clean);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}
