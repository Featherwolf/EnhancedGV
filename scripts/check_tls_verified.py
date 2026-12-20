#!/usr/bin/env python3
"""Every HTTPS request must verify certificates, with no unverified fallback.

Until 0.21.2, main.py kept two ways around certificate checks: a last-resort
unverified context when Python's default one could not be built, and an
unverified retry in the trailer byte-probe diagnostic. Neither carried
credentials, but an attacker who can make the certificate check fail is exactly
the one who then chooses the store HTML, the panel's URLs and the updater's
release data. Plugin audits flag such code (DeckyHub shows Decky Extended
Plugins' finding as "Skips HTTPS checks"), and they read comments too.

This gate checks, offline:

  * no shipped source file creates an unverified context, sets verify_mode to
    CERT_NONE, turns check_hostname off, or passes verify=False /
    rejectUnauthorized: false (comments included, as the audits read them);
  * the context main.py builds verifies certificates and host names;
  * with no CA bundle on disk and Python's default context failing to build,
    main.py still gets a context that verifies (and so fails closed).
"""
import importlib.util, logging, os, re, ssl, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DISABLED_TLS = re.compile(
    r"_create_unverified_context|verify_mode\s*=\s*ssl\.CERT_NONE|check_hostname\s*=\s*False"
    r"|verify\s*=\s*False|rejectUnauthorized\s*:\s*false",
    re.IGNORECASE,
)

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  OK   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {extra}")

# What the release zip ships, plus the frontend source its bundle is built from.
shipped = ["main.py", "decky.pyi", "plugin.json", "package.json", "README.md", "CHANGELOG.md"]
for base, _, files in os.walk(os.path.join(ROOT, "src")):
    shipped += [os.path.relpath(os.path.join(base, f), ROOT) for f in files if f.endswith((".ts", ".tsx"))]
hits = []
for rel in shipped:
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if DISABLED_TLS.search(line):
                hits.append(f"{rel}:{n}: {line.strip()[:100]}")
check(f"no code that disables TLS verification in {len(shipped)} shipped files", not hits,
      "\n         " + "\n         ".join(hits))

TMP = tempfile.mkdtemp(prefix="egv-tls-")
stub = types.ModuleType("decky")
for name in ("DECKY_PLUGIN_SETTINGS_DIR", "DECKY_PLUGIN_RUNTIME_DIR", "DECKY_PLUGIN_LOG_DIR", "DECKY_PLUGIN_DIR"):
    setattr(stub, name, TMP)
stub.logger = logging.getLogger("decky-tls-gate")
stub.logger.addHandler(logging.NullHandler())
async def _emit(event, *args):
    return None
stub.emit = _emit
sys.modules["decky"] = stub
spec = importlib.util.spec_from_file_location("egv_main", os.path.join(ROOT, "main.py"))
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

def verifies(ctx):
    return ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname

check("main.py's context verifies certificates and host names", verifies(main._SSL_CTX))

real_exists, real_default = os.path.exists, ssl.create_default_context
def broken_default(*a, **k):
    raise ssl.SSLError("no default context on this device")
os.path.exists, ssl.create_default_context = (lambda p: False), broken_default
try:
    ctx = main._build_ssl_context()
finally:
    os.path.exists, ssl.create_default_context = real_exists, real_default
check("no CA bundle and no default context: still a verifying context", verifies(ctx),
      f"(verify_mode={ctx.verify_mode!r}, check_hostname={ctx.check_hostname})")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
