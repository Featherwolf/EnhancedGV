import { definePlugin } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { FaStore } from "react-icons/fa";
import { patchLibraryApp, unpatchLibraryApp } from "./patchLibraryApp";
import { QuickAccessSettings } from "./components/QuickAccessSettings";
import { stopHomeCard, retryHomeCard } from "./homeCard";
import { applyHomePickSettings } from "./homePick";
import { followSettings } from "./hooks/useAppData";

export default definePlugin(() => {
  console.log("[EnhancedGV] initializing");

  // Register the library app-page patch. This is the plugin's core function.
  const routePatch = patchLibraryApp();

  // The home screen suggestion: does nothing until the user turns it on.
  const unfollow = followSettings((s) => {
    applyHomePickSettings(s);
    retryHomeCard();
  });

  return {
    name: "EnhancedGV",
    // Optional chaining: Steam's Vite-built beta UI drops most of the class maps
    // @decky/ui reads, and a missing map must not stop the plugin loading.
    titleView: <div className={staticClasses?.Title}>EnhancedGV</div>,
    // Quick Access panel = section toggles + cache controls.
    content: <QuickAccessSettings />,
    icon: <FaStore />,
    onDismount() {
      console.log("[EnhancedGV] unloading");
      unfollow();
      stopHomeCard();
      unpatchLibraryApp(routePatch);
    },
  };
});
