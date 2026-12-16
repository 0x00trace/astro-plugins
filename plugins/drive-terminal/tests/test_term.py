import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "skills" / "drive" / "scripts")
)

import term


class SocketPath(unittest.TestCase):
    def test_without_a_runtime_folder_it_uses_a_private_folder_in_the_home_cache(self):
        with tempfile.TemporaryDirectory() as home:
            path = term.socket_path("demo", {"HOME": home})
            self.assertEqual(path.parent, Path(home) / ".cache" / "drive-terminal")
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_lives_in_the_runtime_folder(self):
        path = term.socket_path("demo", {"XDG_RUNTIME_DIR": "/run/user/1000"})
        self.assertEqual(path, Path("/run/user/1000/drive-terminal-demo.sock"))

    def test_refuses_without_a_private_folder(self):
        with self.assertRaises(SystemExit):
            term.socket_path("a_1", {})

    def test_refuses_a_name_that_could_leave_the_folder(self):
        for name in ("../x", "a b", "", "x" * 41, "CC"):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                term.socket_path(name, {})


class StartArgv(unittest.TestCase):
    def test_opens_a_window_that_listens_only_on_its_socket(self):
        argv = term.start_argv(
            "demo", Path("/s/d.sock"), Path("/w"), (1400, 900), ["claude", "-p"]
        )
        self.assertEqual(argv[0], "kitty")
        self.assertIn("--detach", argv)
        self.assertIn("unix:/s/d.sock", argv)
        self.assertIn("allow_remote_control=socket-only", argv)
        self.assertEqual(argv[argv.index("--directory") + 1], "/w")
        self.assertEqual(argv[-2:], ["claude", "-p"])

    def test_runs_the_program_itself_with_no_shell_left_after_it(self):
        argv = term.start_argv(
            "demo", Path("/s/d.sock"), Path("/w"), (1400, 900), ["ls", "-l"]
        )
        self.assertNotIn("--hold", argv)
        self.assertEqual(argv[argv.index("/w") + 1 :], ["ls", "-l"])

    def test_size(self):
        self.assertEqual(term.parse_size("1400x900"), (1400, 900))
        with self.assertRaises(SystemExit):
            term.parse_size("big")


class WaitFor(unittest.TestCase):
    def test_returns_the_screen_once_it_matches(self):
        screens = iter(["loading", "loading", "ready> "])
        now = [0.0]
        matched, text = term.wait_for(
            lambda: next(screens),
            r"ready>",
            10,
            sleep=lambda s: now.__setitem__(0, now[0] + s),
            clock=lambda: now[0],
        )
        self.assertTrue(matched)
        self.assertEqual(text, "ready> ")

    def test_gives_up_at_the_timeout_with_the_last_screen(self):
        now = [0.0]
        matched, text = term.wait_for(
            lambda: "still loading",
            r"ready",
            2,
            sleep=lambda s: now.__setitem__(0, now[0] + s),
            clock=lambda: now[0],
        )
        self.assertFalse(matched)
        self.assertEqual(text, "still loading")


class StartFolder(unittest.TestCase):
    def test_refuses_a_folder_that_is_not_there_before_opening_anything(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(term.subprocess, "run") as run,
        ):
            with self.assertRaises(SystemExit):
                term.start(
                    ["x", "--cwd", str(Path(tmp) / "missing"), "--", "true"],
                    {"XDG_RUNTIME_DIR": tmp},
                )
            run.assert_not_called()


class TakeShot(unittest.TestCase):
    def test_refuses_when_the_window_could_not_be_brought_to_the_front(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "shot.png"
            ran = []
            with self.assertRaises(SystemExit):
                term.take_shot(
                    out,
                    focus=lambda: False,
                    capture=lambda argv: ran.append(argv),
                    wait=0,
                )
            self.assertEqual(ran, [])

    def test_does_not_report_an_old_file_as_the_new_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "shot.png"
            out.write_bytes(b"old")
            with self.assertRaises(SystemExit):
                # The capture writes nothing.
                term.take_shot(
                    out, focus=lambda: True, capture=lambda argv: None, wait=0
                )


class ShotPath(unittest.TestCase):
    def test_each_shot_is_a_new_file_in_a_private_folder(self):
        with tempfile.TemporaryDirectory() as run:
            path = term.shot_path("cc", {"XDG_RUNTIME_DIR": run}, clock=lambda: 12.345)
            self.assertEqual(path, Path(run) / "drive-terminal-shots" / "cc-12345.png")
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)


class KwinRaise(unittest.TestCase):
    def test_finds_the_window_by_its_class_which_the_program_cannot_change(self):
        script = term.kwin_raise_script("drive-terminal-cc")
        self.assertIn('w.resourceClass === "drive-terminal-cc"', script)
        self.assertIn("workspace.activeWindow = w", script)

    def test_the_window_gets_that_class(self):
        argv = term.start_argv(
            "cc", Path("/s/d.sock"), Path("/w"), (1400, 900), ["claude"]
        )
        self.assertEqual(argv[argv.index("--class") + 1], "drive-terminal-cc")


class ShotArgv(unittest.TestCase):
    def test_uses_spectacle_on_the_active_window(self):
        argv = term.shot_argv(Path("/o.png"), {}, which=lambda tool: "/usr/bin/" + tool)
        self.assertEqual(argv[0], "spectacle")
        self.assertIn("--activewindow", argv)
        self.assertEqual(argv[-1], "/o.png")

    def test_says_what_to_install_without_one(self):
        with self.assertRaises(SystemExit):
            term.shot_argv(Path("/o.png"), {}, which=lambda tool: None)


if __name__ == "__main__":
    unittest.main()
