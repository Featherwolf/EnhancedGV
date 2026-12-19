// A Decky callable against a dead or stale Python backend can hang FOREVER, neither
// resolving nor rejecting: seen on a device as a panel stuck on "loading". Racing a
// timeout turns that silence into an error that says what is wrong.

// Just above the backend's own 40 s cap on get_all, so this fires only when
// the backend really isn't answering. At 25 s it fired on a merely slow
// network too, threw away sections that had already arrived, and blamed a
// dead backend.
const CALL_TIMEOUT_MS = 45_000;

export function withTimeout<T>(p: Promise<T>, what: string, ms = CALL_TIMEOUT_MS): Promise<T> {
  let timer: ReturnType<typeof setTimeout>;
  return Promise.race([
    p.finally(() => clearTimeout(timer)),
    new Promise<T>((_, reject) => {
      timer = setTimeout(
        () =>
          reject(
            new Error(`${what} timed out after ${ms / 1000}s — plugin backend not responding (Decky may have failed to start it; try a full Steam restart or reinstall)`)
          ),
        ms
      );
    }),
  ]);
}
