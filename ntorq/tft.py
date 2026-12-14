# Ntorq 150 TFT mode: the 5-inch TFT cluster (vendor `U_577_PREMIUM`).
#
# Everything here is taken from TVSRideCompanion's protocol package on master,
# which was checked against the rider's own TFT cluster on 2026-12-14:
#
#   FrameCodec.kt      the on-air scramble and the inbound checksum
#   NtorqDriver.kt     `SM1_TFT`, `SM2_TFT`, `TFT_16`, the nav-active byte,
#                      nav end, music and social-count builders
#   TftFrames.kt       the `5B 60` / `5B 62` / `5B 63` / `5B 9C` layouts
#
# This module is the mirror image of those files: it builds what the TFT
# cluster sends and parses what the app writes to it. The known-answer
# vectors in `tests/test_tft.py` are the app's own test vectors, so the two
# sides are pinned to the same bytes.
#
# What is NOT modelled, on purpose:
#   * `0x29` (the vendor's "Wi-Fi password" frame). Its payload looks like a
#     credential; a simulator has no business emitting one.
#   * Calibration (`0x37` / `0x73`). Writing calibration to a real cluster
#     alters it; nothing here builds or encourages those frames.

from __future__ import annotations

from dataclasses import dataclass, field

from . import protocol as P

# --------------------------------------------------------------------------
# The on-air scramble
# --------------------------------------------------------------------------

#: `FrameCodec.Ntorq150Tft.KEY`. Vendor 8.14.3
#: `BluetoothUtil.decryptDataForNtorqU577` / `encryptDataU577Premium`.
KEY = 0xEA

#: Bytes 2..18 are scrambled; the start byte, data id and terminator are not.
FIRST_SCRAMBLED = 2
LAST_SCRAMBLED = P.FRAME_SIZE - 2

#: Index of the inbound checksum. Bytes 0..18 of an unscrambled inbound frame
#: sum to 0xFF (mod 256): 1,108 of 1,108 frames on 2026-12-14.
CHECKSUM_AT = P.FRAME_SIZE - 2


def scramble(frame: bytes) -> bytes:
    """XOR bytes 2..18 with [KEY]. Its own inverse; non-20-byte frames pass."""
    if len(frame) != P.FRAME_SIZE:
        return bytes(frame)
    out = bytearray(frame)
    for i in range(FIRST_SCRAMBLED, LAST_SCRAMBLED + 1):
        out[i] ^= KEY
    return bytes(out)


#: Same operation; named for the direction it is used in.
unscramble = scramble


def checksum_valid(plain: bytes) -> bool:
    """`FrameCodec.Ntorq150Tft.checksumValid`: bytes 0..18 sum to 0xFF."""
    return len(plain) == P.FRAME_SIZE and (sum(plain[: CHECKSUM_AT + 1]) & 0xFF) == 0xFF


def with_checksum(frame: bytes | bytearray) -> bytes:
    """Write `255 - sum(0..17) % 256` at byte 18 (`Checksum.apply`)."""
    buf = bytearray(frame)
    if len(buf) != P.FRAME_SIZE:
        return bytes(buf)
    buf[CHECKSUM_AT] = P.checksum(buf, CHECKSUM_AT)
    return bytes(buf)


# --------------------------------------------------------------------------
# Cluster -> phone (plain, before scrambling)
# --------------------------------------------------------------------------

#: Call-switch values in byte 12 of the TFT `0x10` frame. `ClusterInput` in
#: the app: 0 idle, 1..4 a command. Reject (2) was captured on the TFT; accept
#: (1) is the official app's value and has not been seen on this cluster.
CALL_SWITCH_IDLE = 0
CALL_SWITCH_ACCEPT = 1
CALL_SWITCH_REJECT = 2

CALL_SWITCH_NAMES = {"accept": CALL_SWITCH_ACCEPT, "reject": CALL_SWITCH_REJECT}


