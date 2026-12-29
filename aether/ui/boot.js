// Do not start planner refreshes, AI tools or shortcuts behind the profile picker.
import { profiles } from "./profiles.js";
import { make, para } from "./kit.js";

try {
  await profiles.enter();
  document.body.dataset.open = "yes";
  await import("./app.js");
} catch {
  const help = make(
    "section",
    "profile-error",
    make("h1", "", "Aether could not start"),
    para(
      "Check access to your local profile folder, then reopen the app. Your saved data has not been reset.",
    ),
  );
  document.body.replaceChildren(help);
}
