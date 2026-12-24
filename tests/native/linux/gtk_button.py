"""A window whose button writes a file: the independent witness for AT-SPI."""

import pathlib
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def open_window(title, witness):
    window = Gtk.Window(title=title)
    button = Gtk.Button(label="Go")
    button.connect("clicked", lambda _: pathlib.Path(witness).write_text("clicked"))
    window.add(button)
    window.show_all()


# Two windows with an identical button: only the window name tells them apart.
open_window("kbaa", sys.argv[1])
open_window("kbaa-other", sys.argv[1] + ".other")
Gtk.main()
