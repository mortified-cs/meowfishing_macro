"""Replay Travel and recovery without a game window, keyboard or mouse."""
from pathlib import Path
import runpy
import sys
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
Trip = macro["Trip"]
env = Trip.__init__.__globals__
AREAS = {place for place, bay in macro["ROUTES"] if not bay}


class MapTrip(Trip):
    """A Go click may succeed even if the game stays in the original area."""

    def __init__(self, run):
        self.run = run
        self.current = "Creek woods"
        self.travel = []
        self.readings = []
        self.traveled = self.paused = False
        self.drop = self.interrupt = None
        self.navigate = Mock(side_effect=self.arrive)

    def active(self):
        return not self.paused and not self.run.stop.is_set()

    def open_map(self):
        if not self.active():
            return None
        self.readings.append(self.current)
        return dict(current=self.current,
                    places={name: (100, 100) for name in AREAS if name != self.current})

    def go(self, place, menu):
        if not self.active() or place not in menu["places"] or place == self.current:
            raise AssertionError("Travel attempted without an available Go button")
        self.travel.append(place)
        self.traveled = True
        if self.drop != place:
            self.current = place
        if self.interrupt == "pause":
            self.paused = True
        if self.interrupt == "stop":
            self.run.stop.set()
        return True

    def back_to_game(self):
        return self.active()

    def arrive(self, place, bay):
        if not self.active() or self.current != place or not self.run.travel_started:
            raise AssertionError("Walking before verified arrival")
        if self.run.route_phase is not None or self.run.recovery_pending:
            raise AssertionError("Resuming a stale checkpoint after a teleport")
        return macro["ROUTES"][place, bay][2]


