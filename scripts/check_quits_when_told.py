#!/usr/bin/env python3
"""The backend must be gone soon after Decky tells it to stop, whatever state it is in.

Decky Loader (v3.3.1 and v4.0.0 alike) stops a plugin with SIGTERM and closes its socket
to it. If the plugin's process notices the closed socket first, Decky's read loop there
gets an empty line over and over without ever yielding, and the event loop never reaches
the signal. Decky kills the process after 5 seconds. During an update, when Decky stops a
copy it has only just started, Decky can still be waiting on that socket, and the kill
makes Decky itself spin until it is restarted: 6 of 16 updates did that in testing.

Decky looks at the socket again 2 seconds after losing it, so being gone before that is
what matters. This runs main.py the way Decky's sandboxed_plugin.py does, and stops it:

  * while idle: the clean way, with _unload run;
  * after its socket was closed, so that its event loop is stuck;
  * while a web request is still waiting for an answer.
"""
import os, signal, socket, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEADLINE = 1.8  # seconds; Decky tries the socket again after 2

# Decky's side of the plugin's process, reduced to what decides how it stops.
HOST = r'''
import asyncio, importlib.util, logging, signal, sys, time, types
main_py, sock, tmp, busy = sys.argv[1:5]
stub = types.ModuleType("decky")
for n in ("SETTINGS", "RUNTIME", "LOG"): setattr(stub, f"DECKY_PLUGIN_{n}_DIR", tmp)
stub.DECKY_PLUGIN_DIR = tmp
stub.logger = logging.getLogger("stop-gate"); stub.logger.addHandler(logging.NullHandler())
async def emit(event, *args): pass
stub.emit = emit
sys.modules["decky"] = stub
loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
async def shutdown():
    await plugin._unload()
    print("unloaded", flush=True)
    loop.call_soon_threadsafe(loop.stop)
    sys.exit(0)
for s in (signal.SIGINT, signal.SIGTERM):
    loop.add_signal_handler(s, lambda: asyncio.ensure_future(shutdown()))
spec = importlib.util.spec_from_file_location("_", main_py)
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
plugin = module.Plugin()
async def message(line): return None
async def serve(reader, writer):
    while True:
        line = bytearray()
        try: line.extend(await reader.readuntil())
        except asyncio.IncompleteReadError as err: line.extend(err.partial)
        asyncio.create_task(message(line.decode()))
async def start():
    await asyncio.start_unix_server(serve, path=sock)
    if busy == "1": loop.run_in_executor(None, time.sleep, 8)
    print("ready", flush=True)
loop.create_task(plugin._main()); loop.create_task(start())
try: loop.run_forever()
except SystemExit: pass
finally: loop.close()
'''

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  OK   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {extra}")


def stop(main_py, closed=False, busy=False):
    """(seconds until gone, or None if it had to be killed; what it printed)"""
    with tempfile.TemporaryDirectory(prefix="egv-stop-") as tmp:
        path = os.path.join(tmp, "s")
        p = subprocess.Popen([sys.executable, "-c", HOST, main_py, path, tmp, "1" if busy else "0"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if p.stdout.readline().strip() != "ready":
            p.kill(); return None, "did not start: " + p.communicate()[1][-300:]
        if closed:
            s = socket.socket(socket.AF_UNIX); s.connect(path); s.close()
        time.sleep(0.3)
        t = time.monotonic()
        p.send_signal(signal.SIGTERM)
        try:
            out, _ = p.communicate(timeout=6)
            return time.monotonic() - t, out
        except subprocess.TimeoutExpired:
            p.kill(); return None, p.communicate()[0]


if not hasattr(signal, "SIGALRM"):
    print("skipped: Decky stops plugins another way on Windows"); sys.exit(0)
main_py = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "main.py")
took, out = stop(main_py)
check("idle: quits the clean way", took is not None and took < 0.9 and "unloaded" in out, (took, out))
took, out = stop(main_py, closed=True)
check("stuck on a closed socket: still quits in time", took is not None and took < DEADLINE, (took, out))
took, out = stop(main_py, busy=True)
check("waiting for a web request: still quits in time", took is not None and took < DEADLINE, (took, out))

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
