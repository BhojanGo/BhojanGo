// R63: the rule the shared Text uses to say a label was cut (pure: node tests run it).

/** Was this text cut? Its allowed lines hold fewer characters than it has (Android lays out the last line only up to its
 *  ellipsis: FontMetricsUtil gives each line's own span). */
export function wasTruncated(lines: { text: string }[], maxLines: number, full: string | null): boolean {
  if (full == null || lines.length < maxLines) return false;
  return lines.map((l) => l.text).join("").replace(/\s+/g, "").length < full.replace(/\s+/g, "").length;
}
