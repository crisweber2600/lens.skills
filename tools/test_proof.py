"""Isolated tests for Lens proof bindings, separate from the real journey trial."""

import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".agents/skills/lens-flow/scripts"))
import proof


class ProofTest(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        before = Path.cwd()
        self.addCleanup(os.chdir, before)
        os.chdir(Path(project.name).resolve())
        self.folder = Path(".lens/topic/journeys/setup")
        (self.folder / "evidence").mkdir(parents=True)
        (self.folder / "prototype.md").write_text("Register the selected checkout.", encoding="utf-8")
        self.plan = {
            "journey": dict(id="setup", revision="123", prototype="prototype.md", recording="transcript"),
            "examples": {
                "success": dict(then="Selected checkout is saved", observe="Reopen the map"),
                "boundary": dict(then="Foreign checkout is rejected", observe="Read exact rejection"),
            },
        }
        self.fingerprint = "a" * 64
        self.source = Path("subject.py")
        self.source.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "if sys.argv[1] == 'success':\n"
            "    Path('map.txt').write_text('approved checkout')\n"
            "    print('Saved')\n"
            "else:\n"
            "    print('Selection rejected')\n",
            encoding="utf-8",
        )
        parser = argparse.ArgumentParser()
        proof.add_commands(parser.add_subparsers(dest="action", required=True))
        self.parse = parser.parse_args

    def hashes(self, folder, paths):
        return {name: proof.checksum(Path(name.removeprefix("repo:registered:")).read_bytes())
                for name in paths}

    def descriptor(self, name):
        return dict(path=name, sha256=proof.checksum((self.folder / name).read_bytes()))

    def manifest(self, name, data):
        path = self.folder / name
        path.write_bytes(proof.encoded(data))
        return name

    def command(self, action, *arguments):
        args = self.parse([action, "topic", *arguments])
        output = io.StringIO()
        with redirect_stdout(output):
            verified = proof.run(args, self.folder, self.plan, self.fingerprint, self.hashes)
        return verified, output.getvalue()

    def check(self, case, exit_override=None, snapshot=False):
        started = datetime.now(timezone.utc).isoformat()
        if snapshot:
            (self.folder / "evidence/before.txt").write_bytes(Path("map.txt").read_bytes())
        command = [sys.executable, "-B", str(self.source), case]
        run = uuid.uuid4().hex
        result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                env=dict(os.environ, LENS_PROOF_RUN=run))
        end = datetime.now(timezone.utc).isoformat()
        if snapshot:
            (self.folder / "evidence/after.txt").write_bytes(Path("map.txt").read_bytes())
        receipt = dict(run=run, case=case, cwd=str(Path.cwd()), brief=self.fingerprint,
                       command=command, started=started, finished=end,
                       exit=result.returncode if exit_override is None else exit_override,
                       output=result.stdout, sources=self.hashes(self.folder, [str(self.source)]))
        self.manifest(f"{case}.json", receipt)
        return receipt

    def capture(self, file, run, text):
        name = f"evidence/{file}"
        (self.folder / name).write_text(f"LENS_PROOF_RUN={run}\n{text}\n", encoding="utf-8")
        return self.descriptor(name)

    def observation(self, receipt, capture=None):
        case, run = receipt["case"], receipt["run"]
        if capture is None:
            readback = Path("map.txt").read_text("utf-8")
            capture = self.capture(f"{case}-{run}.txt", run, f"Observed map after {case}: {readback}")
        return dict(run=run, observer="Runner", capture=capture,
                    entry=f"Ran subject.py {case}", outcome=receipt["output"].strip(),
                    downstream="Reopened map.txt and read the approved checkout")

    def attest(self, receipt, supporting=()):
        case = receipt["case"]
        observed = self.observation(receipt)
        if supporting:
            observed["supporting"] = list(supporting)
        name = self.manifest(f"evidence/{case}.json", observed)
        verified, output = self.command("attest", case, name)
        self.assertFalse(verified)
        return output.strip().split()[-1]

    def prepare(self, unchanged_evidence=False):
        success = self.check("success")
        checks = {"success": dict(observation=self.attest(success), finding="Map contains approved checkout only")}
        boundary = self.check("boundary", snapshot=unchanged_evidence)
        supporting = []
        if unchanged_evidence:
            supporting = [self.descriptor(f"evidence/{point}.txt") for point in ("before", "after")]
        checks["boundary"] = dict(observation=self.attest(boundary, supporting),
                                  finding="Exact selection error and map unchanged")
        recording = self.capture(f"journey-{success['run']}.txt", success["run"],
                                 "Opened the selection, chose the checkout, saved and reopened the map.")
        return dict(reviewer="Reviewer", checks=checks, accepted=True,
                    disposition="No unresolved issues", alignment="Same selection and save as the accepted version",
                    prototype=self.descriptor("prototype.md"),
                    recording=dict(recording, kind="transcript", run=success["run"],
                                   review="Read the complete selection, save and map readback"))

    def test_finish_and_report_revalidate_sources(self):
        review = self.manifest("evidence/review.json", self.prepare())
        verified, output = self.command("finish", review)
        self.assertTrue(verified)
        self.assertIn("Verified setup revision 123", output)
        self.assertIn("Selected checkout is saved", self.command("report")[1])
        self.assertTrue(self.command("finish", review)[0])
        self.source.write_text("print('unrelated build')", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "current fingerprints"):
            self.command("report")

    def test_finish_allows_equal_before_and_after_snapshots(self):
        review = self.manifest("evidence/review.json", self.prepare(unchanged_evidence=True))
        self.assertTrue(self.command("finish", review)[0])

    def test_corrected_review_can_retry_after_interrupted_publication(self):
        review = self.prepare()
        name = self.manifest("evidence/review.json", review)
        write = proof.write

        def interrupt(folder, filename, data):
            if filename.startswith("verified-") and filename.endswith(".json"):
                raise OSError("simulated interruption before publication")
            write(folder, filename, data)

        with patch.object(proof, "write", interrupt):
            with self.assertRaisesRegex(OSError, "simulated interruption"):
                self.command("finish", name)
        with self.assertRaisesRegex(FileNotFoundError, "independent review"):
            self.command("report")
        review["checks"]["boundary"]["finding"] = "Reviewed exact rejection and unchanged map."
        self.assertTrue(self.command("finish", self.manifest(name, review))[0])
        self.assertIn(review["checks"]["boundary"]["finding"], self.command("report")[1])

    def test_journey_option_is_available_on_proof_commands(self):
        for action, arguments in (("attest", ["success", "evidence/case.json"]),
                                  ("finish", ["evidence/review.json"]), ("report", [])):
            with self.subTest(action=action):
                args = self.parse([action, "topic", "--journey", "setup", *arguments])
                self.assertEqual(args.journey, "setup")

    def test_latest_failure_preserves_observation_but_cannot_finish(self):
        review = self.manifest("evidence/review.json", self.prepare())
        self.command("finish", review)
        old = set((self.folder / "verification").iterdir())
        self.check("boundary", exit_override=1)
        self.assertEqual(old, set((self.folder / "verification").iterdir()))
        with self.assertRaisesRegex(ValueError, "current successful command"):
            self.command("report")
        with self.assertRaisesRegex(ValueError, "current successful command"):
            self.command("finish", review)

    def test_copying_receipt_stdout_with_marker_is_not_readback(self):
        receipt = self.check("success")
        capture = self.capture("stdout.txt", receipt["run"], receipt["output"])
        name = self.manifest("evidence/observation.json", self.observation(receipt, capture))
        with self.assertRaisesRegex(ValueError, "stdout alone"):
            self.command("attest", "success", name)

    def test_rejects_capture_from_earlier_run_or_case(self):
        old = self.check("success")
        old_capture = self.observation(old)["capture"]
        for case in ("success", "boundary"):
            with self.subTest(case=case):
                receipt = self.check(case)
                os.utime(self.folder / old_capture["path"], None)
                name = self.manifest("evidence/copied.json", self.observation(receipt, old_capture))
                with self.assertRaisesRegex(ValueError, "exact current run marker"):
                    self.command("attest", case, name)

    def test_rejects_changed_or_undated_evidence(self):
        receipt = self.check("success")
        observation = self.observation(receipt)
        path = self.folder / observation["capture"]["path"]
        original_times = path.stat()
        name = self.manifest("evidence/observation.json", observation)
        os.utime(path, (10, 10))
        with self.assertRaisesRegex(ValueError, "predates"):
            self.command("attest", "success", name)
        os.utime(path, ns=(original_times.st_atime_ns, original_times.st_mtime_ns))
        path.write_text("unexpected revision", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            self.command("attest", "success", name)

    def test_rejects_missing_review_same_observer_and_stale_prototype(self):
        review = self.prepare()
        name = "evidence/review.json"
        checks = review.pop("checks")
        with self.assertRaisesRegex(ValueError, "reviewed cases"):
            self.command("finish", self.manifest(name, review))
        review["checks"] = checks
        review["reviewer"] = "runner"
        with self.assertRaisesRegex(ValueError, "must be different"):
            self.command("finish", self.manifest(name, review))
        review["reviewer"] = "Reviewer"
        (self.folder / "prototype.md").write_text("Changed prototype", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "current prototype"):
            self.command("finish", self.manifest(name, review))

    def test_rejects_topic_copy_even_with_identical_bytes(self):
        self.command("finish", self.manifest("evidence/review.json", self.prepare()))
        shutil.copytree(self.folder.parent.parent, Path(".lens/other"))
        self.folder = Path(".lens/other/journeys/setup")
        with self.assertRaisesRegex(ValueError, "different scope"):
            self.command("report")

    def test_rejects_reused_recording_even_after_touch_and_relabel(self):
        # Use a container stub solely to test the local byte-replay gate.
        # Semantic playback and authenticity must be checked by the independent reviewer.
        review = self.prepare()
        self.plan["journey"]["recording"] = "video"
        path = "evidence/journey.mp4"
        with (self.folder / path).open("wb") as stream:
            for tag, payload in ((b"ftyp", b"mp42\0\0\0\0"), (b"moov", b"stub"), (b"mdat", b"stub")):
                stream.write((len(payload) + 8).to_bytes(4, "big") + tag + payload)
        review["recording"].update(self.descriptor(path), kind="video", marker_at="00:00:01")
        self.command("finish", self.manifest("evidence/review.json", review))
        success = self.check("success")
        review["checks"]["success"]["observation"] = self.attest(success)
        os.utime(self.folder / path, None)
        review["recording"]["run"] = success["run"]
        with self.assertRaisesRegex(ValueError, "already supports another"):
            self.command("finish", self.manifest("evidence/new-review.json", review))

    def test_rejects_renamed_or_truncated_video(self):
        review = self.prepare()
        self.plan["journey"]["recording"] = "video"
        path = "evidence/journey.mp4"
        (self.folder / path).write_bytes(b"\x00\x00\x00\x20ftyp")
        review["recording"].update(self.descriptor(path), kind="video", marker_at="00:00:01")
        with self.assertRaisesRegex(ValueError, "Invalid or truncated MP4"):
            self.command("finish", self.manifest("evidence/review.json", review))

    def test_rejects_links_and_other_topic_paths(self):
        receipt = self.check("success")
        observation = self.observation(receipt)
        capture = self.folder / observation["capture"]["path"]
        other = Path(".lens/elsewhere") / capture.name
        other.parent.mkdir()
        capture.rename(other)
        name = self.manifest("evidence/observation.json", observation)
        try:
            capture.symlink_to(other.resolve())
        except OSError:
            pass
        else:
            with self.assertRaisesRegex(ValueError, "Links and reparse points"):
                self.command("attest", "success", name)
            capture.unlink()
        os.link(other, capture)
        with self.assertRaisesRegex(ValueError, "local regular file"):
            self.command("attest", "success", name)
        observation["capture"]["path"] = "../../../elsewhere/" + capture.name
        with self.assertRaisesRegex(ValueError, "Unsafe topic-relative filename"):
            self.command("attest", "success", self.manifest(name, observation))

    def test_plain_topic_uses_reviewed_legacy_recording_exception(self):
        self.folder = Path(".lens/ordinary")
        (self.folder / "evidence").mkdir(parents=True)
        (self.folder / "prototype.md").write_text("Fixture unused by ordinary topics.", encoding="utf-8")
        del self.plan["journey"]
        self.plan["proof"] = dict(recording="transcript")
        review = self.prepare()
        del review["prototype"]
        verified, output = self.command("finish", self.manifest("evidence/review.json", review))
        self.assertTrue(verified)
        self.assertIn("Verified ordinary revision", output)

    def test_registered_source_locator_uses_source_resolver(self):
        receipt = self.check("success")
        watched = ["repo:registered:subject.py"]
        receipt["sources"] = self.hashes(self.folder, watched)
        self.manifest("success.json", receipt)
        self.attest(receipt)
        self.source.write_text("print('different source')", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "current fingerprints"):
            self.attest(receipt)


if __name__ == "__main__":
    unittest.main()