@dataclass
class Speedometer1Tft:
    """`5A 10` on the TFT (`NtorqFrames.SM1_TFT`).

    Differs from the shared layout: RPM is at 16..17 (byte 18 is the
    checksum), byte 12 is the call switch, bytes 7 / 9 are trip A's average
    and top speed, byte 13 is the best 0-60 in tenths, and there is no trip F.
    """

    speed_kmh: int = 0  # [2]
    odometer_tenths: int = 0  # [3..5] big-endian
    fuel_raw: int = 0  # [6]
    trip_a_average_kmh: int = 0  # [7]
    trip_status: int = 0  # [8]
    trip_a_top_kmh: int = 0  # [9]
    throttle_raw: int = 0  # [10]
    byte_11: int = 0  # [11] backlight / pair-mode nibbles
    call_switch: int = CALL_SWITCH_IDLE  # [12]
    best_0_60_tenths: int = 0  # [13]
    engine_rpm: int = 0  # [16..17] big-endian


def encode_speedometer1(s: Speedometer1Tft) -> bytes:
    buf = P.new_frame(P.StartId.A5, P.ClusterDataId.SPEEDOMETER_1)
    P.put_u8(buf, 2, s.speed_kmh)
    P.put_u24(buf, 3, s.odometer_tenths & 0xFFFFFF)
    P.put_u8(buf, 6, s.fuel_raw)
    P.put_u8(buf, 7, s.trip_a_average_kmh)
    P.put_u8(buf, 8, s.trip_status)
    P.put_u8(buf, 9, s.trip_a_top_kmh)
    P.put_u8(buf, 10, s.throttle_raw)
    P.put_u8(buf, 11, s.byte_11)
    P.put_u8(buf, 12, s.call_switch)
    P.put_u8(buf, 13, s.best_0_60_tenths)
    # 14..15 were zero in every capture: no trip F on this cluster.
    P.put_u16(buf, 16, s.engine_rpm & 0xFFFF)
    return with_checksum(buf)


def encode_speedometer2(s: P.Speedometer2) -> bytes:
    """`5A 11` on the TFT. Bytes 4 and 7 are a constant `02` and `00` on the
    real cluster (`SM2_TFT` drops them), so they are written that way here."""
    buf = bytearray(P.encode_speedometer2(s))
    buf[4] = 0x02
    buf[7] = 0x00
    return with_checksum(buf)


#: `TFT_16`: byte 8 is temperature as raw - 40 C; byte 11 is battery volts,
#: whole. The temperature *scale* is unconfirmed: the dash shows only C-H bars.
TEMP_OFFSET = 40


def encode_frame_16(engine_temp_c: float, battery_volts: float) -> bytes:
    buf = P.new_frame(P.StartId.A5, P.ClusterDataId.SPEEDOMETER_16)
    P.put_u8(buf, 8, max(0, min(0xFF, int(round(engine_temp_c)) + TEMP_OFFSET)))
    P.put_u8(buf, 11, max(0, min(0xFF, int(round(battery_volts)))))
    return with_checksum(buf)


def encode_startup_zero() -> bytes:
    """The all-zero `5A 12` the TFT sends, checksummed (`FrameCodecTest`)."""
    return with_checksum(P.new_frame(P.StartId.A5, 0x12))


def encode_call_switch(base: Speedometer1Tft, value: int) -> bytes:
    """A `5A 10` identical to [base] but carrying call switch [value]."""
    s = Speedometer1Tft(**{**base.__dict__, "call_switch": value})
    return encode_speedometer1(s)


# --------------------------------------------------------------------------
# Phone -> cluster (plain, after unscrambling)
# --------------------------------------------------------------------------

#: `TftFrames` data ids, all under a `5B` lead.
MUSIC_STATE = 0x60
MUSIC_TITLE = 0x62
MUSIC_ARTIST = 0x63  # also TEXT_ROW_2 on other models; on the TFT it is artist
SOCIAL_COUNTS = 0x9C
RIDER_NAME = 0x52

#: `5B 60` state byte.
MUSIC_PAUSED = 0
MUSIC_PLAYING = 1
MUSIC_STOPPED = 0xFE

#: `5A 4E` byte 11: the TFT's "navigation on". The cluster ignored `01`.
NAV_ACTIVE = 0xFF


@dataclass
class MusicState:
    state: int
    elapsed_s: int
    volume: int
    duration_s: int

    @property
    def label(self) -> str:
        return {MUSIC_PAUSED: "paused", MUSIC_PLAYING: "playing",
                MUSIC_STOPPED: "stopped"}.get(self.state, f"state 0x{self.state:02X}")


@dataclass
class MusicText:
    data_id: int
    text: str


@dataclass
class SocialCounts:
    whatsapp_messages: int
    whatsapp_chats: int
    facebook: int
    instagram: int


