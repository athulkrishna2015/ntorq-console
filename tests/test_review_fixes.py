"""Regression tests for code-review bug fixes, edge cases, and display parity."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from ntorq import cli, display, protocol as P
from ntorq.cluster import ClusterState, Mode, SegIcon, Telltale
from ntorq.gatt.advertise import build_advertising, parse_name
from ntorq.gatt.server import advertisement_payload
from ntorq.sim import PERIOD_FRAME_19, SimulatedCluster
from ntorq.web.app import ConsoleServer


class TestProtocolFixes:
    def test_calibration_frame_decodes_without_type_error(self):
        raw = bytes([0x5A, 0x37, 0x01, 0x02, 0x03]) + bytes(14) + bytes([0xFF])
        frame = P.decode_phone_frame(raw)
        assert frame is not None
        assert frame.kind == "calibration"
        assert frame.payload["bytes"][:3] == [1, 2, 3]

    def test_short_frames_never_raise_index_error(self):
        for raw in (
            bytes([0x5A, 0x4E, 0x01]),
            bytes([0x5B, P.PhoneDataId.MOBILE_DATA, 0x15]),
            bytes([0x5B, 0x4F, 0x41, 0x42]),
            bytes([0x5B, 0x52, 0x41]),
        ):
            frame = P.decode_phone_frame(raw)
            assert frame is not None
            assert any("short frame" in n for n in frame.notes)

    def test_rider_greeting_frame_0x52_updates_phone_name(self):
        raw = bytes([0x5B, 0x52]) + b"ATHUL".ljust(17, b"\x00") + bytes([0xFF])
        frame = P.decode_phone_frame(raw)
        assert frame is not None
        assert frame.kind == "text"
        assert isinstance(frame.payload, P.TextRow)
        state = ClusterState()
        assert state.apply_phone_frame(frame) is None
        assert state.phone_name == "ATHUL"

    def test_mobile_data_temperature_above_127_is_not_inflated(self):
        # raw[4] = 130 -> 130 - 40 = 90 C (not 346 C)
        raw = bytearray(20)
        raw[0] = 0x5B
        raw[1] = P.PhoneDataId.MOBILE_DATA
        raw[2] = 0x45
        raw[4] = 130
        raw[6], raw[7], raw[8] = 10, 30, 0
        raw[19] = 0xFF
        frame = P.decode_phone_frame(bytes(raw))
        assert frame is not None
        assert frame.payload.temperature_c == 90


class TestClusterAndSimFixes:
    def test_distance_is_not_double_counted_above_lap_threshold(self):
        state = ClusterState(odometer_tenths=0, speed_kmh=36.0)
        # 36 km/h for 100 s = exactly 1.0 km = 10 tenths.
        for _ in range(100):
            state.tick(1.0)
        assert state.odometer_tenths in (9, 10)
        assert state.lap_distance_tenths == state.odometer_tenths

    def test_best_shortest_time_and_best_top_speed_record_on_first_lap(self):
        state = ClusterState(speed_kmh=0.0)
        state.speed_kmh = 10.0
        state.tick(1.0)
        state.speed_kmh = 65.0
        state.tick(5.0)
        assert state.shortest_time_seconds == 5.0
        # Stop to close the lap.
        state.speed_kmh = 0.0
        state.tick(1.0)
        assert state.best_shortest_time_seconds == 5.0
        assert state.best_top_speed_kmh == 65.0

    def test_nav_message_updates_immediately_when_text_changes(self):
        state = ClusterState()
        ctrl = bytes(
            [0x5A, 0x4E, 0x01, 0xF4, 0x00, 0x05, 0x00, 0x03, 0xE8, 0x00, 0x01, 0x01]
            + [0] * 7
            + [0xFF]
        )
        t1 = bytes([0x5B, 0x4F]) + b"FIRST ST".ljust(17, b"\x00") + bytes([0xFF])
        t2 = bytes([0x5B, 0x4F]) + b"SECOND RD".ljust(17, b"\x00") + bytes([0xFF])
        state.apply_phone_frame(P.decode_phone_frame(ctrl))
        state.apply_phone_frame(P.decode_phone_frame(t1))
        assert state.message is not None and state.message.text == "FIRST ST"
        state.apply_phone_frame(P.decode_phone_frame(t2))
        assert state.message is not None and state.message.text == "SECOND RD"

    def test_clear_faults_preserves_phone_icons_and_clears_warnings(self):
        state = ClusterState()
        state.on_phone_connected("Pixel")
        state.inject("overheating")
        assert state.message is not None and state.message.text == "ENGINE WARNING"
        state.clear_faults()
        assert SegIcon.BLUETOOTH in state.segment_icons
        assert SegIcon.SIGNAL in state.segment_icons
        assert state.message is None or state.message.kind != "warning"

    def test_emit_frame_19_and_challenge_work_when_toggled_at_runtime(self):
        cluster = SimulatedCluster(emit_startup_zero_frames=False)
        cluster.state.emit_frame_19 = True
        cluster.state.send_challenge = True
        ids = {f[1] for f in cluster.poll()}
        assert 0x19 in ids
        assert 0xF2 in ids
        # Subsequent ticks wait for the period.
        cluster.run_for(PERIOD_FRAME_19 + 0.1)
        assert any(f[1] == 0x19 for f in cluster.poll())

    def test_keepalive_schedules_identity_immediately(self):
        cluster = SimulatedCluster(emit_startup_zero_frames=False)
        raw = bytearray(20)
        raw[0], raw[1], raw[2], raw[19] = 0x5B, P.PhoneDataId.MOBILE_DATA, 0x45, 0xFF
        cluster.on_phone_frame(bytes(raw))
        ids = {f[1] for f in cluster.due_frames()}
        assert 0x42 in ids


class TestGattAndAdvertiseFixes:
    def test_advertise_with_flags_builds_valid_separate_ad_structures(self):
        ad = build_advertising("TVSBT800450", include_flags=True)
        # First AD structure: [0x02, 0x01, 0x06]
        assert ad.payload[:3] == bytes([0x02, 0x01, 0x06])
        assert parse_name(ad.payload) == "TVSBT800450"

    def test_advertisement_payload_utf8_truncation_is_valid(self):
        name = "TVSBT" + "é" * 20
        payload = advertisement_payload(name)
        assert len(payload) <= 31
        assert payload[0] == len(payload) - 1
        assert payload[1] == 0x09
        decoded = payload[2:].decode("utf-8")
        assert decoded.startswith("TVSBT")


class TestWebAndCliFixes:
    def test_fuel_and_temp_accept_value_and_clear_raw_override(self):
        cluster = SimulatedCluster(emit_startup_zero_frames=False)
        server = ConsoleServer(cluster, port=0)
        server.start_background()
        try:
            def post(path: str, payload: object) -> tuple[int, dict]:
                req = urllib.request.Request(
                    f"{server.url}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req) as resp:
                        return resp.status, json.loads(resp.read())
                except urllib.error.HTTPError as err:
                    return err.code, json.loads(err.read())

            code, body = post("/api/command", {"command": "fuel-bars", "params": {"bars": 7}})
            assert code == 200
            assert cluster.state.raw_fuel_override == 7

            code, body = post("/api/command", {"command": "fuel", "params": {"value": 2.5, "clearOverride": True}})
            assert code == 200
            assert cluster.state.fuel_litres == 2.5
            assert cluster.state.raw_fuel_override is None

            code, body = post("/api/command", {"command": "temp", "params": {"value": 92}})
            assert code == 200
            assert cluster.state.engine_temp_c == 92.0
            assert "throttlePercent" in body["state"]

            # Invalid POST path and non-object JSON body return 404 / 400 cleanly.
            code, _ = post("/api/other", {"command": "speed"})
            assert code == 404
            code, _ = post("/api/command", [1, 2, 3])
            assert code == 400
        finally:
            server.stop()

    def test_ignition_toggle_preserves_monotonic_clock(self):
        cluster = SimulatedCluster(emit_startup_zero_frames=False)
        cluster.state.now = 1000.0
        server = ConsoleServer(cluster, port=0)
        server.app.command("ignition", {"on": True})
        assert cluster.state.now == 1000.0
        assert cluster.state.ignition_at == 1000.0

    def test_cli_frames_hex_outputs_lines_for_bounded_seconds(self, capsys):
        rc = cli.main(["frames", "--seconds", "2.0", "--hex", "--no-startup-frames"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "5A 10" in out


class TestDisplayUpgrades:
    def test_ride_stats_mode_shows_top_speed_avg_speed_and_lap_timer(self):
        state = ClusterState()
        state.mode = Mode.RIDE_STATS_BEST
        state.best_lap_seconds = 164.38
        state.best_average_speed_kmh = 85.0
        state.best_top_speed_kmh = 105.0
        svg = display.render_svg(state)
        assert "TOP SPEED" in svg
        assert "AVG SPEED" in svg
        assert "MIN" in svg and "SEC" in svg and "MILLI" in svg
        assert "RIDE STATS" in svg and "BEST LAP" in svg

    def test_segment_test_lights_all_telltales(self):
        state = ClusterState()
        svg = display.render_svg(state, display.RenderOptions(segment_test=True))
        assert display.GREEN in svg
        assert display.BLUE in svg
        assert display.AMBER in svg

    def test_eco_and_pwr_labels_light_when_active(self):
        state = ClusterState()
        state.telltales.add(Telltale.ECO)
        svg = display.render_svg(state)
        assert f'fill="{display.GREEN}"' in svg


class TestTvsRideCompanionParity:
    def test_mil_fault_sets_sm2_vehicle_diagnostics_bit_2(self):
        state = ClusterState()
        assert state.speedometer_2().vehicle_diagnostics == 0
        state.inject("mil")
        sm2 = state.speedometer_2()
        assert sm2.vehicle_diagnostics & 0x04 == 0x04
        assert sm2.mil_blink_code == 1

    def test_sm1_encodes_bt_pair_mode_and_ignition_location_tag(self):
        state = ClusterState()
        assert state.speedometer_1().location_tag == 128
        state.ignition = False
        assert state.speedometer_1().location_tag == 64
        state.mode = Mode.BT_PAIR
        assert state.speedometer_1().bt_pair_mode == 1

    def test_outbound_user_id_play_pause_and_calibration_decode(self):
        for data_id, kind in ((0x22, "user-id"), (0x60, "play-pause"), (0x73, "calibration")):
            raw = bytes([0x5B, data_id, 0x01]) + bytes(16) + bytes([0xFF])
            frame = P.decode_phone_frame(raw)
            assert frame is not None and frame.kind == kind

    def test_nav_arrow_punctuation_is_tracked(self):
        raw = bytes([0x5B, 0x4F]) + b"<- MAIN RD".ljust(17, b"\x00") + bytes([0xFF])
        frame = P.decode_phone_frame(raw)
        assert frame is not None
        assert any("survived the sanitiser" in n for n in frame.notes)

    def test_caller_and_sms_frames_light_cluster_indicators(self):
        state = ClusterState()
        sms = bytes([0x5B, 0x53]) + b"MOM".ljust(17, b"\x00") + bytes([0xFF])
        state.apply_phone_frame(P.decode_phone_frame(sms))
        assert SegIcon.ENVELOPE in state.segment_icons
        assert Telltale.NOTIFY in state.telltales
        assert state.message is not None and state.message.kind == "sms"
