"""Local application boundary. Network permission is checked before each submission."""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from pathlib import Path

from . import (
    RELEASE_STAGE,
    __version__,
    chat_limits,
    generation,
    image_options,
    library_health,
    models,
)
from .appearance import DEFAULTS, THEME_DEFAULTS, AppearanceStore, portable_theme
from .chat_history import ChatHistory
from .committee import Committee
from .credential_store import CredentialStore, KeyNotSaved, KeySettings
from .edition import FULL
from .groups import ModelGroups
from .image_inputs import ImageInputs
from .inbox import SERVICES, Inbox
from .instructions import Instructions
from .jobs import Jobs
from .menu import MenuStore
from .paper import PaperJournal
from .privacy import CloudReviews, earlier_messages, key_value
from .project_transfer import ProjectTransfers
from .projects import Projects
from .studio_presets import StudioPresets
from .updater import Updater, open_uninstaller
from .validation import field, flag
from .vault import Vault


class Workspace:
    """A single session. Model files, saved preferences and planner entries are local."""

    def __init__(
        self,
        root: Path,
        *,
        isolated=False,
        offline=False,
        data_root: Path | None = None,
        profile_store=None,
    ):
        self.data_root = data_root
        self.profile_store = profile_store
        self.profile_id = profile_store.uid if profile_store else "default"
        self.profile_label = profile_store.label if profile_store else "Standard"
        if profile_store is not None:
            data_root = profile_store
        # Updates belong to the device, not to the open profile.
        self.updater = Updater(self.data_root)
        self.appearance = AppearanceStore(data_root)
        self.menu = MenuStore(data_root)
        self.vault = Vault()
        self.paper = PaperJournal(data_root)
        self.instructions = Instructions(data_root)
        self.projects = Projects(root=profile_store)
        self.studio_presets = StudioPresets(profile_store)
        if FULL:
            from .planner import Planner

            self.planner = Planner(data_root)
        self.hub = models.ModelHub(root)
        self.image_inputs = ImageInputs()
        self.committee = Committee(self.hub)
        self.isolated = isolated
        self.locked = isolated or offline
        self.cloud = self.downloads = self.inbox_enabled = self.markets = False
        self.keys = {}
        self.reviews = CloudReviews()
        self.credentials = CredentialStore()
        # One choice for the device, not for a profile. Another window can change
        # it, so read it again at each use.
        self.key_settings = KeySettings(self.data_root)
        self._key_revision = Counter()
        self._credential_busy = False
        self._credential_epoch = 0
        self._cloud_epoch = 0
        self.providers = {
            "diffusion": {
                "id": "diffusion",
                "name": "On-device image",
                "local": True,
                "modes": {"image": []},
                "voices": [],
            }
        }
        self.providers.update({p["id"]: p for p in generation.providers()})
        self.groups = ModelGroups(data_root, self.providers)
        self.history = ChatHistory(profile_store, self.providers)
        self._defaults = {
            uid: p["modes"]["chat"].copy()
            for uid, p in self.providers.items()
            if not p["local"] and "chat" in p["modes"]
        }
        self._refresh_effort()
        self.lock = threading.RLock()
        self.project_transfers = ProjectTransfers(
            self.lock, self.projects, self.history, self.providers
        )
        self.jobs = Jobs(self.lock)
        self.inbox = Inbox(self.jobs)
        self.events = deque(maxlen=50)
        self.closed = False
        self._audit("Aether", "Started with external access off")

    def _refresh_effort(self):
        for uid in self._defaults:
            p = self.providers[uid]
            p["effort"] = {
                model: generation.effort_levels(uid, model) for model in p["modes"]["chat"]
            }

    def _reset_models(self, uid):
        if uid in self._defaults:
            self.providers[uid]["modes"]["chat"] = self._defaults[uid].copy()
        self._refresh_effort()

    def _models(self, action, p):
        uid = field(p, "provider")
        if not self.cloud or uid not in self._defaults or uid not in self.keys:
            raise ValueError("Connect a cloud API key first.")
        provider = self.providers[uid]
        if action == "cloud-model-add":
            model = field(p, "model", 128)
            generation.validate_chat_model(uid, model)
            options = provider["modes"]["chat"]
            if model not in options:
                if len(options) >= 600:
                    raise ValueError("The model list is full. Reset the list before adding more.")
                options.append(model)
            self._refresh_effort()
            return self._state()
        if action == "cloud-model-reset":
            self._reset_models(uid)
            return self._state()
        if p.get("confirm") != uid:
            raise ValueError("Confirm the provider lookup first.")
        label = self.reviews.require("provider-models", "models")
        key = self.keys[uid]

        def lookup(report, cancelled):
            report(0, "Checking available chat models…")
            names = generation.cloud_models(uid, key, cancelled)
            with self.lock:
                if cancelled() or self.closed or not self.cloud or self.keys.get(uid) != key:
                    raise ValueError("Permission changed. Refresh the list again.")
                provider["modes"]["chat"] = list(
                    dict.fromkeys([*provider["modes"]["chat"], *names])
                )[:600]
                self._refresh_effort()
            return {"found": len(names)}

        ticket = self.jobs.submit("models", "cloud", lookup, feature=label, provider=uid)
        self._audit(provider["name"], "Chat model list requested")
        return {"id": ticket}

    def _audit(self, where, event):
        self.events.appendleft({"time": time.strftime("%H:%M:%S"), "where": where, "event": event})

    def _state(self):
        keep = self.key_settings.choice()
        return {
            "version": __version__,
            "releaseStage": RELEASE_STAGE,
            "full": FULL,
            "isolated": self.isolated,
            "locked": self.locked,
            "cloud": self.cloud,
            "downloads": self.downloads,
            "inbox": self.inbox_enabled,
            "markets": self.markets,
            "keys": list(self.keys),
            "features": self.reviews.features(),
            "credentialStore": "" if self.isolated else self.credentials.name,
            "keepKeys": keep is True,
            "keepKeysUnreadable": keep is None,
            "cloudHosts": generation.CLOUD_HOSTS.copy(),
            "providers": list(self.providers.values()),
            "running": self.hub.running(),
            "events": list(self.events),
        }

    def _policy(self, p):
        if not p or set(p).difference({"cloud", "downloads", "inbox", "markets"}):
            raise ValueError("Choose a network permission.")
        cloud = flag(p, "cloud") if "cloud" in p else self.cloud
        downloads = flag(p, "downloads") if "downloads" in p else self.downloads
        inbox = flag(p, "inbox") if "inbox" in p else self.inbox_enabled
        markets = flag(p, "markets") if "markets" in p else self.markets
        if self.locked and (cloud or downloads or inbox or markets):
            raise ValueError("External access is locked for this launch.")
        if not cloud:
            self._credential_epoch += 1
            self._cloud_epoch += 1
            self.reviews.invalidate()
            self.keys.clear()
            for uid in self._defaults:
                self._reset_models(uid)
            self.jobs.revoke("cloud")
        if not downloads:
            self.jobs.revoke("downloads")
        if not inbox:
            self.inbox.close()
        if not markets:
            self.jobs.revoke("markets")
        self.markets = markets
        self.cloud, self.downloads, self.inbox_enabled = cloud, downloads, inbox
        self._audit(
            "Aether",
            f"Cloud {'on' if cloud else 'off'} · Downloads {'on' if downloads else 'off'} · Inbox {'on' if inbox else 'off'} · Markets {'on' if markets else 'off'}",
        )
        return self._state()

    def _key(self, p):
        provider = field(p, "provider")
        if not self.cloud or provider not in self.providers or self.providers[provider]["local"]:
            raise ValueError("Enable cloud access and choose a cloud provider first.")
        key = p.get("key")
        if key != "":
            key = key_value(key)
        self._credential_epoch += 1
        self._key_revision[provider] += 1
        self.reviews.invalidate(provider=provider)
        self.jobs.revoke("cloud", provider=provider)
        if key == "":
            self.keys.pop(provider, None)
        else:
            self.keys[provider] = key
        self._reset_models(provider)
        self._audit(
            self.providers[provider]["name"], "Session key set" if key else "Session key removed"
        )
        return self._state()

    def _credential(self, p):
        # A native prompt can take time. Never hold the workspace lock across it.
        # Session expiry, profile lock and key replacement invalidate pending loads.
        with self.lock:
            provider, action = field(p, "provider"), field(p, "operation")
            if (
                self.closed
                or self.isolated
                or provider not in generation.CLOUD_HOSTS
                or action not in ("load", "save", "keep", "delete")
                or set(p) != {"provider", "operation", "confirm"}
                or p["confirm"] != action + ":" + provider
            ):
                raise ValueError("Confirm the credential operation for this provider.")
            if action != "delete" and (self.locked or not self.cloud):
                raise ValueError("Enable cloud access first.")
            if action == "delete":
                # Forget the connected key first. It must not stay in use, or come
                # back from a pending load, because the OS store is busy or locked.
                if provider in self.keys:
                    self._key({"provider": provider, "key": ""})
                self._credential_epoch += 1
                self._key_revision[provider] += 1
            if self._credential_busy:
                raise ValueError("Complete the open credential request first.")
            if action == "keep":
                # Saved without a separate review, so the switch decides here and
                # not in the page. The user may have turned it off in the meantime.
                if self.key_settings.choice() is not True:
                    raise ValueError("Keep keys on this device is off.")
                action = "save"
            key = self.keys.get(provider) if action == "save" else None
            if action == "save" and not key:
                raise ValueError("Add a session key first.")
            profile = getattr(self, "profile_id", "default")
            epoch = self._credential_epoch
            self._credential_busy = True
        try:
            try:
                result = self.credentials.perform(action, profile, provider, key)
            except KeyNotSaved:
                if action != "delete":
                    raise
                result = None
            with self.lock:
                if (
                    self.closed
                    or epoch != self._credential_epoch
                    or profile != getattr(self, "profile_id", "default")
                ):
                    raise ValueError(
                        "Session changed. No key was loaded. Check the OS store for any saved changes."
                    )
                if action == "load":
                    self._key({"provider": provider, "key": key_value(result)})
                self._audit(
                    self.providers[provider]["name"],
                    {
                        "load": "Saved key loaded",
                        "save": "Key saved in OS store",
                        "delete": "Saved key deleted",
                    }[action],
                )
                return self._state()
        finally:
            with self.lock:
                self._credential_busy = False

    def _connect_saved(self, p):
        """Reconnect kept keys after the user turns on Cloud APIs. Never on startup.

        As in _credential, a native prompt must not hold the workspace lock.
        """
        with self.lock:
            if p:
                raise ValueError("Unexpected saved key options.")
            if self.closed or self.isolated or self.locked or not self.cloud:
                raise ValueError("Enable cloud access first.")
            result = {"connected": [], "failed": []}
            if self.key_settings.choice() is not True or not self.credentials.name:
                return result
            if self._credential_busy:
                raise ValueError("Complete the open credential request first.")
            profile, epoch = self.profile_id, self._cloud_epoch
            self._credential_busy = True

        def current():
            return (
                not self.closed
                and epoch == self._cloud_epoch
                and profile == self.profile_id
                and self.key_settings.choice() is True
            )

        try:
            for provider in generation.CLOUD_HOSTS:
                with self.lock:
                    if not current():
                        break
                    if provider in self.keys:
                        continue
                    name = self.providers[provider]["name"]
                    revision = self._key_revision[provider]
                try:
                    key = self.credentials.perform("load", profile, provider)
                except KeyNotSaved:
                    continue
                except RuntimeError:
                    # One damaged or refused entry must not hide the others.
                    result["failed"].append(name)
                    continue
                with self.lock:
                    # Cloud access may have been turned off, or this key replaced or
                    # deleted, while the OS was asking the user to unlock its store.
                    if not current():
                        break
                    if revision == self._key_revision[provider]:
                        self._key({"provider": provider, "key": key})
                        self._audit(name, "Saved key connected")
                        result["connected"].append(name)
            return result
        finally:
            with self.lock:
                self._credential_busy = False

    def _keep_keys(self, p):
        keep = self.key_settings.save(p)["keep"]
        self._audit("Aether", "Keep keys " + ("on" if keep else "off"))
        return self._state()

    def _generate(self, p, *, comfy_desktop=False):
        provider = field(p, "provider")
        info = self.providers.get(provider)
        mode = field(p, "mode")
        if not info or mode not in info["modes"]:
            raise ValueError("Choose a supported provider and format.")
        model = field(p, "model")
        limit = 32768
        limits = None
        if mode in ("speech", "video"):
            limit = 4000
        elif provider == "diffusion":
            limit = 4096
        elif provider == "llama":
            limits = (self.hub.running() or {}).get("limits") or chat_limits.DEFAULT
            limit = limits["prompt"]
        prompt = field(p, "prompt", limit)
        local = info["local"]
        feature = ""
        key = ""
        opts = p.get("options", {})
        if not isinstance(opts, dict):
            raise ValueError("Invalid settings.")
        if "edit" in opts and (provider != "comfy" or mode != "image"):
            raise ValueError("Image edits require the local ComfyUI image starter.")
        request = {
            "provider": provider,
            "mode": mode,
            "model": model,
            "prompt": prompt,
            "options": {},
        }
        if provider in ("llama", "diffusion") and self.jobs.active("committee"):
            raise ValueError("Wait for the local committee to finish first.")
        if provider in ("comfy", "diffusion"):
            if provider == "diffusion" and p.get("confirm") != model:
                raise ValueError("Confirm the local image model before rendering.")
            allowed = {"width", "height", "steps", "seed", "cfg", "negative"}
            if provider == "comfy":
                if p.get("confirm") != ("comfy-desktop" if comfy_desktop else "comfy"):
                    raise ValueError("Confirm the selected workflow and ComfyUI service first.")
                if p.keys() - {"provider", "model", "mode", "prompt", "options", "confirm"}:
                    raise ValueError("Unsupported ComfyUI request settings.")
                if comfy_desktop:
                    request["comfyDesktop"] = True
                allowed.add("workflow")
            else:
                allowed.update(("device", "compute"))
            if mode == "image":
                allowed.update(image_options.IMAGE_FIELDS)
                image_options.parse(opts, comfy=provider == "comfy")
            if opts.keys() - allowed:
                raise ValueError("Unsupported local media settings.")
            request["options"] = opts.copy()
        if mode == "speech" and "voice" in opts:
            request["options"]["voice"] = opts["voice"]
        if not local:
            if not self.cloud:
                raise ValueError("Cloud access is off.")
            if model not in info["modes"][mode]:
                raise ValueError("Choose a listed cloud model.")
            if p.get("confirm") != provider:
                raise ValueError("Confirm this cloud request before sending.")
            if provider not in self.keys:
                raise ValueError("Add an API key in Privacy & keys before continuing.")
            if mode == "chat" and opts.get("effort", "default") != "default":
                effort = opts.get("effort")
                if not isinstance(effort, str) or effort not in info.get("effort", {}).get(
                    model, []
                ):
                    raise ValueError("Unsupported effort level. Choose Default for this model.")
                request["options"]["effort"] = effort
            # Reviewed turns use their own field. Local "history" never reaches a cloud call.
            earlier = earlier_messages(p.get("earlier", []))
            if earlier:
                request["earlier"] = earlier
            feature = self.reviews.consume(p, request)
            key = self.keys[provider]
        elif provider == "llama":
            if not self.hub.running() or self.jobs.active("runtime"):
                raise ValueError("Start a downloaded GGUF in Model library first.")
            key = self.hub.local_key()
            request["limits"] = limits
        if local and mode == "chat":
            if p.get("structured") is True:
                request["structured"] = True
            if FULL and p.get("structured") == "meal":
                request["structured"] = "meal"
            history = p.get("history", [])
            if not isinstance(history, list) or len(history) > 12:
                raise ValueError("Too many messages.")
            request["history"] = [
                {"role": h["role"], "content": field(h, "content", 32768)}
                for h in history
                if isinstance(h, dict) and h.get("role") in ("user", "assistant")
            ]

        def generate(report, cancelled):
            if provider == "diffusion":
                from . import diffusion

                report(0, "Verifying the checkpoint…")

                def verified(percent):
                    report(percent * 0.0015, f"Verifying checkpoint · {percent}%")

                with self.hub.image_model(model, cancelled, verified) as (executable, checkpoint):
                    return diffusion.generate(
                        executable,
                        checkpoint,
                        prompt,
                        request["options"],
                        report,
                        cancelled,
                        resolve=self.hub.resolve_components,
                        resolve_image=self.image_inputs.resolve_image,
                    )
            if provider == "comfy" and mode == "image":
                return generation.generate(
                    request,
                    progress=report,
                    cancelled=cancelled,
                    image_index=self.hub.image_index,
                    resolve_image=self.image_inputs.resolve_image,
                )
            return generation.generate(request, api_key=key, progress=report, cancelled=cancelled)

        uid = self.jobs.submit(
            "chat" if mode == "chat" else "media",
            "" if local else "cloud",
            generate,
            feature=feature,
            provider=provider,
        )
        self._audit(
            "ComfyUI Desktop" if comfy_desktop else info["name"],
            f"{'Local' if local else 'Cloud'} · {mode} request",
        )
        return {"id": uid}

    def _transfer(self, action, p):
        if not self.downloads:
            raise ValueError("Model downloads are off. Enable them in Privacy.")
        if action == "lora-search":
            from .adapter_search import search

            query = field(p, "query", 80)
            if set(p) != {"query", "confirm"} or p["confirm"] is not True:
                raise ValueError("Confirm the public LoRA search.")

            def find(report, cancelled):
                report(0, "Finding image LoRAs on Hugging Face…")
                return {"results": search(query, cancelled)}

            uid = self.jobs.submit("lookup", "downloads", find)
            self._audit("Hugging Face", "Public LoRA search")
            return {"id": uid}
        if action == "lookup":
            repo = field(p, "repo")
            options = {}
            if "partial" in p:
                partial = field(p, "partial", 64)
                if p.get("confirm") != partial:
                    raise ValueError("Confirm the saved revision lookup first.")
                options["partial"] = partial

            def lookup(report, cancelled):
                report(0, "Checking Hugging Face…")
                return {"files": self.hub.lookup(repo, cancelled, **options)}

            uid = self.jobs.submit(action, "downloads", lookup)
        else:
            model_id = field(p, "id")
            if p.get("confirm") != model_id:
                raise ValueError("Review the file before downloading.")
            options = {}
            if "resume" in p:
                if type(p["resume"]) is not int or p["resume"] < 1:
                    raise ValueError("Review the saved download progress first.")
                options["resume"] = p["resume"]

            def download(report, cancelled):
                def update(current, total):
                    if current == total:
                        report(0.99, "Verifying the complete file · SHA-256…")
                    else:
                        report(
                            0.99 * current / total,
                            f"{current / 1048576:.1f} of {total / 1048576:.1f} MiB received",
                        )

                return self.hub.download(model_id, update, cancelled, **options)

            uid = self.jobs.submit(action, "downloads", download)
        self._audit("Hugging Face", "Repository lookup" if action == "lookup" else "Model download")
        return {"id": uid}

    def _committee(self, p):
        if any(
            self.jobs.active(channel) for channel in ("runtime", "committee", "media", "download")
        ):
            raise ValueError("Finish the current model, download or media task first.")
        # Cloud jobs do not hold a managed local model.
        if any(job.outbound != "cloud" for job in self.jobs.active("chat")):
            raise ValueError("Wait for the local chat to finish.")
        ids = p.get("ids")
        strategy = field(p, "strategy")
        prompt = field(p, "prompt", chat_limits.PROMPT)
        release = p.get("release", "")
        if not ids or p.get("confirm") != ids:
            raise ValueError("Confirm the local committee members before running them.")
        structured = p.get("structured", False)
        if structured is not False and (
            not FULL
            or not isinstance(ids, list)
            or len(ids) != 1
            or "memberPrompts" in p
            or (structured is not True and structured != "meal")
        ):
            raise ValueError("Structured drafts require one local planner model.")
        limits = self.committee.validate(ids, strategy, release)["limits"]
        if "memberPrompts" in p:
            prompts = p["memberPrompts"]
            if not isinstance(prompts, dict) or set(prompts) != set(ids):
                raise ValueError("Review the prompt and role for each local member.")
            prompt = {uid: field(prompts, uid, limits[uid]["prompt"]) for uid in ids}
        else:
            field(p, "prompt", min(row["prompt"] for row in limits.values()))

        # Only a planner draft needs an output schema. Normal Committee
        # rounds and other writing tasks use free-form chat.
        options = {"structured": structured} if structured else {}

        def run(report, cancelled):
            return self.committee.run(ids, strategy, release, prompt, report, cancelled, **options)

        uid = self.jobs.submit("committee", "", run)
        self._audit("Committee", f"{len(ids)} local models · {strategy}")
        return {"id": uid}

    def _runtime(self, action, p):
        if self.jobs.active("committee"):
            raise ValueError("Wait for the local committee to finish first.")
        if self.jobs.active("runtime") or self.jobs.active("chat"):
            raise ValueError("Wait for the current model or chat to finish.")
        if action == "stop":
            if "expected" in p and p["expected"] != (self.hub.running() or {}).get("id"):
                raise ValueError("The active model changed. Review your selection.")
            self.hub.stop()
            self._audit("llama.cpp", "Stopped")
            return self._state()
        uid = field(p, "id")
        if p.get("confirm") != uid:
            raise ValueError("Review this model first.")
        if action == "remove":
            result = library_health.remove(self, uid, p)
            self._audit("Library", "Model removed")
            return result

        def start(report, cancelled):
            def verified(percent):
                if percent < 100:
                    report(percent * 0.005, f"Verifying chat model · {percent}%")
                else:
                    report(0.5, "Loading and testing this model…")

            report(0, "Verifying chat model…")
            return self.hub.start(uid, cancelled, verified)

        job = self.jobs.submit("runtime", "", start)
        self._audit("llama.cpp", "Local model test")
        return {"id": job}

    def _chat_limits(self, p):
        if self.jobs.active("committee") or self.jobs.active("runtime"):
            raise ValueError("Wait for the current model operation to finish.")
        if set(p) != {"id", "context", "answer"}:
            raise ValueError("Choose a context and answer length for one model.")
        limits = self.hub.set_chat_limits(field(p, "id"), p["context"], p["answer"])
        self._audit("Library", "Chat limits changed")
        return limits

    def _market_news(self, p):
        from . import headlines

        if self.locked or not self.markets:
            raise ValueError("Market data is off. Enable it in Privacy & keys.")
        if set(p) - {"confirm", "proxy"} or p.get("confirm") is not True:
            raise ValueError("Confirm the public headline source first.")
        route = {"proxy": True} if "proxy" in p and flag(p, "proxy") else {}

        def read(report, cancelled):
            report(0, "Reading the latest headlines…")
            return headlines.read_headlines(cancelled, **route)

        uid = self.jobs.submit("headlines", "markets", read)
        self._audit("Markets", "Public headlines requested")
        return {"id": uid}

    def _market_fetch(self, p):
        from . import market

        if not self.markets or self.locked:
            raise ValueError("Market data is off. Enable it in Privacy & keys.")
        if p.get("confirm") is not True:
            raise ValueError("Confirm the public data sources and symbols first.")
        if set(p) - {"symbols", "interval", "sentiment", "confirm", "proxy"}:
            raise ValueError("Unexpected market request options.")
        route = {"proxy": True} if "proxy" in p and flag(p, "proxy") else {}
        symbols, interval, sentiment = p.get("symbols"), p.get("interval"), p.get("sentiment")
        market.validate_request(symbols, interval, sentiment)

        def fetch(report, cancelled):
            report(0, "Reading public market data…")
            return market.fetch(symbols, interval, sentiment, cancelled, **route)

        uid = self.jobs.submit("markets", "markets", fetch)
        self._audit("Markets", "Public market data requested")
        return {"id": uid}

    def _update(self, action, p):
        updater = self.updater
        if action == "update-state":
            return {
                **updater.state(),
                "locked": self.locked,
                "due": not self.locked and updater.due(),
                "running": bool(self.jobs.active("update")),
            }
        if action == "update-auto":
            if set(p) != {"enabled", "confirm"} or p["confirm"] is not True:
                raise ValueError("Confirm the update setting first.")
            updater.set_auto(flag(p, "enabled"))
            return {}
        if action == "update-check":
            # A startup check carries no click. Trust only the saved choice.
            scheduled = p == {"scheduled": True}
            if not scheduled and p != {"confirm": True}:
                raise ValueError("Confirm contacting GitHub first.")
            if self.locked:
                raise ValueError("External access is locked for this launch.")
            if scheduled and not updater.due():
                raise ValueError("No update check is due.")
            uid = self.jobs.submit("update", "updates", updater.check)
            self._audit("GitHub", "Update check requested")
            return {"id": uid}
        if self.jobs.active("update"):
            raise ValueError("Wait for the current update step to finish.")
        if action == "update-discard":
            if p != {"confirm": True}:
                raise ValueError("Confirm discarding the downloaded update.")
            updater.discard()
            return {}
        package = updater.package(field(p, "version", 32))
        if set(p) != {"version", "confirm"} or p["confirm"] is not True:
            raise ValueError("Review the update first.")
        if action == "update-download":
            if self.locked:
                raise ValueError("External access is locked for this launch.")
            uid = self.jobs.submit(
                "update",
                "updates",
                lambda report, cancelled: updater.download(package, report, cancelled),
            )
            self._audit("GitHub", "Update download requested")
            return {"id": uid}
        if action != "update-prepare":
            raise ValueError("Unknown action.")
        self._update_ready()
        uid = self.jobs.submit(
            "update", "", lambda report, cancelled: updater.prepare(package, report, cancelled)
        )
        return {"id": uid}

    def _update_ready(self):
        if any(not job.done for job in self.jobs.tasks.values()):
            raise ValueError("Finish or stop current downloads, chats and renders first.")

    def commit_update(self):
        """Only the desktop calls this, immediately before it closes the window."""
        with self.lock:
            if self.closed:
                raise ValueError("Session ended.")
            self._update_ready()
            self.updater.commit()

    def commit_uninstall(self):
        """Open the uninstaller after closing. It removes nothing before asking."""
        with self.lock:
            if self.closed:
                raise ValueError("Session ended.")
            if not self.updater.target.kind:
                raise ValueError("This copy runs from source. Delete its folder yourself.")
            self._update_ready()
            open_uninstaller()

    def import_checkpoint(self, chosen: Path):
        """Only the desktop file picker supplies this path. Never accept a JS path."""
        with self.lock:
            if self.closed:
                raise ValueError("Session ended.")
            if any(self.jobs.active(channel) for channel in ("runtime", "committee", "media")):
                raise ValueError("Wait for the current model operation to finish.")

            def install(report, cancelled):
                def progress(current, total):
                    report(current / total, f"Copying checkpoint · {current / 1048576:.1f} MiB")

                report(0, "Checking local checkpoint…")
                return self.hub.import_checkpoint(chosen, progress, cancelled)

            # Share the single library transfer slot, with no outbound permission.
            uid = self.jobs.submit("download", "", install)
            self._audit("Library", "Local checkpoint import requested")
            return {"id": uid}

    def dispatch(self, action, p):
        if not isinstance(p, dict):
            raise ValueError("Expected an object.")
        if self.closed:
            raise ValueError("Session ended.")
        if action == "credential":
            return self._credential(p)
        if action == "credential-connect":
            return self._connect_saved(p)
        # Bind this request to one endpoint. A later UI change cannot reroute an active job.
        comfy_desktop = False
        if "comfyDesktop" in p:
            if action not in ("training-scan", "training-run") and (
                action
                not in (
                    "image-components",
                    "image-compatibility",
                    "image-edit-tools",
                    "discover",
                    "generate",
                )
                or p.get("provider") != "comfy"
            ):
                raise ValueError("Select a ComfyUI service only for ComfyUI requests.")
            comfy_desktop = flag(p, "comfyDesktop")
            if comfy_desktop and self.isolated:
                raise ValueError("Isolated sessions use the managed ComfyUI service on port 8188.")
            p = p.copy()
            del p["comfyDesktop"]
        if action in ("chat-history", "chat-record", "chat-forget", "chat-erase", "chat-associate"):
            return self.history.handle(action, p)
        if action in (
            "project-transfer-start",
            "project-transfer-cancel",
            "project-transfer-apply",
        ):
            return self.project_transfers.handle(action, p)
        if action == "paper" or action.startswith("paper-"):
            return self.paper.handle(action, p)
        if action == "vault-sync":
            return self.vault.sync()
        if action == "vault-disconnect":
            return self.vault.close()
        if action == "vault-note":
            return self.vault.read(field(p, "id", 32), inline=True)
        if action == "vault-search":
            return self.vault.search(p.get("query", ""))
        if action in ("vault-link-preview", "vault-link"):
            source, target = field(p, "source", 32), field(p, "target", 32)
            if action == "vault-link-preview":
                if set(p) != {"source", "target"}:
                    raise ValueError("Choose two indexed notes to review the link.")
                return self.vault.link_preview(source, target)
            if set(p) != {"source", "target", "version", "confirm"} or p["confirm"] is not True:
                raise ValueError("Review and confirm the note link first.")
            return self.vault.add_link(source, target, field(p, "version", 32))
        if action in ("market-symbols", "market-sample", "market-csv"):
            from . import market

            if action == "market-symbols":
                return {"symbols": list(market.SYMBOLS)}
            symbol, interval = field(p, "symbol", 12), field(p, "interval", 4)
            if action == "market-csv":
                return market.parse_csv(symbol, interval, field(p, "text", 65536))
            return market.sample(symbol, interval)
        if action == "changelog":
            from .updates import read_changes

            return {"releases": read_changes()}
        if action == "instructions":
            return self.instructions.read()
        if action == "instructions-save":
            return self.instructions.save(p)
        if action == "instructions-reset":
            if p.get("confirm") is not True:
                raise ValueError("Confirm deleting the saved instructions.")
            return self.instructions.reset()
        if action == "menu":
            return self.menu.read()
        if action == "menu-save":
            return self.menu.change(p)
        if action == "appearance":
            return {
                "preferences": self.appearance.read(),
                "defaults": DEFAULTS.copy(),
                "themeDefaults": THEME_DEFAULTS.copy(),
            }
        if action == "appearance-theme":
            return portable_theme(p)
        if action == "appearance-save":
            self.appearance.save(p)
            return {}
        if action == "appearance-reset":
            if p.get("confirm") is not True:
                raise ValueError("Confirm resetting appearance.")
            return self.appearance.reset()
        if FULL and (action.startswith("planner") or action.startswith("nutrition")):
            from .planner_api import handle

            return handle(self.planner, action, p)
        if FULL and action == "label-parse":
            from .label_parser import parse_label

            return parse_label(field(p, "text", 16000))
        if FULL and action == "label-scan":
            from .label_scan import scan_label

            return scan_label(p)
        if action == "committee-groups":
            return self.groups.read()
        if action == "committee-plan":
            return self.committee.plan(p.get("ids"))
        if action == "library":
            catalog = [dict(row) for row in self.hub.catalog()]
            installed = [dict(row) for row in self.hub.inventory()]
            with self.lock:
                if self.closed:
                    raise ValueError("Session ended.")
                resources = library_health.overview(self, catalog, installed)
            return {
                "hardware": self.hub.hardware(),
                "catalog": catalog,
                "inventory": installed,
                "resources": resources,
                "partials": self.hub.partials(),
                "running": self.hub.running(),
            }
        if action == "image-components":
            if p == {"provider": "diffusion"}:
                return self.hub.image_components()
            if p == {"provider": "comfy"}:
                return generation.comfy_components(
                    self.hub.image_index, comfy_desktop=comfy_desktop
                )
            raise ValueError("Choose an on-device image engine or ComfyUI.")
        if action == "image-compatibility":
            if set(p) != {"provider", "model", "loras"} or p["provider"] != "comfy":
                raise ValueError("Choose a ComfyUI image pair to check compatibility.")
            return generation.comfy_components(
                self.hub.image_index, (p["model"], p["loras"]), comfy_desktop=comfy_desktop
            )
        if action == "image-edit-tools":
            if p != {"provider": "comfy"}:
                raise ValueError("Choose ComfyUI to scan local edit models.")
            from .comfy_edits import scan
            from .genio import Call

            return scan(Call("comfy", comfy_desktop=comfy_desktop))
        if action == "discover":
            provider = field(p, "provider")
            if provider not in self.providers or not self.providers[provider]["local"]:
                raise ValueError("Only local runtimes support discovery.")
            if provider == "diffusion":
                return {
                    "models": [
                        i["id"]
                        for i in self.hub.inventory()
                        if i["kind"] == "image"
                        and i["category"] == "checkpoints"
                        and not i.get("comfy_only")
                    ]
                }
            if provider == "llama":
                return {"models": ["aether-local"] if self.hub.running() else []}
            if provider == "comfy" and set(p) != {"provider"}:
                raise ValueError("Unsupported ComfyUI discovery settings.")
            return {"models": generation.discover(provider, comfy_desktop=comfy_desktop)}
        if action == "templates":
            return generation.templates(self.hub.inventory())
        with self.lock:
            if self.closed:
                raise ValueError("Session ended.")
            if action == "state":
                return self._state()
            if action == "projects":
                if p:
                    raise ValueError("Unexpected project read options.")
                return self.projects.snapshot()
            if action == "project-change":
                return self.projects.change(p)
            if action == "committee-groups-save":
                return self.groups.save(p)
            if action == "image-presets":
                if p:
                    raise ValueError("Unexpected preset read options.")
                return self.studio_presets.snapshot()
            if action == "image-preset-change":
                return self.studio_presets.change(p)
            if action == "image-source":
                return self.image_inputs.choose(p)
            if action == "image-lease":
                return self.image_inputs.lease(p)
            if action == "image-source-clear":
                if set(p) != {"token"}:
                    raise ValueError("Choose a starting image to remove.")
                return {"removed": self.image_inputs.discard(field(p, "token", 64))}
            if action == "lock":
                if p.get("confirm") is not True:
                    raise ValueError("Confirm the session lock.")
                if FULL:
                    self.planner.discard_health()
                self.image_inputs.clear()
                self.locked = True
                self.jobs.revoke("updates")
                return self._policy(
                    {"cloud": False, "downloads": False, "inbox": False, "markets": False}
                )
            if action == "privacy":
                return self._policy(p)
            if action.startswith("update-"):
                return self._update(action, p)
            if action == "cloud-feature":
                if self.locked:
                    raise ValueError("External access is locked for this launch.")
                label = self.reviews.change(p)
                if not p["allow"]:
                    self.jobs.revoke("cloud", feature=label)
                self._audit(label, "Ask each time" if p["allow"] else "Cloud blocked")
                return self._state()
            if action == "cloud-approve":
                if self.locked or not self.cloud:
                    raise ValueError("Cloud access is off.")
                return self.reviews.approve(p, self.providers, self.keys)
            if action == "cloud-release":
                return self.reviews.release(p)
            if action == "request-monitor":
                return {"requests": self.jobs.monitor.rows()}
            if action == "request-monitor-clear":
                if set(p) != {"confirm"} or p["confirm"] is not True:
                    raise ValueError("Confirm clearing the request monitor.")
                self.jobs.monitor.clear()
                return {}
            if action == "key":
                return self._key(p)
            if action == "key-keep":
                return self._keep_keys(p)
            if action in ("cloud-model-add", "cloud-model-reset", "cloud-model-list"):
                return self._models(action, p)
            if action == "chat-check":
                from .chat_check import submit

                ticket = submit(self.hub, self.jobs, p)
                self._audit("llama.cpp", "Local chat speed check requested")
                return {"id": ticket}
            if action == "check-copies":
                ticket = library_health.submit_duplicates(self.hub, self.jobs, p)
                self._audit("Library", "Local file comparison requested")
                return {"id": ticket}
            if action == "render-check":
                from .render_devices import submit_check

                ticket = submit_check(self.hub, self.jobs, p)
                self._audit("On-device image", "Local render check requested")
                return {"id": ticket}
            if action in ("training-scan", "training-run"):
                from .training import submit

                ticket = submit(self.jobs, action, p, comfy_desktop=comfy_desktop)
                self._audit(
                    "ComfyUI Desktop" if comfy_desktop else "ComfyUI",
                    "LoRA training requested"
                    if action == "training-run"
                    else "Training inputs requested",
                )
                return {"id": ticket}
            if action == "market-news":
                return self._market_news(p)
            if action == "market-fetch":
                return self._market_fetch(p)
            if action.startswith("inbox-"):
                if not self.inbox_enabled or self.locked:
                    raise ValueError("Inbox connections are off.")
                if action == "inbox-connect":
                    result = self.inbox.connect(p)
                    self._audit(SERVICES[result["service"]], "Read-only Inbox connection created")
                    return result
                if action == "inbox-disconnect":
                    return self.inbox.disconnect(p)
                if action == "inbox-poll":
                    return self.inbox.poll(p)
                if action == "inbox-status":
                    return self.inbox.status(p)
            if action == "committee-run":
                return self._committee(p)
            if action == "generate":
                return self._generate(p, comfy_desktop=comfy_desktop)
            if action == "download" and self.jobs.active("committee"):
                raise ValueError("Wait for the local committee to finish first.")
            if action in ("lookup", "download", "lora-search"):
                return self._transfer(action, p)
            if action == "discard-download":
                uid = field(p, "id", 64)
                if p.get("confirm") != uid:
                    raise ValueError("Confirm discarding this saved download first.")
                if self.jobs.active("download"):
                    raise ValueError("Wait for the current transfer to finish.")
                result = self.hub.discard_download(uid, p.get("received"))
                self._audit("Library", "Partial download discarded")
                return result
            if action in ("start", "stop", "remove"):
                return self._runtime(action, p)
            if action == "chat-limits":
                return self._chat_limits(p)
            if action == "market-status":
                uid = field(p, "id")
                if self.jobs.get(uid).channel != "markets":
                    raise ValueError("Choose a market data request.")
                return self.jobs.status(uid)
            if action == "status":
                uid = field(p, "id")
                if self.jobs.get(uid).channel == "inbox":
                    raise ValueError("Use the Inbox connection to collect this result.")
                return self.jobs.status(uid)
            if action == "media":
                return self.jobs.media(field(p, "id"))
            if action == "cancel":
                self.jobs.cancel(field(p, "id"))
                return {}
            if action == "clear":
                if FULL:
                    self.planner.discard_health()
                self.image_inputs.clear()
                self.project_transfers.clear()
                self.projects.clear_session()
                self.studio_presets.clear_session()
                self.vault.close()
                self.jobs.revoke("")
                self._policy({"cloud": False, "downloads": False, "inbox": False, "markets": False})
                for uid in list(self.jobs.tasks):
                    self.jobs.cancel(uid)
                self.hub.stop()
                self.events.clear()
                self.jobs.monitor.clear(session=True)
                return self._state()
        raise ValueError("Unknown action.")

    def reset_permissions(self):
        with self.lock:
            if not self.closed and (
                self.cloud or self.downloads or self.inbox_enabled or self.markets
            ):
                self._policy({"cloud": False, "downloads": False, "inbox": False, "markets": False})
                return True
        return False

    def expire(self, *, wait=True):
        # Periodic cleanup also runs on the GUI thread. If a writer is busy,
        # retry at the next tick. Each use still checks its own expiration.
        if not self.lock.acquire(blocking=wait):
            return
        try:
            self.jobs.prune()
            self.reviews.prune()
            self.project_transfers.prune()
            if FULL:
                self.planner.discard_health(expired_only=True, wait=wait)
        finally:
            self.lock.release()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.project_transfers.clear(close=True)
            self.projects.clear_session()
            self.studio_presets.clear_session()
            self.image_inputs.clear()
            self.vault.close()
            self.inbox.close()
            self._credential_epoch += 1
            self.reviews.invalidate()
            self.jobs.monitor.clear(session=True)
            self.keys.clear()
            threads = []
            for job in self.jobs.tasks.values():
                job.stop.set()
                if job.thread:
                    threads.append(job.thread)
        self.committee.stop()
        for thread in threads:
            thread.join(timeout=1)
        self.hub.stop()
        if FULL:
            self.planner.close()
        if self.profile_store is not None:
            self.profile_store.close()