def _checksum_notes(raw: bytes, carries: bool) -> list[str]:
    """Phone frames: only the music / social frames carry a checksum."""
    if carries and not checksum_valid(raw):
        expected = P.checksum(raw, CHECKSUM_AT)
        return [f"byte 18 is 0x{raw[CHECKSUM_AT]:02X}; the TFT music/social "
                f"frames carry a checksum there, expected 0x{expected:02X}"]
    return []


def _decode_music_state(raw: bytes) -> P.PhoneFrame:
    payload = MusicState(
        state=raw[3],
        elapsed_s=raw[5] * 60 + raw[6],
        volume=raw[7],
        duration_s=raw[12] * 60 + raw[13],
    )
    notes = _checksum_notes(raw, True)
    if raw[4] != 0x01:
        notes.append(f"byte 4 is 0x{raw[4]:02X}; the official app always writes 01")
    return P.PhoneFrame("tft-music-state", raw, MUSIC_STATE, payload, notes)


def _decode_music_text(raw: bytes, data_id: int) -> P.PhoneFrame:
    # Text is UTF-8 from byte 2. Byte 18 is the checksum, so at most 16 bytes
    # of text survive; see the note below for the 17-byte case.
    body = bytes(raw[2:CHECKSUM_AT]).rstrip(b"\x00")
    text = body.decode("utf-8", errors="replace")
    notes = _checksum_notes(raw, True)
    if len(body) == CHECKSUM_AT - 2 and raw[CHECKSUM_AT]:
        notes.append(
            "text fills bytes 2..17; a 17-byte title would have had its last "
            "byte overwritten by the checksum (TftFrames.musicText cuts only "
            "text over 17 bytes)"
        )
    kind = "tft-music-title" if data_id == MUSIC_TITLE else "tft-music-artist"
    return P.PhoneFrame(kind, raw, data_id, MusicText(data_id, text), notes)


def _decode_social(raw: bytes) -> P.PhoneFrame:
    wa = raw[2]
    fb = raw[3]
    payload = SocialCounts(
        whatsapp_messages=wa >> 3,
        whatsapp_chats=wa & 0x07,
        facebook=fb & 0x0F,
        instagram=raw[4],
    )
    notes = _checksum_notes(raw, True)
    if (fb >> 4) != (fb & 0x0F):
        notes.append(f"Facebook byte 0x{fb:02X}: the app writes the count in both nibbles")
    return P.PhoneFrame("tft-social", raw, SOCIAL_COUNTS, payload, notes)


def decode_phone_frame(raw: bytes) -> P.PhoneFrame | None:
    """Parse one *plain* frame the app wrote to a TFT cluster.

    The TFT-only ids are handled here; everything else falls back to the
    shared decoder, with the nav-active byte reinterpreted for this cluster.
    """
    if len(raw) < 3:
        return None
    start, data_id = raw[0], raw[1]

    if start == P.StartId.B5 and len(raw) == P.FRAME_SIZE:
        if data_id == MUSIC_STATE:
            return _decode_music_state(raw)
        if data_id in (MUSIC_TITLE, MUSIC_ARTIST):
            return _decode_music_text(raw, data_id)
        if data_id == SOCIAL_COUNTS:
            return _decode_social(raw)
        if data_id == RIDER_NAME:
            frame = P.decode_text(raw, data_id)
            frame.kind = "rider-name"
            return frame

    frame = P.decode_phone_frame(raw)
    if frame is None:
        return None
    if frame.kind == "nav-control":
        active_byte = raw[11] if len(raw) > 11 else 0
        frame.payload.big.active = active_byte == NAV_ACTIVE
        frame.payload.little.active = active_byte == NAV_ACTIVE
        # The shared decoder's endianness caveat does not apply: the app is
        # big-endian on master, and the TFT capture confirmed it.
        frame.notes = [n for n in frame.notes if n != P.ENDIAN_AMBIGUOUS_NOTE
                       and "big-endian or" not in n and "depending on byte order" not in n]
        if active_byte not in (0, NAV_ACTIVE):
            frame.notes.append(
                f"byte 11 is 0x{active_byte:02X}; the TFT shows navigation only "
                "for 0xFF (the cluster ignored 01)"
            )
        if active_byte == 0 and not any(raw[2:10]):
            frame.kind = "tft-nav-end"
    elif frame.kind == "text" and data_id == P.PhoneDataId.NAVIGATION_TEXT and not frame.payload.text:
        frame.kind = "tft-nav-blank"
    return frame


