"""Model library integration tests using no live network, GPUs or runtime."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from aether import models as m

GIB = 1024**3
GGUF = b"GGUF\x03\0\0\0" + bytes(20)
SAFE = (2).to_bytes(8, "little") + b"{}" + bytes(20)
REPO = "Example/Small-Chat"
REV = "a" * 40


def hardware(**extra):
    return {"disk": 64 * GIB, "ram": 16 * GIB, "available": 12 * GIB, "gpus": [], **extra}


def sibling(name="small.gguf", body=GGUF):
    return {
        "rfilename": name,
        "size": len(body),
        "lfs": {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()},
    }


def snapshot(*entries, **extra):
    return {
        "id": REPO,
        "sha": REV,
        "pipeline_tag": "text-generation",
        "siblings": list(entries or [sibling()]),
        "cardData": {"license": "mit"},
        **extra,
    }


class Response(io.BytesIO):
    def __init__(self, body, **headers):
        super().__init__(body)
        self.headers = headers
        self.status = 200


class HardwareTests(unittest.TestCase):
    def artifact(self, size, kind="chat", filename="small.gguf"):
        return m._Artifact(REPO, REV, filename, size, "0" * 64, kind, "mit")

    def test_disk_reserve_only_applies_before_install(self):
        item = self.artifact(GIB)
        hw = hardware(disk=GIB)
        self.assertEqual(m._fit(item, hw)["level"], "unlikely")
        self.assertEqual(m._fit(item, hw, installed=True)["level"], "likely")

    def test_cpu_budget_accounts_for_context_headroom_and_current_memory(self):
        item = self.artifact(4 * GIB)
        for free, level in [(12, "likely"), (5, "tight"), (2, "tight")]:
            with self.subTest(free=free):
                self.assertEqual(m._fit(item, hardware(available=free * GIB))["level"], level)
        self.assertEqual(
            m._fit(item, hardware(ram=4 * GIB, available=3 * GIB))["level"], "unlikely"
        )
        self.assertEqual(m._fit(item, hardware(available=None))["level"], "unknown")

    def test_accelerator_budget_does_not_pool_memory(self):
        image = self.artifact(4 * GIB, "image", "base.safetensors")
        small = m._gpu("small", 4 * GIB, 3 * GIB)
        self.assertEqual(m._fit(image, hardware(gpus=[small, small]))["level"], "unlikely")
        big = m._gpu("big", 12 * GIB, 10 * GIB)
        self.assertEqual(m._fit(image, hardware(gpus=[big, small]))["level"], "likely")
        self.assertEqual(m._fit(image, hardware(gpus=[m._gpu("integrated")]))["level"], "unknown")
        apple = m._gpu("Apple", unified=True)
        hw = hardware(gpus=[apple], ram=4 * GIB, available=4 * GIB)
        self.assertEqual(m._fit(image, hw)["level"], "unlikely")

    def test_components_are_not_mistaken_for_complete_generation_workflows(self):
        item = self.artifact(10_000, "video", "split_files/vae/test.safetensors")
        self.assertEqual(m._fit(item, hardware())["level"], "unknown")
        self.assertEqual(item.category, "vae")

    def test_bundled_cpu_renderer_uses_ram_even_with_a_gpu(self):
        item = self.artifact(4 * GIB, "image", "base.safetensors")
        card = m._gpu("Discrete", 24 * GIB, 23 * GIB)
        hw = hardware(gpus=[card], sd_cli=True, sd_cpu=True, ram=6 * GIB, available=5 * GIB)
        result = m._fit(item, hw)
        self.assertEqual(result["level"], "unlikely")
        self.assertIn("7.0 GiB RAM", result["reason"])
        hw.update(ram=32 * GIB, available=16 * GIB, gpus=[m._gpu("Small", GIB, GIB)])
        self.assertEqual(m._fit(item, hw)["level"], "likely")

    def test_nvidia_memory_is_reported_in_bytes(self):
        with (
            patch.object(m, "_probe", return_value="GPU Name, 8192, 4000\nGPU2, N/A, N/A"),
            patch.object(m, "_tool"),
            patch.object(m.platform, "system", return_value="Windows"),
        ):
            gpus = m._graphics()
        self.assertEqual(gpus[0]["vram"], 8192 * 1024**2)
        self.assertEqual(gpus[0]["free"], 4000 * 1024**2)
        self.assertIsNone(gpus[1]["free"])

    def test_apple_unified_memory_is_detected(self):
        apple = '{"SPDisplaysDataType":[{"sppci_model":"Apple M4"}]}'
        with (
            patch.object(m, "_probe", side_effect=["", apple]),
            patch.object(m, "_tool"),
            patch.object(m.platform, "system", return_value="Darwin"),
            patch.object(m.platform, "machine", return_value="arm64"),
        ):
            self.assertEqual(m._graphics(), [m._gpu("Apple M4", unified=True)])

    def test_windows_memory_is_never_assumed_free(self):
        registry = MagicMock()
        registry.QueryInfoKey.return_value = (0, 1, 0)
        registry.EnumValue.return_value = ("Video0", r"\Registry\Machine\SYSTEM\Video\0000", 1)
        registry.QueryValueEx.side_effect = [("Display 1", 1), (12 * GIB, registry.REG_QWORD)]
        with patch.dict(sys.modules, {"winreg": registry}):
            gpus = m._windows_displays()
        self.assertEqual(gpus, [m._gpu("Display 1", 12 * GIB)])
        item = self.artifact(4 * GIB, "image", "demo.safetensors")
        self.assertEqual(m._fit(item, hardware(gpus=gpus))["level"], "unknown")
        self.assertEqual(m._fit(item, hardware(gpus=[m._gpu("GPU", GIB)]))["level"], "unlikely")

    def test_container_memory_limit(self):
        memory = Mock(total=32 * GIB, available=24 * GIB)
        with (
            patch.object(m.psutil, "virtual_memory", return_value=memory),
            patch.object(m.platform, "system", return_value="Linux"),
            patch.object(m, "_read", side_effect=[str(8 * GIB), str(3 * GIB)]),
        ):
            self.assertEqual(m._memory(), (8 * GIB, 5 * GIB))


class TransportTests(unittest.TestCase):
    def test_download_origins_are_exact_https_hosts(self):
        m._check_url("https://huggingface.co/Example/model")
        m._check_url("https://cas-bridge.xethub.hf.co/file?signature=fake")
        for target in (
            "http://huggingface.co/file",
            "https://huggingface.co.evil.invalid/",
            "https://user@huggingface.co/",
            "https://huggingface.co:444/",
            "file:///etc/hosts",
            "https://127.0.0.1/",
            "https://unknown.hf.co/",
        ):
            with self.subTest(target=target), self.assertRaises(RuntimeError):
                m._Redirect(lambda: False).redirect_request(None, None, 302, "", {}, target)

    def test_revoke_prevents_connect_and_redirect(self):
        with patch.object(urllib.request, "build_opener") as build, self.assertRaises(RuntimeError):
            m._open("https://huggingface.co/test", lambda: True)
        build.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            m._Redirect(lambda: True).redirect_request(
                None, None, 302, "", {}, "https://cas-bridge.xethub.hf.co/x"
            )

    def test_transport_errors_do_not_expose_signed_urls(self):
        url = "https://huggingface.co/test?token=SECRET"
        for error in (
            urllib.error.HTTPError(url, 403, "SECRET", {}, None),
            urllib.error.URLError("SECRET"),
        ):
            with (
                patch.object(urllib.request, "build_opener") as opener,
                self.assertRaises(RuntimeError) as cm,
            ):
                opener.return_value.open.side_effect = error
                m._open(url)
            self.assertNotIn("SECRET", str(cm.exception))

    def test_encoded_or_partial_content_is_refused(self):
        for status, encoding in ((206, "identity"), (200, "gzip")):
            with (
                patch.object(urllib.request, "build_opener") as opener,
                self.assertRaises(RuntimeError),
            ):
                response = Response(b"x", **{"Content-Encoding": encoding})
                response.status = status
                opener.return_value.open.return_value = response
                m._open("https://huggingface.co/test")
            self.assertTrue(response.closed)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name) / "Model Library"
        self.hub = m.ModelHub(self.root)
        self.addCleanup(self.hub.stop)
        self.hw = self.enterContext(patch.object(self.hub, "hardware", return_value=hardware()))

    def lookup(self, data=None):
        response = Response(json.dumps(data if data is not None else snapshot()).encode())
        with patch.object(m, "_open", return_value=response) as request:
            entries = self.hub.lookup(REPO)
        self.assertEqual(
            request.call_args.args[0], "https://huggingface.co/api/models/" + REPO + "?blobs=true"
        )
        return entries

    def transfer(self, entry, body=GGUF, progress=None, cancelled=None, **headers):
        with patch.object(m, "_open", return_value=Response(body, **headers)) as request:
            result = self.hub.download(
                entry["id"], progress or Mock(), cancelled or (lambda: False)
            )
        self.assertEqual(
            request.call_args.args[0],
            f"https://huggingface.co/{REPO}/resolve/{REV}/{entry['file']}",
        )
        return result

    def assert_no_files(self):
        self.assertEqual(self.hub.inventory(), [])
        self.assertEqual(list(self.root.rglob("*.part")), [])
        self.assertEqual(list(self.root.rglob("*.gguf")), [])
        self.assertEqual(list(self.root.rglob("*.json")), [])

    def test_local_queries_and_config_do_not_use_http(self):
        with patch.object(m, "_open") as network:
            self.assertGreater(len(self.hub.catalog()), 4)
            self.assertEqual(self.hub.inventory(), [])
            self.assertIsNone(self.hub.running())
        network.assert_not_called()
        config = self.hub.comfy_config.read_text(encoding="utf8")
        self.assertIn(json.dumps(str(self.root)), config)
        self.assertIn("checkpoints: checkpoints", config)
        self.assertIn("diffusion_models: diffusion_models", config)
        self.assertNotIn("gguf", config)

    def test_offline_suggestions_match_actual_component_routes(self):
        with patch.object(m, "_open") as network:
            for entry in self.hub.catalog():
                with self.subTest(repo=entry["repo"]):
                    item = m._Artifact(
                        entry["repo"],
                        REV,
                        entry["suggested_file"],
                        entry["size"],
                        "a" * 64,
                        entry["kind"],
                        entry["license"],
                    )
                    self.assertEqual(item.category, entry["category"])
                    self.assertEqual(entry["fit"], m._fit(item, hardware()))
                    self.assertNotIn("id", entry)
        network.assert_not_called()

    def test_curated_flux_repositories_offer_only_verified_all_in_one_files(self):
        for preset in m._FLUX:
            expected = {
                "rfilename": preset.filename,
                "size": preset.size,
                "lfs": {"size": preset.size, "sha256": preset.sha256},
            }
            changed = {**expected, "lfs": {"size": preset.size, "sha256": "8" * 64}}
            bare = sibling(preset.filename.replace("-fp8", ""), SAFE)
            payload = snapshot(
                bare, changed, expected, id=preset.repo, pipeline_tag="text-to-image"
            )
            rows = list(m._artifacts(preset.repo, payload))
            self.assertEqual(len(rows), 1)
            offered = rows[0].describe(hardware(sd_cli=True, sd_cpu=True))
            self.assertEqual(offered["fluxVariant"], preset.variant)
            self.assertTrue(offered["comfy_only"])
            self.assertIn("ComfyUI", offered["fit"]["reason"])

    def test_verified_flux_checks_download_and_rehashes_after_file_change(self):
        header = json.dumps(
            {
                "__metadata__": {"modelspec.architecture": "Flux.1-schnell"},
                "model.diffusion_model.img_in.weight": {"shape": [3072, 64]},
                "text_encoders.clip_l.weight": {},
                "text_encoders.t5xxl.weight": {},
                "vae.decoder.conv_in.weight": {},
            }
        ).encode()
        data = len(header).to_bytes(8, "little") + header + bytes(20)
        preset = m._FLUX[0]._replace(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.enterContext(patch.dict(m._FLUX_REPOS, {preset.repo.lower(): preset}))
        payload = snapshot(
            sibling(preset.filename, data), id=preset.repo, pipeline_tag="text-to-image"
        )
        with patch.object(m, "_open", return_value=Response(json.dumps(payload).encode())):
            offer = self.hub.lookup(preset.repo)[0]
        with patch.object(m, "_open", return_value=Response(data)):
            saved = self.hub.download(offer["id"], Mock(), lambda: False)
        self.assertTrue(saved["comfy_only"])
        self.assertEqual(saved["fluxVariant"], "schnell")
        self.assertEqual(self.hub.image_index()["checkpoints"], [])
        with self.assertRaisesRegex(ValueError, "ComfyUI"):
            with self.hub.image_model(offer["id"], lambda: False):
                self.fail("The native renderer must not load a FLUX checkpoint.")
        names = {"checkpoints": {saved["local_name"]}}
        with patch.object(self.hub, "_verify", wraps=self.hub._verify) as verify:
            with self.assertRaisesRegex(ValueError, "matching FLUX"):
                self.hub.image_index(names, verify_flux="dev")
            for _ in range(2):
                self.hub.image_index(names, verify_flux="schnell")
            self.assertEqual(verify.call_count, 1)
            path = Path(saved["path"])
            timestamp = path.stat().st_mtime_ns + 2_000_000_000
            path.write_bytes(data[:-1] + b"x")
            os.utime(path, ns=(timestamp, timestamp))
            with self.assertRaisesRegex(ValueError, "verification failed"):
                self.hub.image_index(names, verify_flux="schnell")
            self.assertEqual(verify.call_count, 2)

    def test_audio_encoder_and_wan_video_components(self):
        t5 = snapshot(
            sibling("model.safetensors", SAFE), id="google-t5/t5-base", pipeline_tag="translation"
        )
        encoder = next(m._artifacts(t5["id"], t5))
        self.assertEqual(encoder.category, "text_encoders")
        self.assertTrue(encoder.local_name.startswith("t5-base-"))
        estimated = [
            {"file": name, "fit": {"level": "unknown"}, "category": "vae", "size": 1}
            for name in reversed(m._WAN_STARTER)
        ]
        self.assertEqual(tuple(a["file"] for a in sorted(estimated, key=m._rank)), m._WAN_STARTER)

    def test_invalid_repository_names_do_not_touch_network(self):
        with patch.object(m, "_open") as network:
            for repo in (
                "",
                "models",
                "../name",
                "https://example.com/x",
                "a/b/c",
                "a/b?token",
                "a/..",
                "a/evil%00",
                "a/b#fragment",
                "/x",
                "a\\b/c",
                [],
                None,
            ):
                with self.subTest(repo=repo), self.assertRaises(ValueError):
                    self.hub.lookup(repo)
        network.assert_not_called()

    def test_invalid_snapshots_and_incomplete_integrity_metadata(self):
        for data in (
            snapshot(id="Other/Small-Chat"),
            snapshot(gated="auto"),
            snapshot(private=True),
            snapshot(sha="main"),
            snapshot({"rfilename": "a.gguf"}),
            snapshot({**sibling(), "size": 987}),
            snapshot(siblings=None),
            snapshot({**sibling(), "lfs": {"size": len(GGUF), "sha256": "not-a-digest"}}),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.lookup(data)

    def test_filters_unsafe_or_unsupported_model_files(self):
        entries = [
            sibling(name)
            for name in (
                "../hidden.gguf",
                "a/b/../../secret.gguf",
                "malicious.safetensors.py",
                "model.pkl",
                "weights.ckpt",
                "mmproj.gguf",
                "model-00001-of-00003.gguf",
                "x.gguf.exe",
                "x.gguf?params",
                "a\\b.gguf",
                "file/script.py",
                "chat.gguf:ads",
                "nul.gguf",
                "/absolute.gguf",
                ".hidden.gguf",
                "model-be.gguf",
                "a%2fb.gguf",
                "normal-Q8.gguf",
                "normal-Q4_K_M.gguf",
            )
        ]
        found = self.lookup(snapshot(*entries))
        self.assertEqual([i["file"] for i in found], ["normal-Q4_K_M.gguf", "normal-Q8.gguf"])

    def test_gguf_architecture_supported_if_pipeline_missing(self):
        found = self.lookup(snapshot(pipeline_tag=None, gguf={"architecture": "llama"}))
        self.assertEqual(found[0]["kind"], "chat")
        with self.assertRaises(ValueError):
            self.lookup(snapshot(pipeline_tag="feature-extraction", gguf={"architecture": "llama"}))

    def test_lookup_transfer_persistence_and_removal(self):
        item = self.lookup()[0]
        self.assertFalse(item["installed"])
        progress = []
        saved = self.transfer(item, progress=lambda n, total: progress.append((n, total)))
        self.assertEqual(progress, [(0, len(GGUF)), (len(GGUF), len(GGUF))])
        path = Path(saved["path"])
        self.assertEqual(path.read_bytes(), GGUF)
        self.assertEqual(path.parent, self.root / "gguf")
        self.assertEqual(self.lookup()[0], saved)
        second_hub = m.ModelHub(self.root)
        with patch.object(second_hub, "hardware", return_value=hardware()):
            self.assertEqual(second_hub.inventory(), [saved])
        self.assertTrue(second_hub.remove(saved["id"])["removed"])
        self.assert_no_files()

    def test_comfyui_checkpoint_routes_to_its_own_directory(self):
        item = self.lookup(
            snapshot(sibling("image.safetensors", SAFE), pipeline_tag="text-to-image")
        )[0]
        saved = self.transfer(item, SAFE)
        self.assertEqual(Path(saved["path"]), self.root / "checkpoints" / item["local_name"])
        with self.assertRaisesRegex(ValueError, "GGUF"):
            self.hub.start(saved["id"])

    def test_direct_image_verification_progress_and_cancel(self):
        item = self.lookup(
            snapshot(sibling("image.safetensors", SAFE), pipeline_tag="text-to-image")
        )[0]
        saved = self.transfer(item, SAFE)
        progress = []
        with patch.object(m, "_tool", return_value=Path("/trusted/sd-cli")):
            with self.hub.image_model(saved["id"], lambda: False, progress.append) as loaded:
                self.assertEqual(loaded[1], Path(saved["path"]))
            self.assertEqual(progress[-1], 100)
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                with self.hub.image_model(saved["id"], lambda: True):
                    self.fail("Cancelled job must not load the checkpoint.")
            Path(saved["path"]).write_bytes(SAFE[:-1] + b"x")
            progress.clear()
            with self.assertRaisesRegex(ValueError, "changed"):
                with self.hub.image_model(saved["id"], lambda: False, progress.append):
                    self.fail("Changed file must not be loaded.")
            self.assertNotIn(100, progress)

    def test_no_duplicate_installs_or_unknown_ids(self):
        item = self.lookup()[0]
        self.transfer(item)
        with patch.object(m, "_open") as network:
            for value in (item["id"], "c" * 64, "../secret", None):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    self.hub.download(value, Mock(), lambda: False)
        network.assert_not_called()

    def test_disk_guard_and_check_metadata_again_before_write(self):
        item = self.lookup()[0]
        self.hw.return_value = hardware(disk=100)
        with patch.object(m, "_open") as network, self.assertRaisesRegex(ValueError, "disk"):
            self.hub.download(item["id"], Mock(), lambda: False)
        network.assert_not_called()
        self.assert_no_files()

    def test_length_hash_magic_and_cleanup(self):
        item = self.lookup()[0]
        for body in (GGUF[:-1], GGUF + b"x", GGUF[:-1] + b"x", b"BAD!" + GGUF[4:], b""):
            with self.subTest(length=len(body)), self.assertRaises(ValueError):
                self.transfer(item, body)
            self.assert_no_files()
        with self.assertRaisesRegex(ValueError, "length"):
            self.transfer(item, GGUF, **{"Content-Length": "12345"})
        self.assert_no_files()

    def test_fetch_cancelled_before_first_byte_cleans_empty_part_file(self):
        item = self.lookup()[0]
        stop = []
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            self.transfer(
                item, progress=lambda n, total: stop.append(n), cancelled=lambda: bool(stop)
            )
        self.assertEqual(stop, [0])
        self.assert_no_files()

    def test_manifest_failure_rolls_back_install(self):
        item = self.lookup()[0]
        with (
            patch.object(m, "_write_private", side_effect=OSError),
            self.assertRaises(RuntimeError),
        ):
            self.transfer(item)
        self.assert_no_files()

    def test_transfer_does_not_replace_a_file_created_while_downloading(self):
        item = self.lookup()[0]
        target = self.root / item["category"] / item["local_name"]

        def during_transfer(current, total):
            if current == total:
                target.write_bytes(b"already here")

        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.transfer(item, progress=during_transfer)
        self.assertEqual(target.read_bytes(), b"already here")
        self.assertEqual(list(self.root.rglob("*.part")), [])

    def test_manifest_cannot_supply_a_new_path(self):
        entry = self.transfer(self.lookup()[0])
        manifest = self.hub._manifest(entry["id"])
        data = json.loads(manifest.read_text())
        data["file"] = "../outside.gguf"
        manifest.write_text(json.dumps(data))
        self.assertEqual(self.hub.inventory(), [])
        with self.assertRaises(ValueError):
            self.hub.remove(entry["id"])
        self.assertTrue(Path(entry["path"]).exists())

    @unittest.skipIf(os.name == "nt", "Windows symlinks can require additional privileges")
    def test_storage_link_rejected(self):
        item = self.lookup()[0]
        folder = self.root / "gguf"
        folder.rmdir()
        folder.symlink_to(self.root.parent)
        with self.assertRaisesRegex(ValueError, "link"):
            self.transfer(item)

    def test_tamper_detection_before_start(self):
        saved = self.transfer(self.lookup()[0])
        Path(saved["path"]).write_bytes(GGUF[:-1] + b"1")
        with (
            patch.object(m, "_tool", return_value=Path("/trusted/llama-server")),
            patch.object(subprocess, "Popen") as spawn,
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            self.hub.start(saved["id"])
        spawn.assert_not_called()

    def mock_runner(self):
        exe = self.root.parent / "trusted" / "llama-server"
        self.enterContext(patch.object(m, "_tool", return_value=exe))
        self.enterContext(patch.object(m.socket, "socket"))
        spawn = self.enterContext(patch.object(m.subprocess, "Popen"))
        spawn.return_value.poll.return_value = None
        return spawn

    def test_one_token_test_and_key_lifecycle(self):
        saved = self.transfer(self.lookup()[0])
        spawn = self.mock_runner()
        reply = b'{"choices":[{"message":{"content":"hello"}}],"usage":{"completion_tokens":1}}'
        responses = [(200, b"{}"), (401, b"{}"), (200, reply)]
        with patch.object(m, "_llama_request", side_effect=responses) as probe:
            result = self.hub.start(saved["id"])
        key = self.hub.local_key()
        self.assertEqual(result["status"], "tested")
        self.assertNotIn(key, json.dumps(self.hub.running()))
        self.assertEqual(probe.call_args.args[2]["max_tokens"], 1)
        self.assertEqual(probe.call_args.args[3], key)
        args = spawn.call_args.args[0]
        self.assertNotIn(key, repr(spawn.call_args))
        self.assertIn("--api-key-file", args)
        self.assertFalse(Path(args[args.index("--api-key-file") + 1]).exists())
        self.assertEqual(args[args.index("--host") + 1], "127.0.0.1")
        self.assertIn("--offline", args)
        self.assertIn("--no-webui", args)
        self.assertFalse(spawn.call_args.kwargs["shell"])
        with self.assertRaisesRegex(RuntimeError, "Stop"):
            self.hub.remove(saved["id"])
        # Ordinary chat keeps one managed model. A second start leaves it running.
        with self.assertRaisesRegex(RuntimeError, "Stop the current chat model first"):
            self.hub.start("f" * 64)
        spawn.assert_called_once()
        self.assertEqual(self.hub.running()["id"], saved["id"])
        self.hub.stop()
        spawn.return_value.terminate.assert_called_once()
        with self.assertRaises(RuntimeError):
            self.hub.local_key()

    def test_unauthenticated_runner_is_stopped_and_key_deleted(self):
        saved = self.transfer(self.lookup()[0])
        spawn = self.mock_runner()
        with (
            patch.object(m, "_llama_request", return_value=(200, b"{}")),
            self.assertRaisesRegex(RuntimeError, "authentication"),
        ):
            self.hub.start(saved["id"])
        self.assertIsNone(self.hub.running())
        self.assertEqual(list(self.root.glob("*.key")), [])
        spawn.return_value.terminate.assert_called_once()

    def test_failed_test_stops_process(self):
        saved = self.transfer(self.lookup()[0])
        spawn = self.mock_runner()
        with (
            patch.object(m, "_smoke_test", side_effect=RuntimeError("cancelled")),
            self.assertRaisesRegex(RuntimeError, "cancelled"),
        ):
            self.hub.start(saved["id"])
        self.assertIsNone(self.hub.running())
        self.assertEqual(list(self.root.glob("*.key")), [])
        spawn.return_value.terminate.assert_called_once()

    def test_empty_response_is_not_a_successful_model_test(self):
        saved = self.transfer(self.lookup()[0])
        spawn = self.mock_runner()
        answers = [(200, b"{}"), (401, b"{}"), (200, b'{"choices":[{}]}')]
        with (
            patch.object(m, "_llama_request", side_effect=answers),
            self.assertRaisesRegex(RuntimeError, "one-token"),
        ):
            self.hub.start(saved["id"])
        self.assertIsNone(self.hub.running())
        spawn.return_value.terminate.assert_called_once()

    def test_env_and_relative_executable_rules(self):
        keys = {
            "OPENAI_API_KEY": "private",
            "HTTPS_PROXY": "private",
            "LLAMA_ARG_TOOLS": "all",
            "LD_LIBRARY_PATH": "private",
            "DYLD_LIBRARY_PATH": "private",
            "APP_SECRET": "private",
        }
        with patch.dict(os.environ, {**keys, "PATH": os.pathsep.join([".", "", str(Path.cwd())])}):
            self.assertIsNone(m._tool("llama-server"))
            self.assertEqual(list(m._tool_dirs()), [])
            self.assertTrue(set(keys).isdisjoint(m._environment()))

    def test_frozen_build_prefers_its_bundled_runtime(self):
        runtime = self.root.parent / "runtime"
        runtime.mkdir()
        binary = runtime / ("llama-server.exe" if os.name == "nt" else "llama-server")
        binary.write_bytes(b"test")
        binary.chmod(0o700)
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", str(self.root.parent), create=True),
            patch.object(m, "_tool_dirs", return_value=[]),
        ):
            self.assertEqual(m._tool("llama-server"), binary)

    def test_older_macs_do_not_offer_incompatible_bundled_image_engine(self):
        diffusion = self.root.parent / "diffusion"
        diffusion.mkdir()
        binary = diffusion / ("sd-cli.exe" if os.name == "nt" else "sd-cli")
        binary.write_bytes(b"test")
        binary.chmod(0o700)
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", str(self.root.parent), create=True),
            patch.object(sys, "platform", "darwin"),
            patch.object(m, "_tool_dirs", return_value=[]),
            patch.object(m.platform, "mac_ver") as version,
            patch.object(m.platform, "machine", return_value="arm64") as architecture,
        ):
            version.return_value = ("15.7", (), "")
            self.assertIsNone(m._tool("sd-cli"))
            version.return_value = ("26.0", (), "")
            self.assertEqual(m._tool("sd-cli"), binary)
            architecture.return_value = "x86_64"
            self.assertIsNone(m._tool("sd-cli"))
            self.assertIsNone(m._tool("llama-server"))


if __name__ == "__main__":
    unittest.main()
