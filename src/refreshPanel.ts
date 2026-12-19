// Decky remembers the plugin OBJECT whose Quick Access panel is open, and doesn't
// look it up again when that plugin updates. The Update button is in our panel, so
// every update left the old version's panel up, still offering the update that had
// just been installed. The new version puts its own panel there when it starts.
//
// deckyState is Decky's own, not a plugin API, so anything unexpected means leaving
// the panel as it is: going back to Decky's list and in again also shows the new one.

interface DeckyPlugin {
  name?: string;
  content?: unknown;
}

interface DeckyState {
  publicState(): { plugins: DeckyPlugin[]; activePlugin: DeckyPlugin | null };
  setActivePlugin(name: string): void;
}

const RETRY_MS = 250;
const MAX_TRIES = 20;

// `content` is this version's panel element, which tells its entry in Decky's list
// from an older version's. Returns the cleanup: Decky can load a new version twice
// in a row, and only the one that stays may touch the panel.
export function replaceOpenPanel(name: string, content: unknown): () => void {
  let tries = 0;
  let timer: ReturnType<typeof setTimeout>;
  const look = () => {
    try {
      const state = (window as unknown as { DeckyPluginLoader: { deckyState: DeckyState } })
        .DeckyPluginLoader.deckyState;
      const { plugins, activePlugin } = state.publicState();
      // Decky lists a plugin only once its definePlugin function has returned.
      if (!plugins.some((p) => p.content === content)) {
        if (++tries < MAX_TRIES) timer = setTimeout(look, RETRY_MS);
        return;
      }
      if (activePlugin?.name === name && activePlugin.content !== content) {
        state.setActivePlugin(name);
      }
    } catch {
      /* not a Decky this knows */
    }
  };
  timer = setTimeout(look, 0);
  return () => clearTimeout(timer);
}
