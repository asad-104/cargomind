/**
 * Request keys for recorded snapshots: the path plus the query sorted by name, then value.
 * The same normalisation as the export script (`request_key` in
 * backend/scripts/export_recorded_demo.py).
 */
export function requestKey(url: string): string {
  const [path = "", query = ""] = url.split("?", 2);
  const pairs = [...new URLSearchParams(query).entries()].sort(([ak, av], [bk, bv]) =>
    ak === bk ? (av < bv ? -1 : av > bv ? 1 : 0) : ak < bk ? -1 : 1,
  );
  return pairs.length ? `${path}?${new URLSearchParams(pairs).toString()}` : path;
}

export function pathOf(url: string): string {
  return url.split("?", 1)[0] ?? url;
}