class RouteTests(unittest.TestCase):
    def setUp(self):
        blocked = Mock(side_effect=AssertionError("Unexpected input or screen access"))
        overrides = patch.dict(env, Trip=lambda run: run.trip, mouse=blocked, keyboard=blocked,
                               bounds=blocked, ScreenCapture=blocked, set_cursor=blocked)
        overrides.start()
        self.addCleanup(overrides.stop)

    def session(self, selection="Creek woods", current="Creek woods"):
        run = macro["FishingRun"](1, (.5, .32), threading.Event(), Mock(), None)
        run.stop.wait = Mock(side_effect=lambda seconds: run.stop.is_set())
        run.biome, run.bay = macro["destination"](selection)
        run.trip = MapTrip(run)
        run.trip.current = current
        run.active = run.trip.active
        run.center_pointer = Mock()
        run.capture = Mock(return_value=np.zeros((360, 640, 3), dtype=np.uint8))
        return run

    def fishing_session(self):
        run = self.session()
        run.arrived = True
        run.prepare_screen = Mock()
        run.key = Mock()
        run.recover_current_screen = Mock(return_value=False)
        # Bound the loop even if a regression prevents it from ever casting.
        run.capture.side_effect = [run.capture.return_value] * 50
        return run

    def test_area_seller_is_found_only_after_verified_spawn(self):
        for place, seller in (("Town", "Biscuit"), ("Creek woods", "Hazel"),
                              ("The marsh", "Tansy")):
            with self.subTest(place=place):
                run = self.session(place, place)
                trip = run.trip
                trip.open_map = Mock(return_value={
                    "current": place, "places": {name: (100, 100) for name in AREAS if name != place}})
                trip.back_to_game = Mock(return_value=True)
                trip.locate = Mock(return_value="spawn")
                trip.step = Mock()
                visible = {"prompt": False}
                run.capture = Mock(side_effect=lambda: "prompt" if visible["prompt"] else
                                    np.zeros((360, 640, 3), dtype=np.uint8))
                trip.step.side_effect = lambda *args: visible.update(prompt=True)
                trip.wait = Mock(side_effect=lambda detector, timeout: detector(run.capture()))
                with patch.dict(env, has_shop_prompt=lambda frame: isinstance(frame, str) and frame == "prompt",
                                rod_slot=lambda frame: True):
                    self.assertTrue(trip.find_stall())
                trip.locate.assert_called_once_with(place)
                trip.step.assert_called_once_with("w", .42, False)
                run._report.assert_any_call("Found " + seller + " · Shop verified")

    def test_seller_search_reverses_probe_and_stops_if_alignment_is_lost(self):
        run = self.session("Town", "Town")
        trip = run.trip
        trip.open_map = Mock(return_value={"current": "Town", "places": {}})
        trip.back_to_game = Mock(return_value=True)
        trip.locate = Mock(return_value="spawn")
        trip.step = Mock()
        trip.wait = Mock(return_value=False)
        run.capture = Mock(return_value=np.zeros((360, 640, 3), dtype=np.uint8))
        with patch.dict(env, has_shop_prompt=lambda frame: False, rod_slot=lambda frame: True,
                        heading=Mock(return_value=(30, .9))):
            self.assertFalse(trip.find_stall())
        self.assertEqual([call.args[:2] for call in trip.step.call_args_list],
                         [("w", .42), ("s", .42)])
        run._report.assert_any_call("Seller search stopped · Spawn alignment lost")

    def test_seller_search_requires_verified_spawn_before_walking(self):
        run = self.session("Town", "Town")
        trip = run.trip
        trip.open_map = Mock(return_value={"current": "Town", "places": {}})
        trip.back_to_game = Mock(return_value=True)
        trip.locate = Mock(return_value=None)
        trip.step = Mock()
        with patch.dict(env, has_shop_prompt=lambda frame: False, rod_slot=lambda frame: True):
            self.assertFalse(trip.find_stall())
        trip.locate.assert_called_once_with("Town")
        trip.step.assert_not_called()
        run._report.assert_called_with("Seller route paused · Could not verify Town spawn")

    def test_current_spot_resolves_to_supported_travel_area(self):
        run = self.session("Current spot", "Town")
        trip = run.trip
        trip.open_map = Mock(return_value={
            "current": "Town", "places": {name: (100, 100) for name in AREAS if name != "Town"}})
        trip.back_to_game = Mock(return_value=True)
        trip.locate = Mock(return_value="spawn")
        trip.step = Mock()
        visible = {"prompt": False}
        run.capture = Mock(side_effect=lambda: "prompt" if visible["prompt"] else
                            np.zeros((360, 640, 3), dtype=np.uint8))
        trip.step.side_effect = lambda *args: visible.update(prompt=True)
        trip.wait = Mock(side_effect=lambda detector, timeout: detector(run.capture()))
        with patch.dict(env, has_shop_prompt=lambda frame: isinstance(frame, str) and frame == "prompt",
                        rod_slot=lambda frame: True):
            self.assertTrue(trip.find_stall())
        self.assertEqual(run.biome, "Town")
        trip.locate.assert_called_once_with("Town")
        run._report.assert_any_call("Found Biscuit · Shop verified")

    def test_locked_area_seller_is_not_searched_or_teleported(self):
        run = self.session("Creek woods", "Town")
        trip = run.trip
        trip.open_map = Mock(return_value={"current": "Town", "places": {"Town": (100, 100)}})
        trip.jump = Mock()
        with patch.dict(env, has_shop_prompt=lambda frame: False):
            self.assertFalse(trip.find_stall())
        trip.jump.assert_not_called()
        run._report.assert_called_with("Seller unavailable · Creek woods is locked")

    def test_unsupported_area_does_not_start_seller_search(self):
        run = self.session("Ice lake", "Ice lake")
        trip = run.trip
        trip.open_map = Mock()
        with patch.dict(env, has_shop_prompt=lambda frame: False):
            self.assertFalse(trip.find_stall())
        trip.open_map.assert_not_called()
        run._report.assert_called_with(
            "Seller unavailable · Choose Town, Creek Woods or The Marsh")

    def test_marsh_roof_does_not_join_hotbar_slots(self):
        # Reproduce the alignment where the roof fills the exact gap between
        # rod and basket with a dark brown that is brighter in red than green.
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        frame[944:949, 714:1071] = (42, 34, 48)
        frame[944:949, 1097:1206] = (42, 34, 48)
        frame[944:949, 1071:1097] = (46, 45, 43)
        self.assertIsNone(macro["rod_slot"](frame))
        for color, equipped in [((201, 121, 138), True), ((251, 244, 226), False)]:
            with self.subTest(equipped=equipped):
                frame[949:960, 719:1066] = color
                self.assertIs(macro["rod_slot"](frame), equipped)
                self.assertEqual(macro["rod_slot"](frame, True), (1151, 944, 109))

    def test_failed_stow_cannot_block_recovery_forever(self):
        run = self.fishing_session()
        run.check_existing = False
        run.retract_pending = run.verify_stowed = True
        run.stow_checks = 2
        run.retrieval_failures = 1
        run.trip.navigate.side_effect = lambda *args: run.stop.set()
        with patch.dict(env, rod_slot=lambda frame: True):
            run.fish()
        self.assertFalse(run.retract_pending)
        self.assertFalse(run.verify_stowed)
        self.assertEqual(run.trip.travel, ["Town", "Creek woods"])

    def test_unknown_screen_queues_but_never_sends_input(self):
        run = self.fishing_session()
        now = [0.]

        def wait(seconds):
            now[0] += 10
            if now[0] >= 60:
                run.stop.set()
            return run.stop.is_set()

        run.stop.wait = wait
        with patch.dict(env, rod_slot=lambda frame: None, time=Mock(monotonic=lambda: now[0])):
            run.fish()
        self.assertTrue(run.recovery_pending)
        self.assertEqual(run.route_recoveries, 1)
        self.assertEqual(run.trip.readings, [])
        run.key.assert_not_called()

    def test_diagonal_reel_during_recovery(self):
        # The meter follows the avatar. A cast up and left in Creek put
        # the meter at 62% of the window, outside the previous capture.
        for size in ((640, 360), (1920, 1080)):
            for ratio in (.30, .62, .80):
                with self.subTest(size=size, ratio=ratio):
                    w, h = size
                    y, x = h // 2, int(w * ratio)
                    frame = np.zeros((h, w, 3), dtype=np.uint8)
                    frame[y-12:y+13, x:x+15] = (166, 212, 126)
                    self.assertIsNone(macro["reel_positions"](frame))
                    frame[y+48:y+53, x:x+10] = (216, 72, 61)
                    for view in (frame, frame[:, :int(w * .92)]):
                        self.assertEqual(macro["reel_positions"](view, w), (y, y + 50))
                    run = self.session()
                    run.request_recovery("Missed reel")
                    run.reel = Mock(return_value=True)
                    run.collect = Mock()
                    self.assertTrue(run.recover_current_screen(frame))
                    run.collect.assert_called_once()
                    self.assertEqual(run.trip.travel, [])

    def test_current_spot_tries_the_reequipped_rod_before_leaving(self):
        run = self.fishing_session()
        run.arrived = False
        run.biome = "Current spot"
        run.cast = Mock(side_effect=[(False, False)] * 4 + [(True, True)])
        run.wait_for_bite = Mock(return_value=(.4, .3))
        run.reel = Mock(return_value=True)
        run.collect = Mock(side_effect=run.stop.set)
        with patch.dict(env, rod_slot=lambda frame: True, centered_nameplate=lambda frame: True):
            run.fish()
        run.collect.assert_called_once()
        self.assertFalse(run.trip.travel)

    def test_creek_bridge_correction_only_at_the_entry_post(self):
        trip = self.session().trip
        trip.step = Mock()
        # Same bridge in shadow and sunshine, then a normal entry and an
        # unrelated view. Each pair is (bridge checkpoint, post landmark).
        for ramp, post, expected in [
                ((.47, 9, 0), (.99, 0, 0), ["s", "a"]),
                ((.39, 5, 1), (.73, 0, 0), ["s", "a"]),
                ((.69, 0, 0), (.4, -7, 0), []),
                ((.22, 9, 6), (.2, 1, 8), [])]:
            with self.subTest(ramp=ramp):
                trip.step.reset_mock()
                with patch.dict(env, endpoint_offset=Mock(side_effect=[ramp, post])):
                    trip.adjust_walk("fix22", trip.run.capture())
                self.assertEqual([c.args[0] for c in trip.step.call_args_list], expected)

    def test_creek_uses_camera_speed_and_checks_the_casting_view(self):
        for match, allowed in [((.72, 1, -1), True), ((.23, 4, -8), False)]:
            with self.subTest(match=match):
                run = self.session()
                run.travel_started = True
                trip = run.trip
                trip.locate = Mock(return_value="bank")
                trip.step = Mock()
                trip.pan_rate = 2.
                with patch.dict(env, endpoint_offset=Mock(return_value=match)):
                    target = Trip.navigate(trip, run.biome, run.bay)
                self.assertEqual(target is not None, allowed)
                moves = [c.args[:2] for c in trip.step.call_args_list]
                self.assertEqual(moves, [("pan", -32), ("pan", -18), ("tilt", -17)])

    def test_shaded_beach_requires_the_right_heading(self):
        run = self.session("The beach")
        trip = run.trip
        for angle, expected in [(-6, True), (72, False)]:
            with self.subTest(angle=angle), patch.dict(
                    env, rod_slot=lambda frame: True,
                    endpoint_offset=Mock(side_effect=[(.54, -1, 0), (.67, -2, 0)]),
                    match_bank=Mock(return_value=(angle, .51))):
                self.assertEqual(trip.follow_path("The beach", False, [], "beachlocal"), expected)

    def test_focus_change_on_return_does_not_repeat_both_teleports(self):
        run = self.session(current="Town")
        self.assertTrue(run.request_recovery("Route lost"))
        run.trip.interrupt = "pause"
        self.assertFalse(run.travel_to_water())
        self.assertFalse(run.arrived)
        run.trip.paused = False
        run.trip.interrupt = None
        self.assertFalse(run.travel_to_water())
        self.assertEqual(run.trip.travel, ["Creek woods"])
        self.assertTrue(run.arrived)

    def test_four_unsuccessful_casts_trigger_recovery(self):
        for failure in ("no meter", "no bite", "lost reel"):
            with self.subTest(failure=failure):
                run = self.fishing_session()
                run.cast = Mock(side_effect=[(failure != "no meter", False)] * 12)
                run.wait_for_bite = Mock(return_value=(.5, .4) if failure == "lost reel" else None)
                run.reel = Mock(return_value=False)
                resets = []

                def arrive(place, bay):
                    resets.append(run.cast.call_count)
                    return run.trip.arrive(place, bay)

                run.trip.navigate.side_effect = arrive
                with patch.dict(env, rod_slot=lambda frame: True, centered_nameplate=lambda frame: True):
                    self.assertTrue(run.fish())
                self.assertEqual(resets, [4, 8])
                self.assertEqual(run.cast.call_count, 12)
                self.assertEqual(run.trip.travel, ["Town", "Creek woods"] * 2)
                self.assertFalse(run.recovery_pending)

    def test_exceptions_in_fishing_retry_only_twice(self):
        for error in (RuntimeError, ValueError):
            with self.subTest(error=error):
                run = self.fishing_session()
                run.cast = Mock(side_effect=error("cast failed"))
                with patch.dict(env, is_window=Mock(side_effect=[True] * 10 + [False]),
                                replay_root=Mock(side_effect=OSError),
                                rod_slot=lambda frame: True, centered_nameplate=lambda frame: True):
                    run.run()
                self.assertEqual(run.cast.call_count, 3)
                self.assertEqual(run.trip.travel, ["Town", "Creek woods"] * 2)
                self.assertFalse(run.recovery_pending)
                run._report.assert_called_with("Stopped · cast failed")

    def test_exception_during_focus_loss_or_sale_does_not_trigger_travel(self):
        for interruption in ("focus", "sale"):
            with self.subTest(interruption=interruption):
                run = self.fishing_session()

                def interrupt():
                    run.trip.paused = interruption == "focus"
                    run.sale_interrupted = interruption == "sale"
                    raise RuntimeError("interrupted")

                run.fish = Mock(side_effect=interrupt)
                # After losing focus the simulated game closes while paused.
                with patch.dict(env, is_window=Mock(side_effect=[True] * 4 + [False]),
                                replay_root=Mock(side_effect=OSError)):
                    run.run()
                run.fish.assert_called_once()
                run.key.assert_not_called()
                run.center_pointer.assert_not_called()
                self.assertEqual(run.route_recoveries, 0)
                self.assertEqual(run.trip.readings, [])
                self.assertEqual(run.trip.travel, [])
                run.trip.navigate.assert_not_called()

    def test_pending_recovery_waits_for_gameplay(self):
        for interruption in ("focus", "sale"):
            with self.subTest(interruption=interruption):
                run = self.session()
                self.assertTrue(run.request_recovery("Route lost"))
                run.trip.paused = interruption == "focus"
                run.sale_interrupted = interruption == "sale"
                run.travel_to_water()
                self.assertEqual(run.trip.readings, [])
                self.assertEqual(run.trip.travel, [])
                run.trip.navigate.assert_not_called()

    def test_normal_jump_checks_arrival_after_go(self):
        for start, dropped, expected in [
                ("Ice lake", "Creek woods", ["Creek woods"]),
                ("Creek woods", "Town", ["Town"]),
                ("Creek woods", "Creek woods", ["Town", "Creek woods"]),
                ("Ice lake", None, ["Creek woods"])]:
            with self.subTest(start=start, dropped=dropped):
                trip = self.session(current=start).trip
                trip.drop = dropped
                self.assertEqual(trip.jump("Creek woods"), dropped is None)
                self.assertEqual(trip.travel, expected)
                self.assertEqual(trip.readings[-1], trip.current)

    def test_failed_initial_jump_never_commits_the_wrong_area(self):
        run = self.session(current="Ice lake")
        run.trip.drop = "Creek woods"
        run.trip.locate = Mock()
        self.assertIsNone(Trip.navigate(run.trip, run.biome, run.bay))
        self.assertFalse(run.travel_started)
        run.trip.locate.assert_not_called()

    def test_recovery_at_every_location(self):
        for selection in macro["BIOMES"]:
            with self.subTest(selection=selection):
                place = "Crystal cave" if selection == "Current spot" else selection
                destination = "The beach" if place == "Bay" else place
                via = "The marsh" if destination == "Town" else "Town"
                run = self.session(selection, destination)
                run.arrived = run.travel_started = True
                run.route_phase = ("stale", 2)
                run.last_target = run.last_bobber = (.7, .6)
                run.caught, run.sale_progress = 11, 109
                self.assertTrue(run.request_recovery("Casts missed"))
                self.assertTrue(run.recovery_pending)
                self.assertFalse(run.travel_to_water())
                self.assertEqual(run.trip.travel, [via, destination])
                self.assertIn(via, run.trip.readings)
                self.assertEqual(run.trip.readings[-1], destination)
                run.trip.navigate.assert_called_once_with(destination, place == "Bay")
                self.assertTrue(run.arrived)
                self.assertFalse(run.recovery_pending)
                self.assertEqual(run.route_recoveries, 1)
                self.assertEqual((run.caught, run.sale_progress), (11, 109))
                self.assertIsNone(run.last_target)
                self.assertIsNone(run.last_bobber)

    def test_already_in_town_goes_directly_to_target(self):
        run = self.session("Ice lake", "Town")
        self.assertTrue(run.request_recovery("Route lost"))
        self.assertFalse(run.travel_to_water())
        self.assertEqual(run.trip.travel, ["Ice lake"])
        run.trip.navigate.assert_called_once_with("Ice lake", False)

    def test_failed_go_never_starts_a_walk(self):
        for dropped in ("Town", "Creek woods"):
            with self.subTest(dropped=dropped):
                run = self.session()
                run.trip.drop = dropped
                self.assertTrue(run.request_recovery("Route lost"))
                run.travel_to_water()
                self.assertEqual(run.trip.travel, ["Town"] if dropped == "Town"
                                 else ["Town", "Creek woods"])
                self.assertFalse(run.arrived)
                run.trip.navigate.assert_not_called()

    def test_unreadable_return_area_never_leaves_current_spot(self):
        run = self.session("Current spot", None)
        self.assertTrue(run.request_recovery("Route lost"))
        run.travel_to_water()
        self.assertEqual(run.trip.travel, [])
        run.trip.navigate.assert_not_called()

    def test_pause_or_stop_between_legs(self):
        for interrupt in ("pause", "stop"):
            with self.subTest(interrupt=interrupt):
                run = self.session()
                run.trip.interrupt = interrupt
                self.assertTrue(run.request_recovery("Route lost"))
                run.travel_to_water()
                self.assertEqual(run.trip.travel, ["Town"])
                run.trip.navigate.assert_not_called()
                if interrupt == "pause":
                    run.trip.paused = False
                    run.trip.interrupt = None
                    self.assertFalse(run.travel_to_water())
                    self.assertEqual(run.trip.travel, ["Town", "Creek woods"])
                    self.assertTrue(run.arrived)

    def test_no_recovery_during_sale_in_simple_mode_or_after_f9(self):
        for reason in ("sale_interrupted", "simple", "stop"):
            with self.subTest(reason=reason):
                run = self.session()
                if reason == "stop":
                    run.stop.set()
                else:
                    setattr(run, reason, True)
                self.assertFalse(run.request_recovery("Route lost"))
                self.assertFalse(run.recovery_pending)
                self.assertEqual(run.trip.travel, [])

    def test_only_a_catch_resets_the_retry_limit(self):
        run = self.session()
        for count in (1, 2):
            self.assertTrue(run.request_recovery("Route lost"))
            self.assertFalse(run.travel_to_water())
            self.assertTrue(run.arrived)
            self.assertEqual(run.route_recoveries, count)
        self.assertFalse(run.request_recovery("Still stuck"))
        self.assertFalse(run.recovery_pending)
        self.assertEqual(run.trip.travel, ["Town", "Creek woods"] * 2)
        run.open_crate = Mock(return_value=True)
        with patch.dict(env, rod_slot=lambda frame: True, crate_prompt=lambda frame: True):
            self.assertTrue(run.collect())
        self.assertEqual(run.caught, 1)
        self.assertEqual(run.route_recoveries, 0)
        self.assertTrue(run.request_recovery("New problem"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
