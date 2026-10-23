# Superseded forward sample

The 2026-10-23T11:23:04Z start is not used for the official gate. During the
sample a 165-second settlement fetch paused the quote loop, and the recorder
then hit a proxy fetch gap (books stale from about 20:25 to 20:29 CST). The
settlement path was fixed to use `tries=1`, all arms were cleanly reset, and
the official sample restarted at **2026-10-23T12:30:00Z** in `data/forward3/`.

Keep these files for audit only; do not mix them with forward3.
