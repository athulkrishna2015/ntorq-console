"""Ntorq 150 TFT mode.

Every byte vector below is one of TVSRideCompanion's own known-answer vectors
(`FrameCodecTest.kt`, `TftFramesTest.kt`, `SocialCountsTest.kt` on master),
which were captured from the rider's TFT cluster on 2026-12-14 or are what the
app's builders produce. Pinning the simulator to the same bytes is what makes
"the app talks to the simulator" evidence about the app.

Text payloads are neutral ("Test Title", "EXAMPLE"); no captured song titles,
numbers or names.
"""

from __future__ import annotations

import pytest

from ntorq import protocol as P
from ntorq import tft as T
from ntorq.cluster import ClusterState
from ntorq.sim import Model, SimulatedCluster, iter_frames
from ntorq.web.app import ConsoleApp


def h(text: str) -> bytes:
    return bytes.fromhex(text.replace(" ", ""))


# --- FrameCodecTest.kt -----------------------------------------------------
WIRE_10 = h("5A 10 EA EA 8E 21 FC F7 9A B0 EA E3 EA D7 EA EA EA EA C9 FF")
PLAIN_10 = h("5A 10 00 00 64 CB 16 1D 70 5A 00 09 00 3D 00 00 00 00 23 FF")
WIRE_12 = h("5A 12 EA EA EA EA EA EA EA EA EA EA EA EA EA EA EA EA 79 FF")
PLAIN_12 = h("5A 12 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 93 FF")
KEEPALIVE = h("5B 4A 22 FF 00 00 07 2B 2F 01 00 00 0E 0C 1A 00 01 00 FF FF")
KEEPALIVE_WIRE = h("5B 4A C8 15 EA EA ED C1 C5 EB EA EA E4 E6 F0 EA EB EA 15 FF")
IDLE_10 = h("5A 10 00 00 64 CC 16 1D 70 5A 00 09 00 3D 00 00 06 E6 36 FF")
REVVING_10 = h("5A 10 00 00 64 CC 16 1D 70 5A 00 09 00 3D 00 00 09 0C 00 FF")
WARM_16 = h("5A 16 00 00 00 00 00 00 6D 00 00 0E 00 00 00 00 00 00 00 FF")
NAV_END = [
    h("5A 4E 00 00 00 00 00 00 00 00 01 00 00 00 00 00 00 00 00 FF"),
    h("5B 4F 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 FF"),
]
#: `NtorqDriver.buildNavControl(NavStep(21, 50, 18000, 0, ...))` on the TFT,
#: matching the official app's captured `5A 4E 00 15 00 32 00 46 50 00 01 FF`.
NAV_ACTIVE = h("5A 4E 00 15 00 32 00 46 50 00 01 FF 00 00 00 00 00 00 00 FF")

# --- TftFramesTest.kt ------------------------------------------------------
MUSIC_0_13 = h("5B 60 00 00 01 00 0D 94 00 00 00 00 03 27 00 00 00 00 78 FF")
MUSIC_1_30 = h("5B 60 00 00 01 01 1E 94 00 00 00 00 03 27 00 00 00 00 66 FF")
TITLE = h("5B 62 54 65 73 74 20 54 69 74 6C 65 00 00 00 00 00 00 80 FF")


def app_text_frame(data_id: int, text: str, checksum: bool) -> bytes:
    """`TftFrames.musicText` / `PacketBuilder.textRow` for short ASCII text."""
    buf = P.new_frame(P.StartId.B5, data_id)
    body = text.encode()
    buf[2 : 2 + len(body)] = body
    return T.with_checksum(buf) if checksum else bytes(buf)


def app_social(wa_msgs: int, wa_chats: int, fb: int = 0, ig: int = 0) -> bytes:
    """`TftFrames.socialCounts`."""
    buf = P.new_frame(P.StartId.B5, T.SOCIAL_COUNTS)
    buf[2] = (min(wa_msgs, 0x1F) << 3) | min(wa_chats, 7)
    fb = min(fb, 0x0F)
    buf[3] = (fb << 4) | fb
    buf[4] = min(ig, 0xFF)
    return T.with_checksum(buf)


