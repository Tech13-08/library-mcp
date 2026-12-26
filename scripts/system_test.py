"""Interactive end-to-end system test through the real CLI"""

import argparse
import datetime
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
ACCOUNT_SLUG = "la-county"
ACCOUNT_LIBRARY_SLUG = "la-county-library"
ACCOUNT_QUERY = "The Left Hand of Darkness"
ACCOUNT_PICKUP = "Artesia Library"
ACCOUNT_ALT_PICKUP = "Norwalk Library"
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
    """Remove two libraries, rebuild them through CLI, verify search and account"""

    def __init__(self, attempts, assume_yes, only=None):
        self.attempts = attempts
        self.assume_yes = assume_yes
        self.only = only
        self.selected = set()
        self.temp_dir = None
        self.moved = []
        self.moved_config_slugs = set()
        self.draft_backup_done = False
        self.names = {}
        self.urls = {}
        self.start = time.time()
        self.test_hold_id = None
        self.test_hold_title = None

    def choose_tests(self):
        """Choose numbered system tests interactively or from --only"""
        if self.only == "all":
            self.selected = {1, 2, 3, 4, 5}
            return
        if self.only == "public":
            self.selected = {1, 2, 3}
            return
        if self.only == "account":
            self.selected = {4, 5}
            return
        print("System tests:")
        print("  1. Known-system library rebuild from template")
        print("  2. Unknown-system library rebuild through LLM prompt + repair")
        print("  3. Public CLI search + list verification")
        print("  4. Account login paths + checkouts/holds")
        print("  5. Account hold cycle: place/edit/suspend/unsuspend/cancel")
        answer = input("Type all, or selected numbers like 1,3 or 2 4: ").strip().lower()
        if answer == "all":
            self.selected = {1, 2, 3, 4, 5}
            return
        parts = answer.replace(",", " ").split()
        try:
            selected = {int(part) for part in parts}
        except ValueError:
            raise SystemTestFailure("preflight", f"invalid test selection: {answer!r}")
        if not selected or not selected.issubset({1, 2, 3, 4, 5}):
            raise SystemTestFailure("preflight", f"invalid test selection: {answer!r}")
        self.selected = selected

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
    def account_config(self):
        return ROOT / "account_configs" / f"{ACCOUNT_LIBRARY_SLUG}.yaml"

    @property
    def account_template(self):
        return ROOT / "account_templates" / "sirsidynix.yaml"

    @property
    def account_session(self):
        return ROOT / ".library-mcp" / "sessions" / f"{ACCOUNT_LIBRARY_SLUG}.json"

    @property
    def draft_artifacts(self):
        return [
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.prompt.txt",
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.yaml",
            ROOT / "drafts" / f"{UNKNOWN_SLUG}.repair.txt",
        ]

    def preflight(self):
        """Check required files and read names and search URLs"""
        required = [ROOT / "src" / "cli.py"]
        if self.selected & {1, 3}:
            required.append(self.known_config)
        if self.selected & {2, 3}:
            required += [self.unknown_config, self.unknown_template]
        if self.selected & {4, 5}:
            required += [self.account_config, self.account_template]
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise SystemTestFailure("preflight", f"missing required files: {missing}")
        public_configs = []
        if self.selected & {1, 3}:
            public_configs.append((KNOWN_SLUG, self.known_config))
        if self.selected & {2, 3}:
            public_configs.append((UNKNOWN_SLUG, self.unknown_config))
        for slug, path in public_configs:
            raw = yaml.safe_load(path.read_text())
            self.names[slug] = raw["name"]
            url_template = raw["tools"]["search_catalog"]["url_template"]
            self.urls[slug] = url_template.replace("{query}", QUERY)
        print("System test plan:")
        if 1 in self.selected:
            print(f"  1 known system: remove {KNOWN_SLUG} config, rebuild from template")
        if 2 in self.selected:
            print(
                f"  2 unknown system: remove {UNKNOWN_SLUG} config and "
                f"{UNKNOWN_TEMPLATE} template, rebuild through LLM prompt "
                "with forced first-draft repair"
            )
        if 3 in self.selected:
            print("  3 verify: CLI search both libraries, CLI list both libraries")
        if 4 in self.selected:
            print("  4 account: backup session, auto-open browser login, vault auto-login,")
            print("             checkouts, holds")
        if 5 in self.selected:
            print("  5 account hold cycle: place/edit/suspend/unsuspend/cancel test hold")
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
        if 1 in self.selected:
            self.move_to_backup(self.known_config, "config")
            self.moved_config_slugs.add(KNOWN_SLUG)
        if 2 in self.selected:
            self.move_to_backup(self.unknown_config, "config")
            self.moved_config_slugs.add(UNKNOWN_SLUG)
            self.move_to_backup(self.unknown_template, "template")
            for path in self.draft_artifacts:
                self.move_to_backup(path, "draft")
        if self.selected & {4, 5}:
            self.move_to_backup(self.account_session, "session")
        self.draft_backup_done = True
        for moved in self.moved:
            print(f"  moved {moved.source.relative_to(ROOT)}")

    def run_cli(self, step, *args, check=True, input_text=None, interactive=False):
        """Run one CLI command and print its output"""
        command = [sys.executable, "-u", "-m", "src.cli", *args]
        display = shlex.join(["uv", "run", "python", "-m", "src.cli", *args])
        print(f"\n[{step}] $ {display}")
        if interactive:
            result = subprocess.run(command, cwd=ROOT, text=True)
            result.stdout = ""
            result.stderr = ""
        else:
            result = subprocess.run(
                command,
                cwd=ROOT,
                text=True,
                capture_output=True,
                input=input_text,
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


    def test_account_system(self):
        """Verify account login paths and full hold lifecycle"""
        sys.path.insert(0, str(ROOT))
        from src.account_config import render_account_template

        account_raw = yaml.safe_load(self.account_config.read_text())
        rendered = render_account_template(
            "sirsidynix",
            account_raw["account_url"],
            account_raw["actions"]["place_hold"]["search_url_template"],
        )
        if rendered != account_raw:
            raise SystemTestFailure(
                "account template",
                "SirsiDynix account template does not render to LA County account config",
            )
        print("\n[account template] SirsiDynix template renders to LA County config")

        result = self.run_cli("account credentials", "credentials", "list")
        self.assert_contains("account credentials", result.stdout, ACCOUNT_LIBRARY_SLUG)

        print(
            "\nClose the Edge window/profile used for library-mcp account login if it is open."
        )
        answer = input("Press Enter to start auto-open login test, or type q to abort: ")
        if answer.strip().lower() == "q":
            raise SystemTestFailure("account auto-open login", "user aborted login test")
        self.account_session.unlink(missing_ok=True)
        self.run_cli("account auto-open login", "login", ACCOUNT_SLUG, interactive=True)
        result = self.run_cli("account status after manual login", "account", ACCOUNT_SLUG)
        self.assert_contains("account status after manual login", result.stdout, "logged_in")

        self.account_session.unlink(missing_ok=True)
        result = self.run_cli("account vault auto-login", "account", ACCOUNT_SLUG)
        self.assert_contains("account vault auto-login", result.stdout, "logged_in")

        result = self.run_cli("account checkouts", "checkouts", ACCOUNT_SLUG)
        if "due_date" not in result.stdout and result.stdout.strip() != "[]":
            raise SystemTestFailure(
                "account checkouts",
                "checkouts output had no due_date and was not an empty list",
            )

        result = self.run_cli("account holds", "holds", ACCOUNT_SLUG)
        self.assert_contains("account holds", result.stdout, "items_on_hold")

    def test_account_hold_cycle(self):
        """Place, edit, suspend, unsuspend, and cancel one test hold"""
        result = self.run_cli("account holds before test hold", "holds", ACCOUNT_SLUG)
        self.assert_contains("account holds before test hold", result.stdout, "items_on_hold")
        before_hold_ids = set(re.findall(r"'hold_id': '([^']+)'", result.stdout))
        query = input(f"Test hold query, press Enter for [{ACCOUNT_QUERY}]: ").strip() or ACCOUNT_QUERY
        result = self.run_cli("account place-hold candidates", "place-hold", ACCOUNT_SLUG, query)
        index = input("Candidate index to place test hold on: ").strip()
        if not index.isdigit():
            raise SystemTestFailure("account place-hold", "candidate index must be a number")
        result = self.run_cli(
            "account place-hold",
            "place-hold",
            ACCOUNT_SLUG,
            query,
            "--index",
            index,
            "--pickup",
            ACCOUNT_PICKUP,
            input_text="y\n",
        )
        result = self.run_cli("account holds after place test hold", "holds", ACCOUNT_SLUG)
        after_hold_ids = set(re.findall(r"'hold_id': '([^']+)'", result.stdout))
        new_hold_ids = after_hold_ids - before_hold_ids
        if len(new_hold_ids) != 1:
            raise SystemTestFailure(
                "account place-hold",
                f"expected one new test hold, found {sorted(new_hold_ids)}",
            )
        self.test_hold_id = new_hold_ids.pop()
        row_match = re.search(
            r"\{[^}]*'hold_id': '" + re.escape(self.test_hold_id) + r"'[^}]*\}",
            result.stdout,
        )
        title_match = re.search(r"'title': '([^']+)'", row_match.group(0)) if row_match else None
        self.test_hold_title = title_match.group(1) if title_match else query
        print(f"\n[account test hold] {self.test_hold_title} hold_id={self.test_hold_id}")

        alt_pickup = (
            input(f"Alternate pickup branch, press Enter for [{ACCOUNT_ALT_PICKUP}]: ").strip()
            or ACCOUNT_ALT_PICKUP
        )
        self.run_cli(
            "account edit-pickup alternate",
            "edit-pickup",
            ACCOUNT_SLUG,
            alt_pickup,
            "--hold-id",
            self.test_hold_id,
            input_text="y\n",
        )
        result = self.run_cli("account holds after edit alternate", "holds", ACCOUNT_SLUG)
        self.assert_contains("account holds after edit alternate", result.stdout, alt_pickup)

        self.run_cli(
            "account edit-pickup back",
            "edit-pickup",
            ACCOUNT_SLUG,
            ACCOUNT_PICKUP,
            "--hold-id",
            self.test_hold_id,
            input_text="y\n",
        )

        start = datetime.date.today()
        end = datetime.date.today() + datetime.timedelta(days=7)
        self.run_cli(
            "account suspend-hold",
            "suspend-hold",
            ACCOUNT_SLUG,
            "--hold-id",
            self.test_hold_id,
            "--start",
            start.isoformat(),
            "--end",
            end.isoformat(),
            input_text="y\n",
        )
        result = self.run_cli("account holds after suspend", "holds", ACCOUNT_SLUG)
        if "suspend" not in result.stdout.lower():
            raise SystemTestFailure(
                "account suspend-hold",
                "holds output did not show suspended status",
            )

        self.run_cli(
            "account unsuspend-hold",
            "unsuspend-hold",
            ACCOUNT_SLUG,
            "--hold-id",
            self.test_hold_id,
            input_text="y\n",
        )
        result = self.run_cli("account holds after unsuspend", "holds", ACCOUNT_SLUG)
        row_match = re.search(
            r"\{[^}]*'hold_id': '" + re.escape(self.test_hold_id) + r"'[^}]*\}",
            result.stdout,
        )
        if row_match and "suspend" in row_match.group(0).lower():
            raise SystemTestFailure(
                "account unsuspend-hold",
                "test hold still shows suspended status",
            )

        self.run_cli(
            "account cancel-hold",
            "cancel-hold",
            ACCOUNT_SLUG,
            "--hold-id",
            self.test_hold_id,
            input_text="y\n",
        )
        result = self.run_cli("account holds after cancel", "holds", ACCOUNT_SLUG)
        if self.test_hold_id in result.stdout:
            raise SystemTestFailure(
                "account cancel-hold",
                "test hold still present after cancel",
            )
        self.test_hold_id = None
        self.test_hold_title = None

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
        if self.test_hold_id:
            try:
                self.run_cli(
                    "account cleanup cancel test hold",
                    "cancel-hold",
                    ACCOUNT_SLUG,
                    "--hold-id",
                    self.test_hold_id,
                    input_text="y\n",
                    check=False,
                )
            except Exception as e:
                print(f"Test hold cleanup failed: {e}", file=sys.stderr)
        if self.temp_dir is None:
            return
        for slug in self.moved_config_slugs:
            (ROOT / "library_configs" / f"{slug}.yaml").unlink(missing_ok=True)
        if self.draft_backup_done:
            for path in self.draft_artifacts:
                path.unlink(missing_ok=True)
        self.restore_moved({"config", "template", "draft", "session"})
        self.delete_temp()

    def run(self):
        """Run full interactive system test"""
        self.choose_tests()
        self.preflight()
        self.backup_originals()
        if 1 in self.selected:
            self.test_known_system()
        if 2 in self.selected:
            self.test_unknown_system()
        if 3 in self.selected:
            self.test_search_and_list()
        if 4 in self.selected:
            self.test_account_system()
        if 5 in self.selected:
            self.test_account_hold_cycle()


def main():
    parser = argparse.ArgumentParser(description="Interactive library-mcp system test")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument(
        "--only",
        choices=["all", "public", "account"],
        default=None,
        help="skip menu and run all, public, or account tests",
    )
    args = parser.parse_args()
    if args.attempts < 2:
        parser.error("--attempts must be at least 2 for forced repair")

    test = SystemTest(attempts=args.attempts, assume_yes=args.yes, only=args.only)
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
    if 1 in test.selected:
        print(f"Known-system library rebuilt: {KNOWN_SLUG}")
    if 2 in test.selected:
        print(f"Unknown-system library rebuilt through LLM: {UNKNOWN_SLUG}")
        print("Forced repair prompt verified")
    if 3 in test.selected:
        print("CLI search and list verified for both")
    if 4 in test.selected:
        print("Account login paths and reads verified")
    if 5 in test.selected:
        print("Account hold cycle verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
