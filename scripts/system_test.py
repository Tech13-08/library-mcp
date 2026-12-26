"""Interactive end-to-end system test through the real CLI"""

import argparse
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
KNOWN_SLUG = "glendale-public-library"
UNKNOWN_SLUG = "cerritos-library"
UNKNOWN_TEMPLATE = "innovative"
QUERY = "Steelheart"
AVAILABILITY_RE = re.compile(
    r"available|check shelf|on shelf|checked out|due|copies|unlimited",
    re.IGNORECASE,
)
SABOTAGE_MARKER = "ZZZ_NOT_A_STATUS"
SABOTAGE_INSTRUCTION = f"""

SYSTEM TEST ONLY, OVERRIDE FOR FIRST DRAFT:
Intentionally make exactly one mistake so the repair flow gets tested.
Set the availability field pattern to exactly ({SABOTAGE_MARKER}).
Keep every other part of the config correct.
Output only YAML.
"""


class SystemTestFailure(Exception):
    """Failure with the step and command that caused it"""

    def __init__(self, step, detail, command=None):
        super().__init__(detail)
        self.step = step
        self.detail = detail
        self.command = command


@dataclass
class MovedFile:
    """Original file moved into temp backup"""

    source: Path
    backup: Path
    kind: str


class SystemTest:
    """Remove two libraries, rebuild them through CLI, verify search"""

    def __init__(self, attempts, assume_yes):
        self.attempts = attempts
        self.assume_yes = assume_yes
        self.temp_dir = None
        self.moved = []
        self.moved_config_slugs = set()
        self.draft_backup_done = False
        self.names = {}
        self.urls = {}
        self.start = time.time()

    @property
    def known_config(self):
        return ROOT / "library_configs" / f"{KNOWN_SLUG}.yaml"

    @property
    def unknown_config(self):
        return ROOT / "library_configs" / f"{UNKNOWN_SLUG}.yaml"

    @property
    def unknown_template(self):
        return ROOT / "library_templates" / f"{UNKNOWN_TEMPLATE}.yaml"

    @property
    def draft_artifacts(self):
        return [
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.prompt.txt",
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.yaml",
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.repair.txt",
        ]

    def preflight(self):
        """Check required files and read names and search URLs"""
        required = [
            ROOT / "src" / "cli.py",
            self.known_config,
            self.unknown_config,
            self.unknown_template,
        ]
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise SystemTestFailure("preflight", f"missing required files: {missing}")
        for slug, path in [
            (KNOWN_SLUG, self.known_config),
            (UNKNOWN_SLUG, self.unknown_config),
        ]:
            raw = yaml.safe_load(path.read_text())
            self.names[slug] = raw["name"]
            url_template = raw["tools"]["search_catalog"]["url_template"]
            self.urls[slug] = url_template.replace("{query}", QUERY)
        print("System test plan:")
        print(f"  known system: remove {KNOWN_SLUG} config, rebuild from template")
        print(
            f"  unknown system: remove {UNKNOWN_SLUG} config and "
            f"{UNKNOWN_TEMPLATE} template, rebuild through LLM prompt "
            "with forced first-draft repair"
        )
        print("  verify: CLI search both libraries, CLI list both libraries")
        print("  success: keep regenerated configs, restore template, delete backup")
        print("  failure: remove generated files, restore originals, delete backup")
        if not self.assume_yes:
            answer = input("Type yes to start: ").strip().lower()
            if answer != "yes":
                raise SystemTestFailure("preflight", "user did not confirm start")

    def move_to_backup(self, source, kind):
        """Move one original file into temp backup"""
        if not source.exists():
            return
        backup = self.temp_dir / source.relative_to(ROOT)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(backup))
        self.moved.append(MovedFile(source, backup, kind))

    def backup_originals(self):
        """Move test configs, template, and old draft files into temp folder"""
        self.temp_dir = Path(tempfile.mkdtemp(prefix="library-mcp-system-test-"))
        print(f"\nBackup folder: {self.temp_dir}")
        self.move_to_backup(self.known_config, "config")
        self.moved_config_slugs.add(KNOWN_SLUG)
        self.move_to_backup(self.unknown_config, "config")
        self.moved_config_slugs.add(UNKNOWN_SLUG)
        self.move_to_backup(self.unknown_template, "template")
        for path in self.draft_artifacts:
            self.move_to_backup(path, "draft")
        self.draft_backup_done = True
        for moved in self.moved:
            print(f"  moved {moved.source.relative_to(ROOT)}")

    def run_cli(self, step, *args, check=True):
        """Run one CLI command and print its output"""
        command = [sys.executable, "-m", "src.cli", *args]
        display = shlex.join(["uv", "run", "python", "-m", "src.cli", *args])
        print(f"\n[{step}] $ {display}")
        result = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        if result.stdout.strip():
            print(result.stdout.rstrip())
        if result.stderr.strip():
            print(result.stderr.rstrip(), file=sys.stderr)
        if check and result.returncode != 0:
            raise SystemTestFailure(
                step,
                f"command exited with code {result.returncode}",
                display,
            )
        return result

    def assert_contains(self, step, text, needle):
        """Fail with step context when expected output is missing"""
        if needle not in text:
            raise SystemTestFailure(step, f"output did not contain {needle!r}")

    def ask_user(self, step, message):
        """Wait for user to finish manual LLM copy and paste step"""
        print(f"\n{message}")
        answer = input("Press Enter when done, or type q to abort: ").strip().lower()
        if answer == "q":
            raise SystemTestFailure(step, "user aborted manual LLM step")

    def test_known_system(self):
        """Rebuild Glendale from existing BiblioCommons template"""
        result = self.run_cli(
            "known-system setup",
            "setup",
            self.names[KNOWN_SLUG],
            self.urls[KNOWN_SLUG],
        )
        self.assert_contains("known-system setup", result.stdout, "detected: bibliocommons")
        self.assert_contains("known-system setup", result.stdout, "model calls: 0")
        if not self.known_config.exists():
            raise SystemTestFailure(
                "known-system setup", f"config was not created: {self.known_config}"
            )

    def test_unknown_system(self):
        """Rebuild Cerritos through prompt, draft, save, and repair loop"""
        self.run_cli(
            "unknown-system prompt",
            "prompt",
            self.names[UNKNOWN_SLUG],
            self.urls[UNKNOWN_SLUG],
        )
        prompt_path, draft_path, repair_path = self.draft_artifacts
        if not prompt_path.exists() or not draft_path.exists():
            raise SystemTestFailure(
                "unknown-system prompt",
                f"prompt or draft missing: {prompt_path}, {draft_path}",
            )
        prompt_text = prompt_path.read_text()
        if SABOTAGE_MARKER not in prompt_text:
            prompt_path.write_text(prompt_text.rstrip() + SABOTAGE_INSTRUCTION)
        print("Injected forced-repair instruction into first prompt")
        self.ask_user(
            "unknown-system prompt",
            "Copy this whole prompt file into an LLM, including the "
            "SYSTEM TEST ONLY block at the end:\n"
            f"  {prompt_path}\n"
            "Paste the YAML it returns over this draft file:\n"
            f"  {draft_path}\n"
            "First draft should intentionally fail save so repair prompt is forced",
        )
        for attempt in range(1, self.attempts + 1):
            while (
                not draft_path.exists()
                or "TODO" in draft_path.read_text()
                or (attempt == 1 and SABOTAGE_MARKER not in draft_path.read_text())
            ):
                self.ask_user(
                    "unknown-system draft",
                    "Draft still missing, contains TODO, or first draft is missing "
                    f"the forced {SABOTAGE_MARKER} availability pattern. "
                    "Paste completed YAML over:\n"
                    f"  {draft_path}",
                )
            result = self.run_cli(
                f"unknown-system save attempt {attempt}",
                "save",
                str(draft_path.relative_to(ROOT)),
                check=False,
            )
            if result.returncode == 0:
                if attempt == 1:
                    raise SystemTestFailure(
                        "unknown-system repair",
                        "first save passed, forced repair prompt was not exercised",
                    )
                if not self.unknown_config.exists():
                    raise SystemTestFailure(
                        "unknown-system save",
                        f"save passed but config missing: {self.unknown_config}",
                    )
                print(
                    f"Unknown-system config saved on attempt {attempt} after forced repair prompt"
                )
                return
            if attempt == self.attempts:
                raise SystemTestFailure(
                    "unknown-system save",
                    f"save failed after {self.attempts} attempts",
                    f"uv run python -m src.cli save {draft_path.relative_to(ROOT)}",
                )
            if not repair_path.exists():
                raise SystemTestFailure(
                    "unknown-system repair",
                    f"save failed and repair prompt was not created: {repair_path}",
                )
            if attempt == 1:
                repair_text = repair_path.read_text()
                if SABOTAGE_MARKER not in repair_text:
                    raise SystemTestFailure(
                        "unknown-system repair",
                        "repair prompt does not contain forced sabotage marker",
                    )
                print("Forced repair prompt verified")
            self.ask_user(
                "unknown-system repair",
                "Save failed. Copy this repair prompt into the LLM:\n"
                f"  {repair_path}\n"
                "Paste corrected YAML over this draft file:\n"
                f"  {draft_path}",
            )

    def test_search_and_list(self):
        """Verify regenerated libraries through CLI search and list"""
        for slug in [KNOWN_SLUG, UNKNOWN_SLUG]:
            result = self.run_cli(f"search {slug}", "search", slug, QUERY)
            self.assert_contains(f"search {slug}", result.stdout, QUERY)
            if not AVAILABILITY_RE.search(result.stdout):
                raise SystemTestFailure(
                    f"search {slug}",
                    "search output had no recognizable availability value",
                )
        result = self.run_cli("list libraries", "list")
        self.assert_contains("list libraries", result.stdout, KNOWN_SLUG)
        self.assert_contains("list libraries", result.stdout, UNKNOWN_SLUG)

    def restore_moved(self, kinds):
        """Restore moved files of selected kinds from temp backup"""
        remaining = []
        for moved in reversed(self.moved):
            if moved.kind not in kinds:
                remaining.append(moved)
                continue
            moved.source.parent.mkdir(parents=True, exist_ok=True)
            if moved.source.exists():
                moved.source.unlink()
            shutil.move(str(moved.backup), str(moved.source))
            print(f"Restored {moved.source.relative_to(ROOT)}")
        self.moved = list(reversed(remaining))

    def delete_temp(self):
        """Delete temp backup after restore work is complete"""
        if self.temp_dir and self.temp_dir.exists():
            shutil.rmtree(self.temp_dir)
            print(f"Deleted backup folder: {self.temp_dir}")
        self.temp_dir = None

    def cleanup_success(self):
        """Keep regenerated configs, restore template and old drafts"""
        if self.draft_backup_done:
            for path in self.draft_artifacts:
                path.unlink(missing_ok=True)
        self.restore_moved({"template", "draft"})
        self.delete_temp()

    def cleanup_failure(self):
        """Remove generated files and restore every original file"""
        if self.temp_dir is None:
            return
        for slug in self.moved_config_slugs:
            (ROOT / "library_configs" / f"{slug}.yaml").unlink(missing_ok=True)
        if self.draft_backup_done:
            for path in self.draft_artifacts:
                path.unlink(missing_ok=True)
        self.restore_moved({"config", "template", "draft"})
        self.delete_temp()

    def run(self):
        """Run full interactive system test"""
        self.preflight()
        self.backup_originals()
        self.test_known_system()
        self.test_unknown_system()
        self.test_search_and_list()


