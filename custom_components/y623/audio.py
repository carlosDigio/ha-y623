"""Sound track of a recorded segment.

The camera stores 8 kHz mono G.711 A-law as private data on PID 0x102 of the
MPEG-TS, which ffmpeg does not recognise by itself.
"""

from __future__ import annotations

from pathlib import Path

RATE = 8000
_AUDIO_PID = 0x102
_VIDEO_START = 9000  # 90 kHz PTS of the first video frame
_SILENCE = b"\xd5"
_TOLERANCE = RATE // 16  # jitter below ~60 ms is not padded


def extract_alaw(source: Path, target: Path) -> bool:
    """Write the sound of source, aligned to the video, to target.

    Returns False (and writes nothing) for segments without sound. Gaps, such
    as the microphone being switched off, become silence.
    """
    written = 0
    out = None
    try:
        with source.open("rb") as ts:
            while len(packet := ts.read(188)) == 188:
                if (
                    packet[0] != 0x47
                    or (packet[1] & 0x1F) << 8 | packet[2] != _AUDIO_PID
                    or not packet[1] & 0x40
                ):
                    continue
                offset = 4 + (1 + packet[4] if packet[3] & 0x20 else 0)
                pes = packet[offset:]
                if len(pes) <= 14 or pes[:4] != b"\x00\x00\x01\xbd":
                    continue
                pts = (
                    (pes[9] >> 1 & 7) << 30
                    | pes[10] << 22
                    | (pes[11] >> 1) << 15
                    | pes[12] << 7
                    | pes[13] >> 1
                )
                if out is None:
                    out = target.open("wb")
                gap = (pts - _VIDEO_START) * RATE // 90000 - written
                if gap > _TOLERANCE:
                    out.write(_SILENCE * gap)
                    written += gap
                data = pes[9 + pes[8] :]
                if gap < -_TOLERANCE:  # codec clock ran fast: catch up
                    data = data[-gap:]
                out.write(data)
                written += len(data)
    finally:
        if out is not None:
            out.close()
    return out is not None
