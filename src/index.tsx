import { definePlugin } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { FaStore } from "react-icons/fa";
import { patchLibraryApp, unpatchLibraryApp } from "./patchLibraryApp";
import { QuickAccessSettings } from "./components/QuickAccessSettings";
import { stopHomeCard, retryHomeCard } from "./homeCard";
import { applyHomePickSettings } from "./homePick";
import { followSettings } from "./hooks/useAppData";
import { stopTranslations } from "./i18n";
import { replaceOpenPanel } from "./refreshPanel";

export default definePlugin(() => {
  console.log("[EnhancedGV] initializing");

  // Register the library app-page patch. This is the plugin's core function.
  const routePatch = patchLibraryApp();

  // The home screen suggestion: does nothing while the user has it turned off.
  const unfollow = followSettings((s) => {
    applyHomePickSettings(s);
    retryHomeCard();
  });

  // Quick Access panel = section toggles + cache controls.
  const content = <QuickAccessSettings />;
  const stopReplacing = replaceOpenPanel("EnhancedGV", content);

  return {
    name: "EnhancedGV",
    // Optional chaining: Steam's Vite-built beta UI drops most of the class maps
    // @decky/ui reads, and a missing map must not stop the plugin loading.
    titleView: <div className={staticClasses?.Title}>EnhancedGV</div>,
    content,
    icon: <FaStore />,
    onDismount() {
      console.log("[EnhancedGV] unloading");
      stopReplacing();
      unfollow();
      stopHomeCard();
      stopTranslations();
      unpatchLibraryApp(routePatch);
    },
  };
});