def app_read_10(plain: bytes) -> dict:
    """What the app's `NtorqFrames.SM1_TFT` reads out of a plain `5A 10`."""
    return {
        "speed": plain[2],
        "odometer": int.from_bytes(plain[3:6], "big"),
        "fuel": plain[6],
        "average": plain[7],
        "top": plain[9],
        "switch": plain[12],
        "best_0_60": plain[13],
        "rpm": int.from_bytes(plain[16:18], "big"),
    }


def app_call_switch_press(previous: int, current: int) -> int | None:
    """`ClusterInput.callSwitchPress`: the app's edge trigger."""
    return current if 1 <= current <= 4 and current != previous else None


def tft_cluster(**kwargs) -> SimulatedCluster:
    state = ClusterState(odometer_tenths=25_803)
    return SimulatedCluster(state=state, model=Model.NTORQ_150_TFT, **kwargs)


# ---------------------------------------------------------------------------


class TestCodec:
    def test_captured_frames_unscramble_to_what_the_official_app_logged(self):
        assert T.unscramble(WIRE_10) == PLAIN_10
        assert T.unscramble(WIRE_12) == PLAIN_12

    def test_round_trip_and_framing_bytes_untouched(self):
        assert T.scramble(KEEPALIVE) == KEEPALIVE_WIRE
        assert T.unscramble(KEEPALIVE_WIRE) == KEEPALIVE
        wire = T.scramble(PLAIN_10)
        assert wire[:2] == PLAIN_10[:2] and wire[19] == 0xFF

    def test_other_sizes_pass_through(self):
        assert T.scramble(h("5A 10 01 02")) == h("5A 10 01 02")

    def test_checksum_valid_only_on_plain_frames(self):
        assert T.checksum_valid(PLAIN_10)
        assert T.checksum_valid(PLAIN_12)
        assert T.checksum_valid(IDLE_10)
        assert not T.checksum_valid(WIRE_10)

    def test_125_mode_does_not_scramble(self):
        cluster = SimulatedCluster(state=ClusterState())
        assert cluster.to_wire(PLAIN_10) == PLAIN_10


class TestInboundLayouts:
    def test_0x10_reproduces_the_captured_frame_byte_for_byte(self):
        s = T.Speedometer1Tft(
            odometer_tenths=25_803, fuel_raw=0x16, trip_a_average_kmh=29,
            trip_status=0x70, trip_a_top_kmh=90, byte_11=0x09,
            best_0_60_tenths=61,
        )
        assert T.encode_speedometer1(s) == PLAIN_10
        assert T.scramble(T.encode_speedometer1(s)) == WIRE_10

    def test_0x10_rpm_at_16_17_matches_the_idle_and_revving_captures(self):
        base = dict(odometer_tenths=25_804, fuel_raw=0x16, trip_a_average_kmh=29,
                    trip_status=0x70, trip_a_top_kmh=90, byte_11=0x09,
                    best_0_60_tenths=61)
        idle = T.encode_speedometer1(T.Speedometer1Tft(**base, engine_rpm=1766))
        assert idle == IDLE_10
        revving = T.encode_speedometer1(T.Speedometer1Tft(**base, engine_rpm=0x090C))
        assert revving[:18] == REVVING_10[:18]  # the capture's byte 18 is not quoted
        assert T.checksum_valid(revving)
        read = app_read_10(revving)
        assert (read["average"], read["top"], read["rpm"]) == (29, 90, 0x090C)

    def test_0x10_call_switch_is_byte_12(self):
        frame = T.encode_speedometer1(T.Speedometer1Tft(call_switch=T.CALL_SWITCH_REJECT))
        assert frame[12] == 2 and T.checksum_valid(frame)

    def test_0x16_temperature_and_battery_volts(self):
        frame = T.encode_frame_16(engine_temp_c=69, battery_volts=14)
        assert frame[:18] == WARM_16[:18]
        assert frame[8] - 40 == 69 and frame[11] == 14
        assert T.checksum_valid(frame)

    def test_startup_zero_frame_is_the_captured_0x12(self):
        assert T.encode_startup_zero() == PLAIN_12

    def test_0x11_writes_the_tft_constants(self):
        frame = T.encode_speedometer2(P.Speedometer2(service_reminder=1, software_version=0x12))
        assert frame[4] == 0x02 and frame[7] == 0x00 and T.checksum_valid(frame)


