"""The screen reader behind the Windows console harness, on typed streams.

Intent source: the owner's ask for a real Windows console harness for the terminal view tests. A console hands back a
redrawn screen as escape sequences; these streams are the shapes ConPTY writes, so the reader is checked on every
system and the console itself only on the Windows runner.
"""
import unittest

from tests.windows_console import screen_text


class ScreenText(unittest.TestCase):
    def test_a_startup_clear_a_title_and_a_cursor_move_leave_only_the_text(self):
        raw = "\x1b[?9001h\x1b[?25l\x1b[2J\x1b[m\x1b[H\x1b]0;C:\\python.exe\x07hello\r\nworld\x1b[K\r\n\x1b[?25h"
        self.assertEqual(screen_text(raw, 20), "hello\nworld\n")

    def test_the_cursor_can_go_back_and_overwrite_a_line(self):
        self.assertEqual(screen_text("hello\r\nworld\x1b[1;1Hjel", 20), "jello\nworld\n")

    def test_a_row_filling_the_window_wraps_only_when_more_text_follows(self):
        self.assertEqual(screen_text("abcde\r\nfg", 5), "abcde\nfg\n")
        self.assertEqual(screen_text("abcdefg", 5), "abcde\nfg\n")

    def test_a_color_code_after_a_full_row_keeps_the_wrap_for_the_next_character(self):
        self.assertEqual(screen_text("abcde\x1b[mfg", 5), "abcde\nfg\n")

    def test_erasing_to_the_end_of_the_line_and_of_the_screen(self):
        self.assertEqual(screen_text("abc\x1b[2D\x1b[K\r\nxyz\x1b[1;1H\x1b[J", 10), "")
        self.assertEqual(screen_text("abc\x1b[2D\x1b[K", 10), "a\n")

    def test_color_codes_take_no_room(self):
        self.assertEqual(screen_text("\x1b[1;32mPASS\x1b[0m (5)\r\n", 30), "PASS (5)\n")
