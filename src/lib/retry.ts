/** Runs `fn` again after a short wait when it fails, up to `tries` attempts in all. The last error is thrown when every attempt fails. */
export type RetryOptions = {
  tries?: number;
  /** Wait before attempt 2, 3, ...; the last value repeats. Default 400 ms, doubling. */
  delaysMs?: readonly number[];
  sleep?: (ms: number) => Promise<void>;
  /** Return false to stop at once (a failure that another attempt cannot fix). */
  shouldRetry?: (error: unknown, attempt: number) => boolean;
};

export async function withRetries<T>(fn: (attempt: number) => Promise<T>, opts: RetryOptions = {}): Promise<T> {
  const tries = Math.max(1, Math.floor(opts.tries ?? 3));
  const sleep = opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  let last: unknown;
  for (let attempt = 0; attempt < tries; attempt++) {
    try {
      return await fn(attempt);
    } catch (e) {
      last = e;
      if (attempt === tries - 1 || (opts.shouldRetry && !opts.shouldRetry(e, attempt))) break;
      const d = opts.delaysMs;
      await sleep(d?.length ? (d[attempt] ?? d[d.length - 1]!) : 400 * 2 ** attempt);
    }
  }
  throw last;
}