class TestStream:
    def test_every_tft_frame_is_checksummed_and_none_is_0x18_or_0x29(self):
        cluster = tft_cluster()
        cluster.state.speed_kmh = 40
        frames = list(iter_frames(cluster, 30))
        ids = {f[1] for f in frames}
        assert {0x10, 0x11, 0x12, 0x16} <= ids
        assert 0x18 not in ids and 0x29 not in ids
        assert all(len(f) == 20 and T.checksum_valid(f) for f in frames)

    def test_the_0x10_stream_reads_correctly_through_the_app_layout(self):
        cluster = tft_cluster(emit_startup_zero_frames=False)
        cluster.state.speed_kmh = 50
        cluster.state.engine_running = True
        frames = [f for f in iter_frames(cluster, 2) if f[1] == 0x10]
        read = app_read_10(T.unscramble(cluster.to_wire(frames[-1])))
        assert read["odometer"] == cluster.state.odometer_tenths
        assert read["rpm"] == cluster.state.speedometer_1().engine_rpm
        assert read["switch"] == 0

    def test_0x16_tracks_state(self):
        cluster = tft_cluster(emit_startup_zero_frames=False)
        cluster.state.engine_temp_c = 85
        cluster.state.battery_voltage = 12.4
        frame = next(f for f in iter_frames(cluster, 3) if f[1] == 0x16)
        # The state model drifts the temperature as it ticks; byte 8 is
        # raw - 40 C of wherever it is.
        assert abs(frame[8] - 40 - 85) <= 2 and frame[11] == 12

    def test_125_mode_is_unchanged(self):
        """The default stream: no checksum at byte 18 of the all-zero startup
        frame, the 0x18 frame present, RPM in the shared 17..18 slot."""
        cluster = SimulatedCluster(state=ClusterState(odometer_tenths=165_930))
        frames = list(iter_frames(cluster, 5))
        assert frames[0] == bytes(20)
        assert 0x18 in {f[1] for f in frames}