# --------------------------------------------------------------------------
# What the TFT is showing from the phone
# --------------------------------------------------------------------------


@dataclass
class TftState:
    """The TFT-only screens the phone drives, plus the call switch."""

    music_title: str = ""
    music_artist: str = ""
    music: MusicState | None = None
    social: SocialCounts | None = None
    caller: str = ""
    rider_name: str = ""
    nav_ended: bool = False
    #: Current call-switch value carried in byte 12 of `5A 10`.
    call_switch: int = CALL_SWITCH_IDLE
    #: Simulated time at which a held press is released; None when idle.
    call_release_at: float | None = None
    decoded: list[str] = field(default_factory=list)

    def snapshot(self) -> dict:
        music = self.music
        social = self.social
        return {
            "musicTitle": self.music_title,
            "musicArtist": self.music_artist,
            "music": None if music is None else {
                "state": music.label,
                "elapsedS": music.elapsed_s,
                "durationS": music.duration_s,
                "volume": music.volume,
            },
            "social": None if social is None else {
                "whatsappMessages": social.whatsapp_messages,
                "whatsappChats": social.whatsapp_chats,
                "facebook": social.facebook,
                "instagram": social.instagram,
            },
            "caller": self.caller,
            "riderName": self.rider_name,
            "navEnded": self.nav_ended,
            "callSwitch": self.call_switch,
        }


def describe(frame: P.PhoneFrame) -> str:
    """One human line per decoded TFT phone frame, for the log."""
    p = frame.payload
    if frame.kind == "tft-music-state":
        return (f"music {p.label}, {p.elapsed_s // 60}:{p.elapsed_s % 60:02d} of "
                f"{p.duration_s // 60}:{p.duration_s % 60:02d}, volume {p.volume}")
    if frame.kind == "tft-music-title":
        return f"music title {p.text!r}"
    if frame.kind == "tft-music-artist":
        return f"music artist {p.text!r}"
    if frame.kind == "tft-social":
        return (f"message counts: WhatsApp {p.whatsapp_messages} msg / "
                f"{p.whatsapp_chats} chats, Facebook {p.facebook}, "
                f"Instagram {p.instagram}")
    if frame.kind == "tft-nav-end":
        return "navigation end (inactive 5A 4E)"
    if frame.kind == "tft-nav-blank":
        return "navigation text cleared (blank 5B 4F)"
    if frame.kind == "nav-control":
        return (f"navigation {'ACTIVE' if p.active else 'inactive'}: pictogram "
                f"{p.pictogram}, {p.distance_m} m to turn, {p.eta_minutes} min, "
                f"{p.remaining_m} m left, {p.rows} row(s), byte 11 = "
                f"0x{frame.raw[11]:02X}")
    if frame.kind == "text" and isinstance(p, P.TextRow):
        label = {P.PhoneDataId.CALLER: "caller ID",
                 P.PhoneDataId.NAVIGATION_TEXT: "navigation text",
                 P.PhoneDataId.NAVIGATION_TEXT_2: "navigation text 2"}.get(
                     p.data_id, f"text 0x{p.data_id:02X}")
        return f"{label} {p.text!r}"
    if frame.kind == "rider-name":
        return f"rider name {p.text!r}"
    if frame.kind == "mobile-data":
        return f"keepalive: signal {p.signal_bars}, battery {p.battery_bars}"
    return frame.kind


def apply(tft: TftState, frame: P.PhoneFrame) -> None:
    """Fold one decoded TFT phone frame into [tft]."""
    p = frame.payload
    if frame.kind == "tft-music-state":
        tft.music = p
        if p.state == MUSIC_STOPPED:
            tft.music_title = ""
            tft.music_artist = ""
    elif frame.kind == "tft-music-title":
        tft.music_title = p.text
    elif frame.kind == "tft-music-artist":
        tft.music_artist = p.text
    elif frame.kind == "tft-social":
        tft.social = p
    elif frame.kind == "tft-nav-end":
        tft.nav_ended = True
    elif frame.kind == "nav-control" and p.active:
        tft.nav_ended = False
    elif frame.kind == "text" and isinstance(p, P.TextRow) and p.data_id == P.PhoneDataId.CALLER:
        tft.caller = p.text
    elif frame.kind == "rider-name":
        tft.rider_name = p.text