def main():
    parser = argparse.ArgumentParser(description="Interactive library-mcp system test")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    if args.attempts < 2:
        parser.error("--attempts must be at least 2 for forced repair")

    test = SystemTest(attempts=args.attempts, assume_yes=args.yes)
    try:
        test.run()
        test.cleanup_success()
    except SystemTestFailure as e:
        print(f"\nFAILED at step: {e.step}", file=sys.stderr)
        print(f"What failed: {e.detail}", file=sys.stderr)
        if e.command:
            print(f"Command: {e.command}", file=sys.stderr)
        try:
            test.cleanup_failure()
            print("Original files restored", file=sys.stderr)
        except Exception as restore_error:
            print(f"RESTORE FAILED: {restore_error}", file=sys.stderr)
            print(f"Backup kept at: {test.temp_dir}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nABORTED by user", file=sys.stderr)
        try:
            test.cleanup_failure()
            print("Original files restored", file=sys.stderr)
        except Exception as restore_error:
            print(f"RESTORE FAILED: {restore_error}", file=sys.stderr)
            print(f"Backup kept at: {test.temp_dir}", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"\nFAILED with unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
        try:
            test.cleanup_failure()
            print("Original files restored", file=sys.stderr)
        except Exception as restore_error:
            print(f"RESTORE FAILED: {restore_error}", file=sys.stderr)
            print(f"Backup kept at: {test.temp_dir}", file=sys.stderr)
        return 1

    elapsed = time.time() - test.start
    print(f"\nSUCCESS in {elapsed:.1f}s")
    print(f"Known-system library rebuilt: {KNOWN_SLUG}")
    print(f"Unknown-system library rebuilt through LLM: {UNKNOWN_SLUG}")
    print("Forced repair prompt verified")
    print("CLI search and list verified for both")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