class TestPhoneFramesFromTheApp:
    """Each app-built TFT frame, written scrambled, decodes to what was meant."""

    def write(self, cluster: SimulatedCluster, plain: bytes) -> P.PhoneFrame:
        return cluster.on_phone_frame(T.scramble(plain))

    def test_keepalive_arrives_scrambled_and_decodes(self):
        cluster = tft_cluster()
        frame = cluster.on_phone_frame(KEEPALIVE_WIRE)
        assert frame.kind == "mobile-data"
        assert cluster.log[-1].raw == KEEPALIVE

    def test_music_state_vectors(self):
        cluster = tft_cluster()
        frame = self.write(cluster, MUSIC_0_13)
        assert frame.kind == "tft-music-state" and not frame.notes
        assert (frame.payload.state, frame.payload.elapsed_s, frame.payload.volume,
                frame.payload.duration_s) == (0, 13, 0x94, 219)
        assert self.write(cluster, MUSIC_1_30).payload.elapsed_s == 90
        assert cluster.tft.music.label == "paused"

    def test_music_stopped(self):
        cluster = tft_cluster()
        self.write(cluster, TITLE)
        stopped = P.new_frame(P.StartId.B5, T.MUSIC_STATE)
        stopped[3] = T.MUSIC_STOPPED
        stopped[4] = 1
        frame = self.write(cluster, T.with_checksum(stopped))
        assert frame.payload.label == "stopped"
        assert cluster.tft.music_title == ""

    def test_title_and_artist(self):
        cluster = tft_cluster()
        assert self.write(cluster, TITLE).payload.text == "Test Title"
        artist = app_text_frame(T.MUSIC_ARTIST, "Test Artist", checksum=True)
        assert artist[18] == 0x0A  # TftFramesTest's pinned checksum
        frame = self.write(cluster, artist)
        assert frame.kind == "tft-music-artist" and not frame.notes
        assert (cluster.tft.music_title, cluster.tft.music_artist) == ("Test Title", "Test Artist")

    def test_bad_checksum_is_reported_not_swallowed(self):
        bad = bytearray(TITLE)
        bad[18] ^= 0x01
        frame = self.write(tft_cluster(), bytes(bad))
        assert any("checksum" in n for n in frame.notes)

    def test_social_counts(self):
        cluster = tft_cluster()
        one = app_social(1, 1)
        assert one[2] == 0x09
        two = app_social(2, 1, ig=1)
        assert two[2:5] == h("11 00 01")
        frame = self.write(cluster, two)
        assert frame.kind == "tft-social" and not frame.notes
        assert cluster.tft.social == T.SocialCounts(2, 1, 0, 1)
        # SocialCountsTest: Instagram plus Messenger gives 0x11 in the FB byte.
        frame = self.write(cluster, app_social(0, 0, fb=1, ig=1))
        assert frame.raw[3] == 0x11 and frame.payload.facebook == 1

    def test_nav_control_active_with_0xff(self):
        cluster = tft_cluster()
        frame = self.write(cluster, NAV_ACTIVE)
        assert frame.kind == "nav-control" and frame.payload.active
        assert (frame.payload.distance_m, frame.payload.eta_minutes,
                frame.payload.remaining_m) == (21, 50, 18000)
        assert cluster.state.nav.active

    def test_nav_control_with_01_is_not_active_on_the_tft(self):
        legacy = bytearray(NAV_ACTIVE)
        legacy[11] = 0x01
        frame = self.write(tft_cluster(), bytes(legacy))
        assert not frame.payload.active
        assert any("0xFF" in n for n in frame.notes)

    def test_nav_end_pair_clears_the_screen(self):
        cluster = tft_cluster()
        self.write(cluster, NAV_ACTIVE)
        self.write(cluster, app_text_frame(0x4F, "Test Road", checksum=False))
        assert cluster.state.nav.text == "Test Road"
        kinds = [self.write(cluster, f).kind for f in NAV_END]
        assert kinds == ["tft-nav-end", "tft-nav-blank"]
        assert not cluster.state.nav.active and cluster.state.nav.text == ""
        assert cluster.tft.nav_ended

    def test_caller_id(self):
        cluster = tft_cluster()
        frame = self.write(cluster, app_text_frame(0x43, "EXAMPLE 0000", checksum=False))
        assert frame.kind == "text"
        assert cluster.tft.caller == "EXAMPLE 0000"
        assert any("caller ID" in m.text for m in cluster.messages)

    def test_every_decoded_frame_is_logged_in_words(self):
        cluster = tft_cluster()
        for plain in (MUSIC_0_13, TITLE, app_social(1, 1), NAV_ACTIVE):
            self.write(cluster, plain)
        lines = [m.text for m in cluster.messages if m.text.startswith("phone (tft)")]
        assert len(lines) == 4
        assert "music paused, 0:13 of 3:39" in lines[0]


