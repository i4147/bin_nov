#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement mp3play.py, a Termux script that plays an audio file or stream URL to completion via GStreamer.

## Goal
Play the file given on the command line, blocking until playback ends, using the GStreamer 1.0 playbin element.

## Interface
- class PlaysoundException(Exception): raised for GStreamer state-change failures.
- playsound(sound, block=True): block=False raises NotImplementedError with the message "block=False cannot be used on this platform yet". Imports urllib.request.pathname2url, gi and gi.repository.Gst inside the function. Call gi.require_version("Gst", "1.0"), Gst.init(None), and build a playbin element. URI: if sound starts with "http://" or "https://" use it as-is, otherwise "file://" plus pathname2url applied to os.path.abspath(sound). playbin.set_state(Gst.State.PLAYING) must return Gst.StateChangeReturn.ASYNC; anything else raises PlaysoundException("playbin.set_state returned " + repr(result)). Then poll the bus for EOS with Gst.CLOCK_TIME_NONE (wait forever) and set the state back to Gst.State.NULL.
- "__main__": fn = sys.argv[1]; playsound(fn). A missing argument raises IndexError.
- ; from __future__ import annotations; stdlib os; third-party PyGObject (gi).

## Constraints
The device needs GStreamer 1.0 and its audio plugins; missing libraries surface as import or GObject errors (unhandled).
"""

from __future__ import annotations
import os


class PlaysoundException(Exception):
    pass


def playsound(sound, block=True):
    from urllib.request import pathname2url
    import gi
    from gi.repository import Gst

    if not block:
        raise NotImplementedError("block=False cannot be used on this platform yet")

    gi.require_version("Gst", "1.0")

    Gst.init(None)
    playbin = Gst.ElementFactory.make("playbin", "playbin")
    if sound.startswith(("http://", "https://")):
        playbin.props.uri = sound
    else:
        playbin.props.uri = "file://" + pathname2url(os.path.abspath(sound))
    set_result = playbin.set_state(Gst.State.PLAYING)
    if set_result != Gst.StateChangeReturn.ASYNC:
        raise PlaysoundException("playbin.set_state returned " + repr(set_result))
    bus = playbin.get_bus()
    bus.poll(Gst.MessageType.EOS, Gst.CLOCK_TIME_NONE)
    playbin.set_state(Gst.State.NULL)


if __name__ == "__main__":
    import sys

    fn = sys.argv[1]
    playsound(fn)
