from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile
import json

import bambu
import os
import subprocess
from examples.box import box
from printing import mesh, write_3mf


class TestBambu(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.config = root / "studio.conf"
        self.prefs = root / "settings.json"
        self.bundled = root / "profiles"
        self.app = root / "Studio"
        self.app.touch()
        self.profile = dict(
            machine="Test 0.4",
            process="Standard",
            filament="PLA",
            plate="Textured PEI Plate",
        )
        for kind in ("machine", "process", "filament"):
            folder = self.bundled / kind
            folder.mkdir(parents=True)
            (folder / "test.json").write_text(
                json.dumps(
                    dict(
                        instantiation="true",
                        name=self.profile[kind],
                        nozzle_diameter=["0.4"],
                        printer_model="Test",
                        compatible_printers=["Test 0.4"],
                    )
                )
            )
        self.config.write_text(
            json.dumps(
                dict(
                    presets=dict(
                        machine="Test 0.4",
                        process="Standard",
                        filaments=["PLA", "PETG"],
                    ),
                    user_bed_type_list={"Test 0.4": "Textured PEI Plate"},
                )
            )
        )
        self.enterContext(
            patch.multiple(
                bambu,
                ROOT=self.bundled,
                PREFS=self.prefs,
                CONFIG=self.config,
                STUDIO=self.app,
            )
        )
        bambu.catalog.cache_clear()
        self.addCleanup(bambu.catalog.cache_clear)

    def test_detect_override_and_missing_app(self):
        self.assertEqual(bambu.settings()["detected"], self.profile)
        self.assertEqual(bambu.settings()["format"], "bambu")
        self.assertFalse(self.prefs.exists())
        override = dict(self.profile, plate="High Temp Plate")
        bambu.remember("bambu", override)
        bambu.remember("stl", None)
        self.assertEqual(bambu.settings()["profile"], override)
        self.assertEqual(bambu.settings()["format"], "stl")
        with self.assertRaises(ValueError):
            bambu.remember("bambu", dict(self.profile, filament="../fake"))
        self.assertEqual(bambu.settings()["profile"], override)
        bambu.remember("bambu", override)
        self.app.unlink()
        self.assertEqual(bambu.settings()["format"], "3mf")

    def test_reject_wrong_preset_or_missing_part(self):
        path = self.bundled / "test.3mf"
        with ZipFile(path, "w") as z:
            z.writestr(
                "Metadata/project_settings.config",
                json.dumps(
                    dict(
                        printer_settings_id="Test 0.4",
                        printer_model="Test",
                        nozzle_diameter=["0.4"],
                        curr_bed_type=self.profile["plate"],
                        print_settings_id="Standard",
                        filament_settings_id=["PLA"],
                    )
                ),
            )
            z.writestr(
                "Metadata/model_settings.config",
                '<config><object id="2"><metadata key="name" value="box"/></object><plate><model_instance><metadata key="object_id" value="2"/></model_instance></plate></config>',
            )
        machine = bambu.catalog()[0]["Test 0.4"]
        bambu.verify(path, self.profile, machine, ["box"])
        with self.assertRaisesRegex(ValueError, "part list"):
            bambu.verify(path, self.profile, machine, ["box", "lid"])
        with self.assertRaisesRegex(ValueError, "curr_bed_type"):
            bambu.verify(path, dict(self.profile, plate="Cool Plate"), machine, ["box"])

        folder = self.bundled / "machine"
        child = folder / "test.json"
        child.write_text(
            json.dumps(dict(json.loads(child.read_text()), inherits="base"))
        )
        (folder / "base.json").write_text(
            json.dumps(dict(printable_area=["0x0", "256x0", "256x256", "0x256"]))
        )
        with self.assertRaisesRegex(ValueError, "printable_area"):
            bambu.verify(path, self.profile, machine, ["box"])


@skipUnless(
    os.environ.get("MODEL_VIEW_TEST_BAMBU") == "1", "Optional Studio round trip"
)
class TestStudioRoundTrip(TestCase):
    def test_reopen_without_overrides(self):
        profile = bambu.settings()["profile"]
        parts = [
            (name, mesh(name, box()["shapes"]["box"], angle))
            for name, angle in (("first", 0), ("second", 90))
        ]
        names = [part[0] for part in parts]
        with TemporaryDirectory() as tmp:
            source, result = Path(tmp) / "native.3mf", Path(tmp) / "reopened.3mf"
            with source.open("wb") as f:
                bambu.convert(f, parts, names, profile, write_3mf)
            subprocess.run(
                [
                    str(bambu.STUDIO),
                    "--arrange",
                    "0",
                    "--orient",
                    "0",
                    "--export-3mf",
                    str(result),
                    str(source),
                ],
                check=True,
                cwd=tmp,
                capture_output=True,
                timeout=90,
            )
            bambu.verify(result, profile, bambu.catalog()[0][profile["machine"]], names)

    def test_disposable_slice(self):
        from history import Store
        from uuid import uuid4
        with TemporaryDirectory() as tmp:
            store = Store(tmp)
            try:
                model = store.bind(str(uuid4()))
                pair = box()
                pair["instances"]["second"] = dict(shape="box", origin=[50,0,0], yaw=90)
                store.save(model, 0, "Fixture", "Pair", b"fixture", json.dumps(pair).encode())
                before = store.status(model)
                from printing import export
                retained = []
                result = bambu.slice_check(store, model, 1, retain=lambda *pair: retained.append(pair))
                self.assertCountEqual([n for p in result["plates"] for n in p["parts"]], result["parts"])
                self.assertEqual(len(result["geometry"]["parts"]), 2)
                saved = export(store, model, 1, "bambu", None, tmp, result["profile"], checked=retained[0])
                self.assertEqual(Path(saved["path"]).read_bytes(), retained[0][0])
                with ZipFile(saved["path"]) as z:
                    self.assertFalse(any(name.endswith(".gcode") for name in z.namelist()))
                with self.assertRaises(ValueError):
                    export(store, model, 1, "bambu", ["block"], tmp, result["profile"], checked=retained[0])
                self.assertCountEqual(result["parts"], ["block", "second"])
                self.assertTrue(all(p["grams"] > 0 and p["seconds"] > 0 for p in result["plates"]))
                self.assertEqual(store.status(model), before)
            finally:
                store.db.close()