class TestCallButtons:
    def run_stream(self, cluster: SimulatedCluster, seconds: float) -> list[int]:
        """Feed the wire stream through the app's codec and edge detector."""
        presses = []
        last = 0
        for frame in iter_frames(cluster, seconds):
            plain = T.unscramble(cluster.to_wire(frame))
            if plain[1] != 0x10:
                continue
            assert T.checksum_valid(plain)
            sw = plain[12]
            pressed = app_call_switch_press(last, sw)
            if pressed is not None:
                presses.append(pressed)
            last = sw
        return presses

    @pytest.mark.parametrize("button, value", [("accept", 1), ("reject", 2)])
    def test_press_then_release_fires_the_app_once(self, button, value):
        cluster = tft_cluster(emit_startup_zero_frames=False)
        self.run_stream(cluster, 2)
        cluster.press_call_button(button)
        switches = []
        for frame in iter_frames(cluster, 4):
            if frame[1] == 0x10:
                switches.append(frame[12])
        assert switches[0] == value  # the press goes out at once
        assert switches[-1] == 0  # and is released
        assert 0 in switches[1:]

        cluster2 = tft_cluster(emit_startup_zero_frames=False)
        cluster2.press_call_button(button)
        cluster2.press_call_button(button)  # still held: no second edge
        assert self.run_stream(cluster2, 4) == [value]
        cluster2.press_call_button(button)
        assert self.run_stream(cluster2, 4) == [value]

    def test_console_commands(self):
        app = ConsoleApp(tft_cluster())
        assert app.command("call-accept", {})["callSwitch"] == 1
        assert app.command("call_reject", {})["callSwitch"] == 2
        assert app.cluster.injected_frames[-1][12] == 2

    def test_refused_in_125_mode(self):
        app = ConsoleApp(SimulatedCluster(state=ClusterState()))
        with pytest.raises(ValueError, match="TFT"):
            app.command("call-accept", {})

    def test_music_injection_is_checksummed_in_tft_mode(self):
        cluster = tft_cluster(emit_startup_zero_frames=False)
        ConsoleApp(cluster).command("music", {"command": 3})
        frames = cluster.poll()
        music = next(f for f in frames if f[1] == 0x6B)
        assert music[2] == 3 and T.checksum_valid(music)
        assert cluster.to_wire(music)[2] == 3 ^ T.KEY

    def test_music_injection_unchanged_in_125_mode(self):
        cluster = SimulatedCluster(state=ClusterState(), emit_startup_zero_frames=False)
        ConsoleApp(cluster).command("music", {"command": 3})
        music = next(f for f in cluster.poll() if f[1] == 0x6B)
        assert music == h("5A 6B 03" + " 00" * 16 + " FF")


class TestSnapshotAndCli:
    def test_snapshot_carries_the_tft_screens(self):
        cluster = tft_cluster()
        cluster.on_phone_frame(T.scramble(TITLE))
        snap = cluster.snapshot()
        assert snap["model"] == "tft"
        assert snap["tft"]["musicTitle"] == "Test Title"
        assert SimulatedCluster(state=ClusterState()).snapshot()["tft"] is None

    def test_cli_model_flag(self):
        from ntorq.cli import build_cluster, main
        import argparse

        args = argparse.Namespace(name="TVSBT0000001", odometer=1.0, fuel=3.0,
                                  no_startup_frames=False, model="tft")
        assert build_cluster(args).is_tft
        with pytest.raises(SystemExit):
            main(["serve", "--model", "nope"])

    def test_simrunner_accepts_model(self):
        import importlib.util
        from pathlib import Path

        path = Path(__file__).parent.parent / "tools" / "simrunner.py"
        spec = importlib.util.spec_from_file_location("simrunner", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.parse_args(["--model", "tft"]).model == "tft"
        assert module.parse_args([]).model == "125"

    def test_decode_command_in_tft_mode(self, capsys):
        from ntorq.cli import main
        import io
        import sys

        sys_stdin = sys.stdin
        sys.stdin = io.StringIO(P.hexdump(T.scramble(TITLE)))
        try:
            assert main(["decode", "--model", "tft", "--wire"]) == 0
        finally:
            sys.stdin = sys_stdin
        assert "music title 'Test Title'" in capsys.readouterr().out
