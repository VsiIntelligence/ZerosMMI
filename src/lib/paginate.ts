/**
 * Reads every row of a query that the database returns in pages. A single request is capped by the server (1,000 rows by default), so
 * a very long chat loaded in one request silently lost its NEWEST messages. `page(from, to)` fetches rows `from..to` inclusive.
 */
export async function fetchAllPages<T>(page: (from: number, to: number) => Promise<T[]>, size = 500, maxPages = 400): Promise<T[]> {
  const out: T[] = [];
  for (let i = 0; i < maxPages; i++) {
    const rows = await page(i * size, i * size + size - 1);
    out.push(...rows);
    if (rows.length < size) break;
  }
  return out;
}
