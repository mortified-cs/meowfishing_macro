"""Replay Travel and recovery without a game window, keyboard or mouse."""
from pathlib import Path
import runpy
import sys
import threading
import unittest
from unittest.mock import MagicMock, Mock, patch
from types import SimpleNamespace

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
Trip = macro["Trip"]
env = Trip.__init__.__globals__
AREAS = {place for place, bay in macro["ROUTES"] if not bay}


def beach_travel(current="The beach", *, town_go=True, gold_quest=False):
    """Reconstruct the Beach quest row above Town/House, with two locked rows."""
    rgb = np.zeros((640, 747, 3), dtype=np.uint8)
    rgb[7:633, :720] = (243, 231, 201)
    dark = (42, 34, 48)
    y, x = np.ogrid[:640, :747]
    ring = (x-677)**2 + (y-47)**2
    rgb[(ring <= 25**2) & (ring >= 23**2)] = dark
    for name, top, base, icon in [
            ("The beach", 97, (230, 211, 163), (42, 127, 154)),
            ("Town", 180, (232, 194, 122), (192, 86, 47)),
            ("Creek woods", 263, (127, 176, 105), (62, 125, 70)),
            ("The marsh", 346, (143, 163, 122), (107, 127, 58)),
            ("Crystal cave", 430, (127, 214, 232), (122, 90, 194)),
            ("Ice lake", 513, (191, 227, 242), (79, 134, 184))]:
        edge = 424 if name == "Town" else 695
        rgb[top:top+77, 13:116] = base
        rgb[top+22:top+54, 42:85] = icon
        highlighted = current == name or (gold_quest and name == "The beach")
        rgb[top:top+77, 116:edge] = (247, 214, 150) if highlighted else (250, 241, 219)
        if current == name:
            continue
        if name in ("Crystal cave", "Ice lake") or (name == "Town" and not town_go):
            rgb[top+34:top+52, edge-62:edge-38] = dark
            continue
        # Only the center of the Go button is clickable, never the row.
        cx = edge - 57
        rgb[top+12:top+65, cx-43:cx+44] = (42, 127, 127)
        for dx in (-17, 3):
            rgb[top+29:top+48, cx+dx:cx+dx+15] = (251, 245, 226)
            rgb[top+33:top+44, cx+dx+4:cx+dx+11] = (42, 127, 127)
    rgb[185:252, 431:695] = (214, 160, 112)
    rgb[204:231, 461:485] = (150, 90, 45)
    return rgb


def marsh_view(*, height=494, offset=(360, -140), tilt=.1, sign=True, roof=True, cover=True,
               fabric=(82, 111, 69), stripe_color=(175, 177, 169)):
    """Synthetic overhead view. Quest artwork overlaps the coin, with no prompt."""
    width = round(height*1858/988)
    rgb = np.full((height, width, 3), (126, 144, 92), np.uint8)
    y, x = np.ogrid[:height, :width]
    dx = (x - width/2) * 988/height - offset[0]
    dy = (y - height/2) * 988/height - offset[1]
    if roof:
        across = dx*np.cos(tilt) + dy*np.sin(tilt)
        down = dy*np.cos(tilt) - dx*np.sin(tilt)
        stripe = (abs(across) < 76) & (abs(down) < 66)
        rgb[stripe] = fabric
        rgb[stripe & (abs(abs(down)-26) < 13)] = stripe_color
    if sign:
        plum = (42, 34, 48)
        badge = (dx-84)**2 + (dy+98)**2
        rgb[badge < 60**2] = plum
        rgb[badge < 55**2] = (250, 244, 226)
        rgb[badge < 31**2] = plum
        rgb[badge < 23**2] = (255, 201, 105)
        if cover:
            bubble = (dx-11)**2 + (dy+170)**2
            rgb[bubble < 56**2] = plum
            rgb[bubble < 51**2] = (149, 208, 223)
            rgb[(dx > -65) & (dx < 86) & (dy > -108) & (dy < -59)] = (70, 58, 67)
            # The seller nameplate covers most of the upper green band.
            rgb[(dx > -11) & (dx < 51) & (dy > -69) & (dy < -41)] = plum
    return rgb


def town_view(*, name="Biscuit", sign=True, offset=(318, -180)):
    """The distant pin and dark nameplate, with the roof hidden by perspective."""
    rgb = np.full((1080, 1920, 3), (162, 119, 72), np.uint8)
    x, y = 960 + offset[0], 540 + offset[1]
    if sign:
        yy, xx = np.ogrid[-32:32, -32:32]
        dist = xx**2 + yy**2
        badge = rgb[y-99:y-35, x-25:x+39]
        for radius, color in [(32, (42, 34, 48)), (28, (250, 244, 226)),
                              (17, (42, 34, 48)), (13, (255, 201, 105))]:
            badge[dist < radius**2] = color
    rgb[y-15:y+15, x-39:x+39] = (53, 44, 51)
    if name:
        data = np.frombuffer(bytes.fromhex(macro["_STALL_WORDS"][name]), np.uint8)
        mask = np.unpackbits(data).reshape(8, 24)
        text = Image.fromarray(mask).resize((56, 17), Image.Resampling.NEAREST)
        rgb[y-8:y+9, x-28:x+28][np.asarray(text) > 0] = (252, 243, 223)
    return rgb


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

    def watch_walk(self, run):
        """Exercise the real key transitions with a virtual clock and no OS input."""
        walk = SimpleNamespace(now=0, moving=0, held=set(), events=[], frames=[], interrupt=None)

        def keyboard(vk, scan, flags, extra):
            key = next(k for k in "wasd" if Trip.KEYS[k] == (vk, scan))
            if flags == 0:
                self.assertTrue(run.trip.active())
                self.assertNotIn(key, walk.held)
                walk.held.add(key)
            else:
                self.assertEqual(flags, 2)
                walk.held.remove(key)
            walk.events.append(("+" if not flags else "-") + key)

        def advance(seconds):
            walk.now += seconds
            if walk.held:
                walk.moving += seconds
                walk.frames.append("".join(k for k in "wsad" if k in walk.held))
                self.assertLess(len(walk.frames), 200, "Unbounded walk")
                if walk.interrupt:
                    walk.interrupt()
            return run.stop.is_set()

        run.stop.wait.side_effect = advance
        inputs = patch.dict(env, keyboard=keyboard, time=SimpleNamespace(monotonic=lambda: walk.now))
        inputs.start()
        self.addCleanup(inputs.stop)
        self.addCleanup(self.assertFalse, walk.held)
        return walk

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
                walk = self.watch_walk(run)
                visible = {"prompt": False}
                run.capture = Mock(side_effect=lambda: "prompt" if visible["prompt"] or walk.frames else
                                    np.zeros((360, 640, 3), dtype=np.uint8))
                trip.step.side_effect = lambda *args: visible.update(prompt=True)
                trip.wait = Mock(side_effect=lambda detector, timeout: detector(run.capture()))
                with patch.dict(env, has_shop_prompt=lambda frame: isinstance(frame, str) and frame == "prompt",
                                rod_slot=lambda frame: True):
                    self.assertTrue(trip.find_stall())
                trip.locate.assert_called_once_with(place, seeking_seller=True)
                if place == "Town":
                    trip.step.assert_not_called()
                    self.assertEqual(walk.events, ["+w", "-w"])
                else:
                    trip.step.assert_called_once_with("w", .42, False)
                run._report.assert_any_call("Found " + seller + " · Shop / Sell prompt verified")

    def test_seller_search_reverses_probe_and_stops_if_alignment_is_lost(self):
        for area in ("Creek woods", "The marsh"):
            with self.subTest(area=area):
                run = self.session(area, area)
                trip = run.trip
                trip.open_map = Mock(return_value={"current": area, "places": {}})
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
        trip.locate.assert_called_once_with("Town", seeking_seller=True)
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
        walk = self.watch_walk(run)
        run.capture = Mock(side_effect=lambda: "prompt" if walk.frames else
                            np.zeros((360, 640, 3), dtype=np.uint8))
        trip.wait = Mock(side_effect=lambda detector, timeout: detector(run.capture()))
        with patch.dict(env, has_shop_prompt=lambda frame: isinstance(frame, str) and frame == "prompt",
                        rod_slot=lambda frame: True):
            self.assertTrue(trip.find_stall())
        self.assertEqual(run.biome, "Town")
        trip.step.assert_not_called()
        self.assertEqual(walk.events, ["+w", "-w"])
        trip.locate.assert_called_once_with("Town", seeking_seller=True)
        run._report.assert_any_call("Found Biscuit · Shop / Sell prompt verified")

    def test_locked_area_seller_is_not_searched_or_teleported(self):
        run = self.session("Creek woods", "Town")
        trip = run.trip
        trip.open_map = Mock(return_value={"current": "Town", "places": {"Town": (100, 100)}})
        trip.jump = Mock()
        trip.stable_map = Mock(return_value=None)
        with patch.dict(env, has_shop_prompt=lambda frame: False):
            self.assertFalse(trip.find_stall())
        trip.jump.assert_not_called()
        trip.stable_map.assert_called_once_with("Creek woods")
        run._report.assert_called_with("Travel · No verified Go button for Creek Woods")

    def test_unsupported_area_does_not_start_seller_search(self):
        run = self.session("Ice lake", "Ice lake")
        trip = run.trip
        trip.open_map = Mock()
        with patch.dict(env, has_shop_prompt=lambda frame: False):
            self.assertFalse(trip.find_stall())
        trip.open_map.assert_not_called()
        run._report.assert_called_with("No seller route from Ice Lake")

    def sale_session(self, selection="Town", current="Town"):
        run = self.session(selection, current)
        run.auto_sell = True
        run.caught = run.sale_progress = 10
        run.arrived = True
        run.route_phase = ("stale", 1)
        run.last_target = (.6, .3)
        trip = run.trip
        trip.locate = Mock(return_value="spawn")
        trip.step = Mock()
        trip.wait = Mock(side_effect=lambda detect, timeout: detect(run.capture()))
        merchant = Mock(batches=1, failure="Trade failed")
        merchant.trade.return_value = True
        recorder = Mock(enabled=True)
        overrides = patch.dict(env, SaleRecording=lambda: recorder, Merchant=lambda _: merchant,
                               has_shop_prompt=lambda _: True, rod_slot=lambda _: True,
                               bag_count=lambda _: None)
        overrides.start()
        self.addCleanup(overrides.stop)
        return run, trip, merchant, recorder

    def test_stall_needs_both_coin_and_stripes_at_multiple_scales_and_angles(self):
        detect = macro["stall_walk_target"]
        for height, tilt, cover in [(360, -.5, False), (720, 1.3, True), (988, .1, True)]:
            with self.subTest(height=height, tilt=tilt):
                frame = marsh_view(height=height, tilt=tilt, cover=cover)
                x, y = detect("The marsh", frame)
                self.assertAlmostEqual(x, frame.shape[1]/2 + height*360/988, delta=.01*height)
                self.assertAlmostEqual(y, height/2 - height*140/988, delta=.01*height)
                self.assertFalse(macro["has_shop_prompt"](frame))
        self.assertIsNone(detect("The marsh", marsh_view(sign=False)))
        self.assertIsNone(detect("The marsh", marsh_view(roof=False)))
        self.assertIsNone(detect("Ice lake", marsh_view()))
        ambiguous = marsh_view()
        ambiguous[:, :464] = marsh_view(offset=(-360, -100))[:, :464]
        self.assertIsNone(detect("The marsh", ambiguous))

    def test_warm_stalls_still_need_a_coin_and_contrasting_stripes(self):
        detect = macro["stall_walk_target"]
        for area, fabric, light in (("Town", (51, 118, 74), (229, 176, 104)),
                                    ("Creek woods", (188, 111, 69), (182, 178, 109)),
                                    ("The marsh", (100, 116, 40), (187, 166, 121))):
            for height in (720, 1080):
                with self.subTest(area=area, height=height):
                    # At first sighting the Town pin almost touches the top.
                    offset = (360, -338 if area == "Town" else -140)
                    view = dict(height=height, tilt=-.5, offset=offset, cover=False,
                                fabric=fabric, stripe_color=light)
                    frame = marsh_view(**view)
                    x, y = detect(area, frame)
                    self.assertAlmostEqual(x, frame.shape[1]/2 + height*offset[0]/988, delta=.01*height)
                    self.assertAlmostEqual(y, height/2 + height*offset[1]/988, delta=.01*height)
                    self.assertFalse(macro["has_shop_prompt"](frame))
                    self.assertIsNone(detect(area, marsh_view(sign=False, **view)))
                    view["fabric"] = light
                    self.assertIsNone(detect(area, marsh_view(**view)))
                    if area == "Town":
                        view["fabric"] = (188, 111, 69)
                        self.assertIsNone(detect(area, marsh_view(**view)))

    def test_distant_name_against_a_dark_roof(self):
        for label in ("Biscuit", "Sell batch", None):
            with self.subTest(label=label):
                frame = town_view(name=label)
                # A dark beam connects the plate to the scenery.
                frame[320:410, 1210:1245] = (53, 44, 51)
                self.assertEqual(macro["stall_walk_target"]("Town", frame),
                                 (1278, 360) if label == "Biscuit" else None)

    def test_town_distant_pin_requires_biscuit_name_and_coin(self):
        detect = macro["stall_walk_target"]
        frame = town_view()
        self.assertEqual(detect("Town", frame), (1278, 360))
        self.assertFalse(macro["has_shop_prompt"](frame))
        self.assertIsNone(detect("The marsh", frame))
        self.assertIsNone(detect("Town", town_view(sign=False)))
        self.assertIsNone(detect("Town", town_view(name=None)))
        self.assertIsNone(detect("Town", town_view(name="Sell batch")))
        self.assertIsNone(detect("Town", town_view(offset=(318, 60))))
        both = frame.copy()
        both[:, :960] = town_view(offset=(-318, -180))[:, :960]
        self.assertIsNone(detect("Town", both))

    def test_small_town_name_with_dim_strokes_or_light_fringe(self):
        for label in ("Biscuit", "Sell batch"):
            for effect in ("dim", "fringe"):
                with self.subTest(label=label, effect=effect):
                    view = Image.fromarray(town_view(name=label)).resize((1365, 768))
                    frame = np.array(view)
                    patch = frame[245:267, 882:936]
                    ink = patch.min(axis=2) > 158
                    if effect == "dim":
                        # Thin strokes blend with the dark backing.
                        patch[ink & (np.arange(ink.shape[1]) < 18)] = (175, 164, 151)
                    else:
                        # Antialiasing leaves a dim edge next to a clear core.
                        edge = np.roll(ink, 1, axis=1) | np.roll(ink, -1, axis=1)
                        patch[edge & ~ink] = (175, 164, 151)
                    point = macro["stall_walk_target"]("Town", frame)
                    self.assertEqual(bool(point), label == "Biscuit")

    def test_town_pin_touching_bottom_has_no_visible_nameplate(self):
        frame = np.full((480, 853, 3), (127, 133, 85), np.uint8)
        y, x = np.ogrid[:480, :853]
        dist = (x-580)**2 + (y-447)**2
        for radius, color in [(38, (42, 34, 48)), (33, (250, 244, 226)),
                              (17, (42, 34, 48)), (14, (255, 201, 105))]:
            frame[dist < radius**2] = color
        self.assertTrue(list(macro["_coin_signs"](frame, distant=True)))
        self.assertIsNone(macro["stall_walk_target"]("Town", frame))

    def test_biscuit_in_view_interrupts_tilt_before_overhead_search(self):
        run = self.session("Town", "Town")
        trip = run.trip
        trip.step = Mock()
        trip.click_point = Mock()
        trip.wait = lambda detector, timeout: detector(run.capture())
        walk = self.watch_walk(run)
        blank, visible = run.capture.return_value, town_view()
        run.capture.side_effect = lambda: blank if trip.step.call_count < 3 else visible
        trip.spawn_heading = Mock(side_effect=AssertionError("Turned past Biscuit"))
        with patch.dict(env, rod_slot=lambda _: True, has_shop_prompt=lambda _: bool(walk.frames)):
            self.assertTrue(trip.find_stall())
        self.assertEqual([c.args[0] for c in trip.step.call_args_list], ["zoom", "tilt", "zoom"])
        self.assertEqual(walk.frames, ["wd"])
        trip.click_point.assert_not_called()

    def test_uncertain_local_town_view_checks_biscuit_before_probing(self):
        for when in ("found", "hidden", "stopped", "lost"):
            with self.subTest(when=when):
                run = self.session("Town", "Town")
                trip = run.trip
                trip.open_map = Mock(return_value=dict(current="Town", places={}))
                trip.spawn_heading = Mock(side_effect=[(0, .58)] * 2 + [(95, .3)] * 6)
                trip.wait = lambda detector, timeout: detector(run.capture())
                walk = self.watch_walk(run)
                blank, visible = run.capture.return_value, town_view()
                run.capture.return_value = blank

                def step(key, duration, record):
                    if key == "tilt" and duration < 0:
                        if when == "stopped":
                            run.stop.set()
                        if when in ("found", "lost"):
                            run.capture.return_value = visible

                def obstruct():
                    run.capture.return_value = blank

                walk.interrupt = obstruct
                trip.step = Mock(side_effect=step)
                trip.click_point = Mock()
                with patch.dict(env, rod_slot=lambda _: True,
                                has_shop_prompt=lambda _: when == "found" and bool(walk.frames)):
                    self.assertEqual(trip.find_stall(), when == "found")
                actions = [c.args[:2] for c in trip.step.call_args_list]
                self.assertEqual(actions[3], ("tilt", -18))
                walks = [key for key, _ in actions if key not in ("tilt", "zoom", "pan")]
                self.assertEqual(walks, [])
                self.assertEqual(walk.frames, ["wd"] if when in ("found", "lost") else [])
                if when == "hidden":
                    self.assertIn(("tilt", 36), actions)
                    self.assertGreater(trip.spawn_heading.call_count, 1)
                if when == "stopped":
                    self.assertEqual(len(actions), 4)
                trip.click_point.assert_not_called()

    def test_town_recheck_needs_a_confident_matching_heading(self):
        for second, expected in (((.6, .61), "spawn"), ((.6, .59), None), ((-.8, .90), None)):
            with self.subTest(second=second):
                run = self.session("Town", "Town")
                trip = run.trip
                trip.step = Mock()
                trip.spawn_heading = Mock(side_effect=lambda area, f: (.5, .58) if f.shape[0] < 1080 else second)
                with patch.dict(env, rod_slot=lambda _: True, seller_sighting=lambda *_: None):
                    self.assertEqual(trip.locate("Town", seeking_seller=True), expected)
                self.assertEqual(trip.spawn_heading.call_args_list[1].args[1].shape, (1080, 1920, 3))
                camera = ["zoom", "tilt", "zoom"]
                if not expected:
                    camera.extend(["tilt", "tilt", "tilt"])
                self.assertEqual([c.args[0] for c in trip.step.call_args_list], camera)
                self.assertEqual(trip.verified_landmark, expected == "spawn")

    def test_town_waits_for_a_fresh_name_after_a_player_passes(self):
        run = self.session("Town", "Town")
        trip = run.trip
        trip.step = Mock()
        trip.click_point = Mock()
        walk = self.watch_walk(run)
        first = town_view()
        hidden = town_view(name=None)
        closer = town_view(offset=(220, -132))
        run.capture.side_effect = [first, first, hidden, closer, closer]
        trip.wait = lambda detector, timeout: detector(run.capture())
        with patch.dict(env, rod_slot=lambda _: True, has_shop_prompt=lambda _: len(walk.frames) == 2):
            self.assertTrue(trip.find_stall())
        self.assertEqual(walk.frames, ["wd", "wd"])
        self.assertCountEqual(walk.events[2:4], ["-w", "-d"])
        self.assertEqual(walk.events[4:6], ["+w", "+d"])
        trip.step.assert_not_called()
        trip.click_point.assert_not_called()

    def test_visible_stall_guides_walk_until_prompt_then_returns_to_shore(self):
        for area, seller in (("The marsh", "Tansy"), ("Town", "Biscuit"), ("Creek woods", "Hazel")):
            with self.subTest(area=area):
                run, trip, merchant, recording = self.sale_session("Current spot", area)
                walk = self.watch_walk(run)
                views = [marsh_view(offset=p) for p in [(360, -140), (265, -140), (180, -65)]]
                run.capture.side_effect = lambda: views[min(len(walk.frames), 2)]
                trip.click_point = Mock(side_effect=AssertionError("Clicked the sign"))
                with patch.dict(env, has_shop_prompt=lambda _: len(walk.frames) == 3):
                    self.assertFalse(run.visit_stall())
                self.assertEqual(walk.frames, ["d", "wd", "wd"])
                self.assertEqual(walk.events[:2], ["+d", "+w"])
                self.assertCountEqual(walk.events[2:], ["-w", "-d"])
                trip.step.assert_not_called()
                trip.locate.assert_called_once_with(area)  # only on the return
                run._report.assert_any_call("Found " + seller + " · Shop / Sell prompt verified")
                merchant.trade.assert_called_once_with(dry_run=False)
                trip.navigate.assert_called_once_with(area, False)
                recording.finish.assert_called_once_with("Sale complete")

    def test_stall_appearing_during_camera_alignment_interrupts_turns(self):
        run = self.session("The marsh", "The marsh")
        trip = run.trip
        trip.step = Mock()
        trip.wait = lambda detector, timeout: detector(run.capture())
        walk = self.watch_walk(run)
        scene = marsh_view()
        run.capture.side_effect = lambda: scene if trip.step.call_count >= 3 else run.capture.return_value
        heading = Mock(side_effect=AssertionError("Turned past a visible stall"))
        with patch.dict(env, heading=heading, rod_slot=lambda _: True,
                        has_shop_prompt=lambda _: bool(walk.frames)):
            self.assertTrue(trip.find_stall())
        self.assertEqual([c.args[0] for c in trip.step.call_args_list], ["zoom", "tilt", "zoom"])
        self.assertEqual(walk.events, ["+d", "-d"])
        self.assertEqual(trip.travel, [])

    def test_unresponsive_heading_cannot_spin_forever_or_start_walking(self):
        run = self.session("The marsh", "The marsh")
        trip = run.trip
        trip.step = Mock()
        trip.open_map = Mock(return_value={"current": "The marsh", "places": {}})
        with patch.dict(env, heading=lambda *_: (110, .9), rod_slot=lambda _: True):
            self.assertFalse(trip.find_stall())
        self.assertEqual([c.args[0] for c in trip.step.call_args_list],
                         ["zoom", "tilt", "zoom", "pan", "pan"])

    def test_approach_loses_target_or_stalls_without_buying_or_guessing(self):
        for reason in ("lost", "jump", "blocked", "pause", "stop", "no hotbar"):
            with self.subTest(reason=reason):
                run, trip, merchant, _ = self.sale_session("The marsh", "The marsh")
                scene, lost, jumped = marsh_view(), marsh_view(sign=False), marsh_view(offset=(-160, -60))
                run.capture.return_value = scene

                walk = self.watch_walk(run)

                def move():
                    self.assertEqual(walk.held, {"d"})
                    if reason == "lost":
                        run.capture.return_value = lost
                    if reason == "jump":
                        run.capture.return_value = jumped
                    if reason == "pause":
                        trip.paused = True
                    if reason == "stop":
                        run.stop.set()

                walk.interrupt = move
                trip.click_point = Mock()
                with patch.dict(env, has_shop_prompt=lambda _: False,
                                rod_slot=lambda _: None if reason == "no hotbar" else True):
                    stopped = run.visit_stall()
                trip.step.assert_not_called()
                self.assertEqual(walk.events, [] if reason == "no hotbar" else ["+d", "-d"])
                if reason == "blocked":
                    self.assertGreaterEqual(walk.moving, .8)
                    self.assertLess(walk.moving, 1)
                self.assertEqual(stopped, reason in ("pause", "stop", "no hotbar"))
                trip.click_point.assert_not_called()
                merchant.trade.assert_not_called()
                if stopped:
                    self.assertEqual(trip.travel, [])
                    trip.navigate.assert_not_called()
                else:
                    trip.navigate.assert_called_once_with("The marsh", False)

    def test_reversed_probe_uses_second_heading_and_checks_late_prompt(self):
        run, trip, merchant, _ = self.sale_session("The marsh", "The marsh")
        heading = Mock(side_effect=[(45, .4), (2, .8)])
        with patch.dict(env, heading=heading, has_shop_prompt=lambda _: heading.call_count == 2):
            self.assertFalse(run.visit_stall())
        self.assertEqual([c.args[0] for c in trip.step.call_args_list], ["w", "s"])
        self.assertIs(heading.call_args.args[0], macro["shore_data"]()["second_The marsh"])
        merchant.trade.assert_called_once_with(dry_run=False)

    def test_small_travel_still_requires_close_ring_and_real_go(self):
        for scale in (.5, .65):
            with self.subTest(scale=scale):
                size = round(747*scale), round(640*scale)
                for unlocked in (True, False):
                    frame = Image.fromarray(beach_travel(town_go=unlocked))
                    rgb = np.array(frame.resize(size, Image.Resampling.BILINEAR))
                    menu = macro["travel_ui"](rgb)
                    self.assertEqual(menu["current"], "The beach")
                    self.assertEqual("Town" in menu["places"], unlocked)
                    self.assertNotIn("Ice lake", menu["places"])
                    self.assertNotIn("Crystal cave", menu["places"])
                    if unlocked:
                        x, y = menu["places"]["Town"]
                        self.assertAlmostEqual(x, 367*scale, delta=1)
                        self.assertAlmostEqual(y, 218*scale, delta=1)
                    rgb[:round(80*scale), round(640*scale):] = (243, 231, 201)
                    self.assertIsNone(macro["travel_ui"](rgb))

    def test_gold_quest_go_is_a_button_only_with_lettering(self):
        for current in ("The beach", "Creek woods", "The marsh"):
            with self.subTest(current=current):
                frame = beach_travel(current)
                # A gold Town Go beside Your house. The gold quest outline
                # and yellow Lucky Waters card must never count as buttons.
                town = frame[180:257]
                town[(town == (42, 127, 127)).all(axis=2)] = (216, 164, 32)
                town[:2] = (216, 164, 32)
                frame[430:507, 116:695] = (250, 221, 125)
                frame[460:480, 633:657] = (42, 34, 48)
                menu = macro["travel_ui"](frame)
                self.assertEqual(menu["current"], current)
                self.assertEqual(menu["places"]["Town"], (367, 218))
                self.assertNotIn("Crystal cave", menu["places"])
                town[29:48, 345:389] = (216, 164, 32)
                self.assertNotIn("Town", macro["travel_ui"](frame)["places"])

    def test_tracking_four_stripes_under_a_nameplate_and_creek_tint(self):
        for area, fabric, pale in [("The marsh", (83, 138, 74), (178, 189, 183)),
                                   ("Creek woods", (156, 134, 122), (164, 193, 175))]:
            with self.subTest(area=area):
                scene = marsh_view(height=480, roof=False, cover=False, offset=(320, -100))
                y, x = round(240-100*480/988), round(scene.shape[1]/2+320*480/988)
                # Four pale stripes form two separate pairs when the center
                # is hidden. Keep the gold sign in view beside the roof.
                scene[y-52:y+52, x-56:x+14] = fabric
                for dy in (-39, -13, 13, 39):
                    scene[y+dy-6:y+dy+6, x-56:x+14] = pale
                scene[y-6:y+6, x-45:x+6] = (42, 34, 48)
                point = macro["stall_walk_target"](area, scene)
                self.assertIsNotNone(point)
                self.assertAlmostEqual(point[0], x-21, delta=3)
                self.assertAlmostEqual(point[1], y, delta=3)

    def test_lower_coin_near_hotbar_is_not_the_bag(self):
        scene = marsh_view(height=494, roof=False, cover=False, offset=(285, -120))
        # Put the whole sign in the bottom of the view, beside the hotbar.
        scene = np.roll(scene, 310, axis=0)
        self.assertEqual(len(list(macro["_coin_signs"](scene))), 1)
        scene = np.roll(scene, -100, axis=1)
        self.assertEqual(list(macro["_coin_signs"](scene)), [])

    def test_beach_quest_above_split_town_row(self):
        menu = macro["travel_ui"](beach_travel())
        self.assertEqual(menu["current"], "The beach")
        self.assertEqual(menu["places"], {"Town": (367, 218), "Creek woods": (638, 301),
                                          "The marsh": (638, 384)})
        locked = macro["travel_ui"](beach_travel(town_go=False))
        self.assertNotIn("Town", locked["places"])
        # A quest highlight with an active Go is not a second current area.
        back = macro["travel_ui"](beach_travel("Town", gold_quest=True))
        self.assertEqual(back["current"], "Town")
        self.assertEqual(back["places"]["The beach"], (638, 135))

    def test_beach_sale_clicks_go_both_ways_and_keeps_fishing_shore(self):
        for selection in ("Current spot", "The beach", "Bay"):
            with self.subTest(selection=selection):
                run, trip, merchant, _ = self.sale_session(selection, "The beach")
                clicks = []
                # Use the real Travel detector, hover validation, Go and landing
                # checks. Replace only the game window and input for these legs.
                def menu_frame():
                    return beach_travel(trip.current, gold_quest=True)

                def click(point, verify):
                    self.assertTrue(verify(menu_frame()))
                    if trip.current == "The beach":
                        self.assertFalse(verify(beach_travel(town_go=False)))
                        self.assertEqual(point, (367, 218))
                        trip.current = "Town"
                    else:
                        self.assertEqual(point, (638, 135))
                        trip.current = "The beach"
                    clicks.append(point)
                    return True

                walk = self.watch_walk(run)
                trip.open_map = lambda: macro["travel_ui"](menu_frame())
                trip.go = Trip.go.__get__(trip)
                trip.click_point = click
                with patch.dict(env, has_shop_prompt=lambda _: trip.current == "Town" and bool(walk.frames)):
                    self.assertFalse(run.visit_stall())
                self.assertEqual(walk.events, ["+w", "-w"])
                self.assertEqual(clicks, [(367, 218), (638, 135)])
                self.assertEqual([c.args[0] for c in trip.locate.call_args_list], ["Town", "The beach"])
                run._report.assert_any_call("Looking for Biscuit · Town")
                merchant.trade.assert_called_once_with(dry_run=False)
                trip.navigate.assert_called_once_with("The beach", selection == "Bay")
                self.assertEqual(run.biome, "The beach")
                self.assertTrue(run.arrived and run.selling_enabled)
                self.assertEqual(run.sale_progress, 0)

    def test_beach_never_walks_after_failed_go_or_sells_without_a_return_route(self):
        for selection, current, dropped in [("Current spot", "The beach", "Town"),
                                             ("Bay", "The beach", "The beach"),
                                             ("The beach", "Town", None)]:
            with self.subTest(selection=selection, current=current, dropped=dropped):
                run, trip, merchant, _ = self.sale_session(selection, current)
                trip.drop = dropped
                if dropped is None:
                    trip.open_map = Mock(return_value=dict(current="Town", places={"Creek woods": (1, 2)}))
                    trip.stable_map = Mock(return_value=None)
                self.assertTrue(run.visit_stall())
                trip.navigate.assert_not_called()
                if dropped == "The beach":
                    merchant.trade.assert_called_once_with(dry_run=False)
                    self.assertEqual(run.sale_progress, 0)
                else:
                    merchant.trade.assert_not_called()
                    self.assertEqual(run.sale_progress, 10)
                trip.step.assert_not_called()

    def test_sell_from_shore_resets_spawn_and_reacquires_own_route(self):
        for area, via in (("Town", "The marsh"), ("Creek woods", "Town"), ("The marsh", "Town")):
            with self.subTest(area=area):
                run, trip, merchant, recording = self.sale_session("Current spot", area)
                walk = self.watch_walk(run)
                trip.locate.side_effect = [None, "spawn", "spawn"]
                with patch.dict(env, has_shop_prompt=lambda _: trip.step.called or bool(walk.frames),
                                bag_count=Mock(side_effect=[18, 3])):
                    self.assertFalse(run.visit_stall())
                self.assertEqual(trip.travel, [via, area, via, area])
                self.assertEqual(trip.locate.call_count, 3)
                merchant.trade.assert_called_once_with(dry_run=False)
                trip.navigate.assert_called_once_with(area, False)
                self.assertTrue(run.arrived)
                self.assertFalse(run.sale_interrupted or run.recovery_pending)
                self.assertEqual((run.sale_progress, run.caught), (0, 10))
                self.assertIsNone(run.last_target)
                recording.finish.assert_called_once_with("Sale complete")

    def test_existing_prompt_cannot_bypass_destination_or_landing_checks(self):
        for current, selection, buttons in [
                ("Town", "Creek woods", {}), (None, "Town", {"Town": (2, 2)}),
                ("Ice lake", "Current spot", {"Town": (2, 2)}),
                ("Town", "Current spot", None)]:
            with self.subTest(current=current, selection=selection, buttons=buttons):
                run, trip, merchant, recording = self.sale_session(selection, current)
                trip.open_map = Mock(return_value=None if buttons is None else
                                     dict(current=current, places=buttons))
                self.assertTrue(run.visit_stall())
                self.assertEqual(trip.travel, [])
                trip.locate.assert_not_called()
                trip.step.assert_not_called()
                merchant.trade.assert_not_called()
                trip.navigate.assert_not_called()
                self.assertEqual(run.sale_progress, 10)
                recording.finish.assert_called_once_with("Sale interrupted")

    def test_go_to_named_seller_requires_correct_landing_even_with_prompt(self):
        for drop in (True, False):
            with self.subTest(drop=drop):
                run, trip, merchant, _ = self.sale_session("Creek woods", "Town")
                trip.drop = "Creek woods" if drop else None
                self.assertEqual(run.visit_stall(), drop)
                self.assertEqual(trip.travel[0], "Creek woods")
                self.assertEqual(merchant.trade.called, not drop)
                self.assertEqual(trip.navigate.called, not drop)
                if drop:
                    self.assertEqual(trip.travel, ["Creek woods"])

    def test_failed_sale_or_unchanged_bag_never_resumes_fishing(self):
        for traded in (True, False):
            with self.subTest(traded=traded):
                run, trip, merchant, recording = self.sale_session()
                merchant.trade.return_value = traded
                merchant.failure = "Unverified sale"
                with patch.dict(env, bag_count=lambda _: 23):
                    self.assertTrue(run.visit_stall())
                self.assertEqual(trip.travel, [])
                self.assertTrue(run.sale_interrupted)
                self.assertEqual(run.sale_progress, 10)
                trip.navigate.assert_not_called()
                recording.finish.assert_called_once_with("Sale interrupted")

    def test_return_failure_after_sale_never_trades_twice(self):
        run, trip, merchant, recording = self.sale_session()
        trip.drop = "Town"
        self.assertTrue(run.visit_stall())
        self.assertEqual(trip.travel, ["The marsh", "Town"])
        self.assertEqual(run.sale_progress, 0)
        self.assertTrue(run.sale_interrupted)
        trip.navigate.assert_not_called()
        self.assertFalse(run.visit_stall())
        merchant.trade.assert_called_once()
        recording.finish.assert_called_once_with("Sale complete")

    def test_sale_cancelled_mid_detour_sends_no_more_input(self):
        for interrupt in ("pause", "stop"):
            with self.subTest(interrupt=interrupt):
                run, trip, merchant, _ = self.sale_session()
                trip.interrupt = interrupt
                trip.locate.return_value = None
                with patch.dict(env, has_shop_prompt=lambda _: False):
                    self.assertTrue(run.visit_stall())
                self.assertEqual(trip.travel, ["The marsh"])
                trip.step.assert_not_called()
                merchant.trade.assert_not_called()
                trip.navigate.assert_not_called()

    def test_exhausted_search_returns_once_and_waits_ten_more_fish(self):
        for area, via, steps in (("Town", "The marsh", 0), ("Creek woods", "Town", 24),
                                 ("The marsh", "Town", 24)):
            with self.subTest(area=area):
                run, trip, merchant, recording = self.sale_session(area, area)
                walk = self.watch_walk(run)
                with patch.dict(env, has_shop_prompt=lambda _: False, heading=lambda *_: (0, .9)):
                    self.assertFalse(run.visit_stall())
                self.assertEqual(trip.step.call_count, steps)
                if area == "Town":
                    self.assertEqual(walk.events, ["+w", "-w"])
                    self.assertAlmostEqual(walk.moving, 2, delta=.05)
                self.assertEqual(trip.travel, [via, area])
                trip.navigate.assert_called_once_with(area, False)
                merchant.trade.assert_not_called()
                recording.finish.assert_called_once_with("Stall not found")
                self.assertEqual(run.sale_progress, 0)
                self.assertFalse(run.recovery_pending)
                self.assertFalse(run.visit_stall())
                self.assertEqual(trip.step.call_count, steps)

    def test_town_walks_forward_until_biscuit_then_tracks_and_returns(self):
        # A different view after leaving spawn is expected. The old W/S
        # search aborted here because the pavement no longer matched.
        for selection, current, after in (("Town", "Town", 4), ("Current spot", "Town", 2),
                                          ("The beach", "The beach", 6), ("Bay", "The beach", 3)):
            with self.subTest(selection=selection, after=after):
                run, trip, merchant, recording = self.sale_session(selection, current)
                walk = self.watch_walk(run)
                hidden, visible = run.capture.return_value, town_view()
                run.capture.side_effect = lambda: visible if len(walk.frames) >= after else hidden
                trip.spawn_heading = Mock(side_effect=AssertionError("Compared the walk to spawn"))
                trip.click_point = Mock(side_effect=AssertionError("Clicked a marker"))
                with patch.dict(env, has_shop_prompt=lambda _: "wd" in walk.frames):
                    self.assertFalse(run.visit_stall())
                trip.step.assert_not_called()
                self.assertEqual(walk.frames, ["w"] * 50 + ["wd"])
                self.assertEqual(walk.events[:4], ["+w", "-w", "+w", "+d"])
                self.assertCountEqual(walk.events[4:], ["-w", "-d"])
                run._report.assert_any_call("Found Biscuit · Shop / Sell prompt verified")
                merchant.trade.assert_called_once_with(dry_run=False)
                trip.navigate.assert_called_once_with(current, selection == "Bay")
                recording.finish.assert_called_once_with("Sale complete")
                self.assertEqual(run.sale_progress, 0)

    def test_town_hands_off_from_name_to_awning_until_shop_prompt(self):
        run, trip, merchant, _ = self.sale_session()
        blank = np.zeros((1080, 1920, 3), np.uint8)
        walk = self.watch_walk(run)
        views = [town_view(offset=(420, -310))]
        # As the name disappears behind the coin, the warm awning stays
        # visible. Keep the same viewport throughout the approach.
        for offset in ((330, -180), (305, -70)):
            roof = marsh_view(height=1080, tilt=-.5, offset=offset, cover=False,
                              fabric=(51, 118, 74), stripe_color=(229, 176, 104))
            left = (roof.shape[1] - 1920)//2
            views.append(roof[:, left:left+1920])
        views.append(blank)
        run.capture.side_effect = lambda: blank if len(walk.frames) < 50 else views[len(walk.frames)-50]
        trip.click_point = Mock(side_effect=AssertionError("Clicked a marker"))
        with patch.dict(env, has_shop_prompt=lambda _: len(walk.frames) == 53):
            self.assertFalse(run.visit_stall())
        self.assertEqual(walk.frames, ["w"] * 50 + ["wd", "wd", "d"])
        self.assertEqual(walk.events, ["+w", "-w", "+w", "+d", "-w", "-d"])
        trip.step.assert_not_called()
        merchant.trade.assert_called_once_with(dry_run=False)
        trip.navigate.assert_called_once_with("Town", False)

    def test_town_landing_holds_forward_before_steering_right(self):
        for source in ("The beach", "Town"):
            with self.subTest(source=source):
                run = self.session("Town", source)
                trip = run.trip
                walk = self.watch_walk(run)
                trip.step = Mock()
                trip.click_point = Mock()
                # A same-area trip first needs a detour to reset from shore.
                if source == "Town":
                    trip.locate = Mock(side_effect=[None, "spawn"])
                else:
                    trip.spawn_heading = Mock(return_value=(7.6, .83))
                blank = run.capture.return_value
                name = town_view()
                moving = marsh_view(offset=(360, -210))
                right = marsh_view(offset=(360, -110))

                def view():
                    if not trip.traveled:
                        return blank
                    # A distant name on arrival must not skip the forward leg.
                    if walk.moving < 1.8:
                        return name
                    # The last frame while W is held differs from the
                    # stationary pair as the camera catches up.
                    return moving if "w" in walk.held else right

                run.capture.side_effect = view
                with patch.dict(env, rod_slot=lambda _: True,
                                has_shop_prompt=lambda _: walk.frames.count("d") == 7):
                    self.assertTrue(trip.find_stall())
                self.assertEqual(trip.travel, ["Town"] if source != "Town" else ["The marsh", "Town"])
                if source == "Town":
                    trip.locate.assert_called_with("Town", seeking_seller=True, after_jump=True)
                else:
                    self.assertEqual([c.args[0] for c in trip.step.call_args_list], ["zoom", "tilt", "zoom"])
                    trip.spawn_heading.assert_called_once()
                self.assertEqual(walk.frames, ["w"] * 50 + ["d"] * 7)
                self.assertEqual(walk.events, ["+w", "-w", "+d", "-d"])
                trip.click_point.assert_not_called()

    def test_fresh_woods_and_marsh_look_down_before_following_the_stall(self):
        for area in ("Creek woods", "The marsh"):
            with self.subTest(area=area):
                run = self.session(area, "Town")
                trip = run.trip
                walk = self.watch_walk(run)
                trip.step = Mock()
                trip.spawn_heading = Mock(side_effect=AssertionError("Turned past a visible vendor"))
                trip.click_point = Mock()
                # Initial perspective differs from the overhead view.
                before = marsh_view(offset=(-360, -100))
                overhead = marsh_view(offset=(360, -100))
                run.capture.side_effect = lambda: overhead if trip.step.called else before
                with patch.dict(env, rod_slot=lambda _: True,
                                has_shop_prompt=lambda _: len(walk.frames) >= 5):
                    self.assertTrue(trip.find_stall())
                self.assertEqual(trip.travel, [area])
                self.assertEqual([c.args for c in trip.step.call_args_list],
                                 [("tilt", 44, False), ("zoom", -26, False)])
                self.assertEqual(walk.frames, ["d"] * 5)
                self.assertEqual(walk.events, ["+d", "-d"])
                trip.click_point.assert_not_called()

    def test_quest_hidden_hazel_coin_requires_both_name_and_nearby_roof(self):
        for label, roof, offset in (("Hazel", True, -328), ("Hazel", False, -328),
                                    ("Hazel", True, -120), ("Biscuit", True, -328)):
            with self.subTest(label=label, roof=roof, offset=offset):
                frame = marsh_view(height=988, tilt=0, offset=(0, offset), sign=False,
                                   roof=roof, fabric=(188, 111, 69), stripe_color=(182, 178, 109))
                bits = np.unpackbits(np.frombuffer(bytes.fromhex(macro["_STALL_WORDS"][label]), np.uint8))
                letters = np.asarray(Image.fromarray(bits.reshape(8, 24)).resize((44, 17), Image.Resampling.NEAREST))
                x, y = frame.shape[1]//2, 114
                frame[y-15:y+15, x-33:x+33] = (64, 47, 48)
                frame[y-8:y+9, x-22:x+22][letters > 0] = (252, 243, 223)
                target = macro["stall_walk_target"]("Creek woods", frame)
                self.assertEqual(bool(target), label == "Hazel" and roof and offset == -328)
                self.assertIsNone(macro["stall_walk_target"]("The marsh", frame))

    def test_held_movement_releases_on_capture_error(self):
        run = self.session("The marsh", "The marsh")
        walk = self.watch_walk(run)
        frame = marsh_view(offset=(300, -220))
        run.capture.side_effect = [frame, frame, OSError("Lost capture")]
        with patch.dict(env, rod_slot=lambda _: True), self.assertRaises(OSError):
            run.trip.find_stall()
        self.assertEqual(walk.events[:2], ["+w", "+d"])
        self.assertCountEqual(walk.events[2:], ["-w", "-d"])
        self.assertFalse(walk.held)

    def test_forward_search_stops_on_interrupt_or_missing_hotbar(self):
        for reason in ("stop", "pause", "no hotbar"):
            with self.subTest(reason=reason):
                run, trip, merchant, recording = self.sale_session()

                walk = self.watch_walk(run)

                def interrupt():
                    if len(walk.frames) == 2:
                        if reason == "stop":
                            run.stop.set()
                        if reason == "pause":
                            trip.paused = True

                walk.interrupt = interrupt
                trip.click_point = Mock()
                with patch.dict(env, has_shop_prompt=lambda _: False,
                                rod_slot=lambda _: True if len(walk.frames) < 2 else None):
                    self.assertTrue(run.visit_stall())
                trip.step.assert_not_called()
                self.assertEqual(walk.events, ["+w", "-w"])
                self.assertEqual(walk.frames, ["w", "w"])
                merchant.trade.assert_not_called()
                trip.click_point.assert_not_called()
                trip.navigate.assert_not_called()
                self.assertEqual(trip.travel, [])
                self.assertEqual(run.sale_progress, 10)
                recording.finish.assert_called_once_with("Sale interrupted")

    def test_only_ten_collected_fish_trigger_each_sale(self):
        run = self.fishing_session()
        run.auto_sell = True
        run.check_existing = False
        run.reel = Mock(return_value=True)
        run.remember_spot = run.move = run.click = Mock()
        run.cast = Mock(return_value=(True, True))
        run.wait_for_bite = Mock(return_value=(.5, .4))
        run.capture = Mock(return_value="game")
        run.open_crate = Mock(return_value=True)
        visits = []

        def collect(marker):
            # The crate counts in the session total, never toward a sale.
            run.capture.side_effect = (["crate"] if run.caught == 5
                                       else ["card", "card", "game", "game"])
            self.assertTrue(run.collect())
            run.capture.side_effect = None

        def visit():
            visits.append(run.caught)
            run.sale_progress = 0
            return len(visits) == 2

        run.finish_bite = collect
        run._visit_stall = visit
        clock = Mock(monotonic=Mock(side_effect=range(500)))
        bag = Mock(return_value=900)
        with patch.dict(env, time=clock, rod_slot=lambda _: True, bag_count=bag,
                        bounds=lambda _: (0, 0, 800, 600), title_play_target=lambda _: None,
                        catch_dialog=lambda f: f == "card", crate_prompt=lambda f: f == "crate",
                        SaleRecording=Mock()):
            self.assertTrue(run.fish())
        self.assertEqual(visits, [11, 21])
        self.assertEqual(run.cast.call_count, 21)
        run.open_crate.assert_called_once()
        bag.assert_not_called()

    def test_never_sell_in_simple_disabled_unsupported_or_mid_cast(self):
        for reason in ("simple", "disabled", "unsupported", "line_out", "collect_pending",
                       "retract_pending", "sale_interrupted"):
            with self.subTest(reason=reason):
                run, trip, merchant, _ = self.sale_session()
                if reason == "disabled":
                    run.auto_sell = False
                elif reason == "unsupported":
                    run.biome = "Ice lake"
                else:
                    setattr(run, reason, True)
                self.assertFalse(run.visit_stall())
                self.assertEqual(trip.readings, [])
                merchant.trade.assert_not_called()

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

    @staticmethod
    def ocean_view(path=None, entry=None, edge=None):
        rgb = np.full((270, 480, 3), (107, 146, 60), np.uint8)
        if path is not None:
            rgb[30:160, 224+path:256+path] = (193, 136, 68)
        if entry is not None:
            rgb[:entry, :310] = (202, 145, 74)
        if edge is not None:
            rgb[:edge+70] = (42, 72, 97)
            rgb[edge:, :310] = (202, 145, 74)
        return rgb

    def test_ocean_requires_hedges_and_a_dock_with_water_on_two_sides(self):
        for scale in (1, 2, 4):
            with self.subTest(scale=scale):
                path = self.ocean_view(path=42)
                dock = self.ocean_view(edge=112)
                for image in (path, dock):
                    scaled = np.asarray(Image.fromarray(image).resize((480*scale, 270*scale)))
                    if image is path:
                        self.assertAlmostEqual(macro["town_path_offset"](scaled), 42, delta=2)
                        self.assertEqual(macro["town_dock"](scaled), (None, None))
                    else:
                        self.assertIsNone(macro["town_path_offset"](scaled))
                        self.assertAlmostEqual(macro["town_dock"](scaled)[1], 112, delta=3)
                path[:, 282:] = 0
                self.assertIsNone(macro["town_path_offset"](path))
                dock[112:, 310:] = (107, 146, 60)
                self.assertIsNone(macro["town_dock"](dock)[1])

    def test_ocean_side_after_sale_uses_town_spawn_and_verifies_each_leg(self):
        for selection in ("Town", "Current spot"):
            with self.subTest(selection=selection):
                run, trip, merchant, recording = self.sale_session(selection, "Town")
                run.ocean_side = True
                trip.spawn_heading = Mock(side_effect=[(0, .87), (8, .87)])
                blank = self.ocean_view()
                # The shop and Travel are mocked, the walk reads synthetic terrain.
                def start_walk(place, bay):
                    run.capture.side_effect = iter([blank]*3 + [self.ocean_view(path=38),
                        self.ocean_view(path=0), self.ocean_view(entry=90),
                        self.ocean_view(edge=60), self.ocean_view(edge=112)])
                    return Trip.navigate(trip, place, bay)
                trip.navigate = start_walk
                self.assertFalse(run.visit_stall())
                merchant.trade.assert_called_once_with(dry_run=False)
                recording.finish.assert_called_once_with("Sale complete")
                self.assertEqual(trip.travel, ["The marsh", "Town"])
                self.assertEqual([call.args[0] for call in trip.step.call_args_list],
                                 ["pan", "w", "d", "w", "w", "w"])
                self.assertTrue(run.arrived and run.ocean_side)
                self.assertTrue(.38 < run.aim[0] < .62 and .16 < run.aim[1] < .31)
                self.assertEqual(run.biome, "Town")
                self.assertEqual(run.sale_progress, 0)
                self.assert_cast_after_walk(run, self.ocean_view(edge=112))

    def test_ocean_side_missing_landmark_or_interruption_stops_movement(self):
        for reason, count in (("heading", 0), ("hedges", 1), ("entry", 2),
                              ("water", 3), ("stop", 1), ("focus", 1)):
            with self.subTest(reason=reason):
                run = self.session("Town", "Town")
                trip = run.trip
                trip.spawn_heading = Mock(return_value=(8, .3 if reason == "heading" else .85))
                blank = self.ocean_view()
                path = blank if reason == "hedges" else self.ocean_view(path=0)
                entry = blank if reason == "entry" else self.ocean_view(entry=114)
                run.capture.side_effect = [blank, path, entry, blank]

                def interrupt(*args):
                    if reason == "stop":
                        run.stop.set()
                    elif reason == "focus":
                        trip.paused = True

                trip.step = Mock(side_effect=interrupt)
                with patch.dict(env, rod_slot=lambda frame: True):
                    self.assertIsNone(trip._ocean_route("Town", "spawn"))
                self.assertEqual(trip.step.call_count, count)
                run.center_pointer.assert_not_called()

    def test_ocean_side_checks_open_water_even_on_existing_dock(self):
        run = self.session("Town", "Town")
        run.ocean_side = True
        trip = run.trip
        run.capture.return_value = self.ocean_view(edge=110)
        trip.step, trip.locate = Mock(), Mock()
        with patch.dict(env, rod_slot=lambda frame: True):
            self.assertIsNotNone(Trip.navigate(trip, "Town", False))
            for unsafe in (None, (.75, .25), (.46, .56)):
                with patch.dict(env, water_target=lambda frame, **kwargs: unsafe):
                    self.assertIsNone(Trip.navigate(trip, "Town", False))
        self.assertFalse(trip.travel or trip.step.called or trip.locate.called)

    def assert_cast_after_walk(self, run, frame):
        """Exercise the fishing loop through equip, mouse down/up and waiting for a bite."""
        self.assertTrue(run.arrived)
        self.assertFalse(run.line_out or run.check_existing or run.sale_interrupted)
        run.capture.side_effect = [frame] * 4
        run.recover_current_screen = Mock(return_value=False)
        run.key, run.move = Mock(), Mock()
        run.wait_for_bite = Mock(side_effect=lambda timeout: run.stop.set())
        mouse = Mock()
        meter = Mock(side_effect=[(65, 0), (97, 100)])
        with patch.dict(env, rod_slot=lambda _: run.key.called, mouse=mouse,
                        bounds=lambda hwnd: (0, 0, 1920, 1080), get_cursor=lambda _: True,
                        charge_meter=meter), patch.dict(env, ScreenCapture=MagicMock()):
            self.assertFalse(run.fish())
        run.key.assert_called_once_with(0x31, 0x02)
        x, y = run.default_aim
        run.move.assert_called_once_with(round(1920*x), round(1080*y))
        self.assertEqual([call.args[0] for call in mouse.call_args_list], [1, 2, 4])
        self.assertFalse(run.held)
        self.assertTrue(run.line_out)
        run.wait_for_bite.assert_called_once_with(macro["BITE_TIMEOUT"])

    @staticmethod
    def fork_views(area):
        marsh = area == "The marsh"
        half = 36 if marsh else 23
        blank = np.full((270, 480, 3), (54, 130, 42), np.uint8)
        fork = blank.copy()
        fork[:, 212:268] = (150, 126, 74)
        fork[135-half:135+half, 265:] = (150, 116, 63)
        path = blank.copy()
        path[:, 240-half:240+half] = (160, 102, 49)
        dock = np.full_like(blank, (147, 107, 69) if marsh else (35, 73, 97))
        dock[112:, 240-half:240+half] = (160, 102, 49)
        return blank, fork, path, dock

    def test_ocean_forks_walk_turn_verify_dock_and_start_fishing_after_sale(self):
        for area in ("Creek woods", "The marsh"):
            with self.subTest(area=area):
                run, trip, merchant, _ = self.sale_session(area, area)
                run.ocean_side = True
                trip.spawn_heading = Mock(return_value=(macro["OCEAN_HEADINGS"][area], .89))
                blank, fork, path, dock = self.fork_views(area)

                def start_walk(place, bay):
                    run.capture.side_effect = [blank, blank, fork, path, path, dock]
                    return Trip.navigate(trip, place, bay)

                trip.navigate = start_walk
                with patch.dict(env, heading=lambda ref, frame: (88, .89)):
                    self.assertFalse(run.visit_stall())
                merchant.trade.assert_called_once_with(dry_run=False)
                self.assertEqual(trip.travel, ["Town", area])
                self.assertEqual([call.args[0] for call in trip.step.call_args_list],
                                 ["w", "pan", "w", "w"])
                self.assertTrue(.38 <= run.aim[0] <= .62 and .16 <= run.aim[1] <= .31)
                self.assert_cast_after_walk(run, dock)

    def test_ocean_forks_stop_on_missing_landmarks_wrong_turn_or_no_progress(self):
        for area in ("Creek woods", "The marsh"):
            for reason, count in (("junction", 1), ("turn", 2), ("path", 2), ("pier", 3),
                                  ("edge", 4), ("no progress", 5)):
                with self.subTest(area=area, reason=reason):
                    run = self.session(area, area)
                    trip = run.trip
                    trip.step = Mock()
                    trip.spawn_heading = Mock(return_value=(macro["OCEAN_HEADINGS"][area], .88))
                    blank, fork, path, dock = self.fork_views(area)
                    near = np.roll(dock, -40, axis=0)
                    frames = [blank, fork, path, path, near, near]
                    frames[count] = near if reason == "no progress" else blank
                    run.capture.side_effect = frames
                    turn = 0 if reason == "turn" else 88
                    with patch.dict(env, rod_slot=lambda frame: True,
                                    heading=lambda *args: (turn, .95)):
                        self.assertIsNone(trip._ocean_route(area, "spawn"))
                    self.assertEqual(trip.step.call_count, count)
                    self.assertFalse(run.arrived)
                    run.center_pointer.assert_not_called()

    def test_ocean_aligns_to_the_walk_without_turning_back_to_pond(self):
        for area, desired in macro["OCEAN_HEADINGS"].items():
            with self.subTest(area=area), patch.dict(env, rod_slot=lambda _: True):
                run = self.session(area, area)
                trip = run.trip
                trip.step = Mock()
                trip.spawn_heading = Mock(return_value=(desired, .92))
                self.assertEqual(trip.locate(area, ocean=True), "spawn")
                trip.step.assert_not_called()
                trip.spawn_heading.side_effect = [(0, .94), (0, .93), (desired, .89)]
                self.assertEqual(trip.locate(area, ocean=True), "spawn")
                pans = [c.args[1] for c in trip.step.call_args_list if c.args[0] == "pan"]
                self.assertEqual(pans, [round(desired / 1.615)])
                self.assertTrue(trip.verified_landmark)

    def test_ocean_alignment_stops_on_stale_or_worsening_drift(self):
        for next_offset in (30, -35):
            run = self.session()
            trip = run.trip
            trip.step = Mock()
            with patch.dict(env, rod_slot=lambda _: True):
                measure = Mock(side_effect=[30, next_offset])
                self.assertIsNone(trip._line_up(run.capture(), measure))
            trip.step.assert_called_once_with("d", 30/76, False)

    def test_ocean_dock_requires_deck_and_clear_water_ahead_and_on_both_sides(self):
        for area in ("Creek woods", "The marsh"):
            blank, fork, path, dock = self.fork_views(area)
            edge = macro["ocean_edge"]
            for view in (blank, fork, path, np.full_like(dock, dock[0, 0])):
                self.assertIsNone(edge(view, area))
            self.assertAlmostEqual(edge(dock, area), 112, delta=3)
            for left, right in [(100, 198), (283, 380), (130, 360)]:
                blocked = dock.copy()
                blocked[40:145, left:right] = (47, 126, 53)
                self.assertIsNone(edge(blocked, area))
            if area == "The marsh":
                self.assertIsNone(macro["water_target"](dock, ocean=True))
                self.assertIsNotNone(macro["water_target"](dock, ocean=True, heat=True))

    def test_local_bay_selection_survives_sale_in_its_own_area(self):
        for area in ("Town", "Creek woods", "The marsh", "The beach"):
            for selection in (area, "Current spot"):
                with self.subTest(area=area, selection=selection):
                    run, trip, merchant, _ = self.sale_session(selection, area)
                    run.select_shore(selection, ocean=True)
                    self.assertFalse(run.visit_stall())
                    merchant.trade.assert_called_once_with(dry_run=False)
                    self.assertEqual(run.biome, area)
                    self.assertTrue(run.ocean_side)
                    trip.navigate.assert_called_once_with(area, area == "The beach")
                    if area == "The beach":
                        self.assertEqual(trip.travel, ["Town", "The beach"])
                        self.assertEqual(run.aim, macro["ROUTES"][area, True][2])
                    else:
                        self.assertNotIn("The beach", trip.travel)
                        trip.locate.assert_any_call(area, ocean=True)

    def test_current_spot_keeps_the_area_on_play_and_route_recovery(self):
        for area in ("Town", "Creek woods", "The marsh", "The beach", "Crystal cave", "Ice lake"):
            for event in ("play", "reset"):
                with self.subTest(area=area, event=event):
                    run = self.session("Current spot", area)
                    run.select_shore("Current spot", ocean=True)
                    if event == "play":
                        with patch.dict(env, rod_slot=lambda _: True):
                            self.assertFalse(run.resume_after_play())
                    else:
                        self.assertTrue(run.trip.reset_route())
                    self.assertEqual(run.biome, area)
                    self.assertEqual(run.ocean_side, area not in ("Crystal cave", "Ice lake"))
                    self.assertEqual(run.bay, area == "The beach")

    def test_ranked_beach_pond_overrides_local_bay_only_after_verified_sale(self):
        for ranked, batches in [(False, 1), (True, 0), (True, 1)]:
            with self.subTest(ranked=ranked, batches=batches):
                run, trip, merchant, _ = self.sale_session("The beach", "The beach")
                run.select_shore("The beach", ocean=True)
                run.best_spot = ranked
                merchant.batches = batches
                trip.open_map = lambda: dict(current=trip.current, places={
                    p: (1, 2) for p in ("Town", "The beach") if p != trip.current})
                self.assertFalse(run.visit_stall())
                bay = not (ranked and batches)
                self.assertEqual((run.biome, run.ocean_side, run.bay), ("The beach", bay, bay))
                trip.navigate.assert_called_once_with("The beach", bay)
                self.assertEqual(run.aim, macro["ROUTES"]["The beach", bay][2])
                self.assert_cast_after_walk(run, run.capture.return_value)

    def test_best_spot_uses_go_buttons_and_falls_back_in_order(self):
        best = macro["best_return"]
        self.assertIsNone(best(None))
        self.assertIsNone(best(dict(current=None, places={"Crystal cave": (1, 2)})))
        self.assertIsNone(best(dict(current="Ice lake", places={})))
        # The Beach quest card is first and Ice Lake and Crystal Cave are locked.
        self.assertEqual(best(macro["travel_ui"](beach_travel("Town", gold_quest=True))), "The beach")
        ranked = ["Crystal cave", "The beach", "The marsh", "Creek woods", "Town"]
        for index, area in enumerate(ranked):
            with self.subTest(area=area):
                run, trip, merchant, _ = self.sale_session()
                run.best_spot = True
                allowed = set(ranked[index:])
                trip.open_map = lambda: dict(current=trip.current, places={
                    p: (1, 2) for p in allowed if p != trip.current})
                self.assertFalse(run.visit_stall())
                merchant.trade.assert_called_once_with(dry_run=False)
                self.assertEqual((run.biome, run.bay), (area, False))
                self.assertEqual(run.ocean_side, index >= 2)
                self.assertEqual(trip.travel, [] if area == "Town" else [area])
                trip.navigate.assert_called_once_with(area, False)
                self.assert_cast_after_walk(run, run.capture.return_value)

    def test_crystal_cave_uses_quartz_and_returns_to_pond_on_repeated_sales(self):
        for choice in ("Current spot", "Crystal cave", "Bay"):
            with self.subTest(choice=choice):
                current = "The beach" if choice == "Bay" else "Crystal cave"
                run, trip, merchant, _ = self.sale_session(choice, current)
                run.best_spot = True
                for _ in range(2):
                    run.sale_progress = 10
                    self.assertFalse(run.visit_stall())
                    self.assertEqual((run.biome, run.bay), ("Crystal cave", False))
                    self.assertTrue(run.selling_enabled and run.arrived)
                    self.assertFalse(run.ocean_side)
                    self.assertEqual(run.sale_progress, 0)
                self.assertEqual(trip.travel, ["Town", "Crystal cave"] * 2)
                self.assertEqual(merchant.trade.call_count, 2)
                # Already at a prompt, with no observed walk to retrace.
                # The Town hops above reset spawn, the merchant stays local.
                self.assertEqual([call.args[0] for call in run._report.call_args_list
                                  if call.args[0].startswith("Looking for ")],
                                 (["Looking for Biscuit · Town"] if choice == "Bay" else
                                  ["Looking for Quartz · Crystal Cave"]) +
                                 ["Looking for Quartz · Crystal Cave"])
                self.assert_cast_after_walk(run, run.capture.return_value)

    @staticmethod
    def cave_views():
        floor = np.full((144, 256, 3), (22, 18, 135), np.uint8)
        floor[:, :, 2] = np.random.default_rng(74).integers(70, 151, (144, 256))
        stairs = np.full_like(floor, (21, 19, 105))
        stairs[24:102:7, 94:162, 2] = 143
        pond = np.full_like(floor, (26, 19, 125))
        pond[:72, 148:] = (150, 175, 250)
        return floor, stairs, pond

    def test_cave_junction_drift_and_stairs_need_distinct_landmarks(self):
        floor, stairs, pond = self.cave_views()
        relief, offset = macro["cave_floor"], macro["cave_offset"]
        for shift in (-21, 0, 14):
            displaced = relief(np.roll(floor, shift, axis=1))
            self.assertEqual(offset(relief(floor), displaced), shift)
            self.assertEqual(macro["cave_stairs"](np.roll(stairs, shift, axis=1)), shift)
        self.assertIsNone(offset(relief(floor), relief(stairs)))
        self.assertIsNone(offset(relief(pond), relief(pond)))
        self.assertIsNone(macro["cave_stairs"](pond))
        self.assertIsNone(macro["cave_stairs"](floor))
        self.assertIsNone(macro["stall_walk_target"]("Crystal cave", marsh_view()))

    def test_quartz_walk_retraces_live_fork_checks_stairs_and_casts(self):
        for case in ("verified", "lost fork", "no stairs", "wrong bank", "no sale"):
            with self.subTest(case=case):
                run, trip, merchant, _ = self.sale_session("Current spot", "Crystal cave")
                run.best_spot = True
                walk = self.watch_walk(run)
                floor, stairs, pond = self.cave_views()
                prompt = floor.copy()
                merchant.trade.return_value = case != "no sale"
                def capture():
                    if "d" in walk.held:
                        if walk.now < 4.2:
                            return np.roll(floor, -round(walk.now*76), axis=1)
                        return prompt
                    if not trip.step.called:
                        return prompt if walk.now else floor
                    if trip.step.call_args.args[0] == "a":
                        return stairs if case == "lost fork" else np.roll(floor, -63, axis=1)
                    if "w" in walk.held or walk.events[-1] == "-w":
                        return pond
                    return floor if case == "no stairs" else stairs
                run.capture.side_effect = capture
                with patch.dict(env, has_shop_prompt=lambda v: v is prompt,
                                endpoint_offset=lambda *_: (.73, -4, 2),
                                match_bank=lambda *_: (9, .2 if case == "wrong bank" else .68)):
                    self.assertEqual(run.visit_stall(), case == "no sale")
                self.assertEqual(walk.events[:2], ["+d", "-d"])
                self.assertGreaterEqual(walk.moving, 4.2)
                self.assertFalse(walk.held)
                merchant.trade.assert_called_once_with(dry_run=False)
                run._report.assert_any_call("Looking for Quartz · Crystal Cave")
                if case == "no sale":
                    self.assertTrue(run.sale_interrupted)
                    trip.step.assert_not_called()
                    self.assertEqual(trip.travel, [])
                elif case == "verified":
                    self.assertEqual(walk.events, ["+d", "-d", "+w", "-w"])
                    self.assertEqual(trip.travel, [])
                    self.assertEqual([c.args[0] for c in trip.step.call_args_list], ["a", "w"])
                    self.assertAlmostEqual(trip.step.call_args_list[0].args[1], 4.235-.77, delta=.08)
                    trip.navigate.assert_not_called()
                    self.assertAlmostEqual(run.default_aim[1], .38)
                    self.assert_cast_after_walk(run, pond)
                else:
                    self.assertEqual(trip.travel, ["Town", "Crystal cave"])
                    trip.navigate.assert_called_once_with("Crystal cave", False)
                    self.assertEqual(bool("+w" in walk.events), case == "wrong bank")

    def test_quartz_interrupt_stall_and_missing_banner_release_movement(self):
        for cause in ("pause", "stop", "static", "missing", "no HUD"):
            with self.subTest(cause=cause):
                run, trip, merchant, _ = self.sale_session("Crystal cave", "Crystal cave")
                walk = self.watch_walk(run)
                floor = self.cave_views()[0]
                if cause == "pause":
                    walk.interrupt = lambda: setattr(trip, "paused", True)
                if cause == "stop":
                    walk.interrupt = run.stop.set
                run.capture.side_effect = lambda: (np.roll(floor, -round(walk.now*76), axis=1)
                                                   if cause == "missing" else floor)
                with patch.dict(env, has_shop_prompt=lambda _: False,
                                rod_slot=lambda _: None if cause == "no HUD" and walk.held else True):
                    self.assertEqual(run.visit_stall(), cause not in ("static", "missing"))
                self.assertEqual(walk.events, ["+d", "-d"])
                self.assertFalse(walk.held)
                self.assertLessEqual(walk.moving, 8.1 if cause == "missing" else 1.1)
                merchant.trade.assert_not_called()

    def test_best_spot_never_advances_on_failed_sale_or_unverified_landing(self):
        for reason in ("trade", "empty", "dropped", "locked", "wrong seller area"):
            with self.subTest(reason=reason):
                run, trip, merchant, _ = self.sale_session("The beach", "The beach")
                run.best_spot = True
                if reason == "trade":
                    merchant.trade.return_value = False
                elif reason == "empty":
                    merchant.batches = 0
                elif reason == "dropped":
                    trip.drop = "Crystal cave"
                elif reason == "locked":
                    trip.open_map = Mock(return_value=dict(current="The beach", places={}))
                    trip.stable_map = Mock(return_value=None)
                else:
                    merchant.trade.side_effect = lambda **kw: setattr(trip, "current", "The marsh") or True
                self.assertEqual(run.visit_stall(), reason != "empty")
                self.assertEqual(run.biome, "The beach")
                self.assertEqual(merchant.trade.call_count, int(reason != "locked"))
                if reason == "empty":
                    trip.navigate.assert_called_once_with("The beach", False)
                else:
                    trip.navigate.assert_not_called()

    def test_seller_camera_memory_requires_verified_trade_and_fresh_sighting(self):
        for success in (True, False):
            with self.subTest(success=success):
                area = "The marsh"
                run, trip, merchant, _ = self.sale_session(area, "Town")
                merchant.trade.return_value = success
                view = marsh_view()
                run.capture.return_value = view
                trip._approach_stall = Mock(return_value=True)
                with patch.dict(env, has_shop_prompt=lambda _: False):
                    self.assertEqual(run.visit_stall(), not success)
                self.assertEqual(area in run.stall_views, success)
                if not success:
                    continue
                self.assertEqual(run.stall_views[area].shape, (20, 180, 6))
                trip.step.reset_mock()
                trip.spawn_heading = Mock(side_effect=AssertionError("Overran fresh sighting"))
                with patch.dict(env, heading=lambda ref, frame: (25., .91),
                                seller_sighting=lambda *a: (123, 45) if trip.step.call_count == 3 else None):
                    self.assertEqual(Trip.locate(trip, area, seeking_seller=True, after_jump=True), "seller")
                self.assertEqual([call.args[0] for call in trip.step.call_args_list], ["tilt", "zoom", "pan"])
                self.assertLess(trip.step.call_args.args[1], 0)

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

    def test_no_recovery_detour_when_destination_is_locked(self):
        run = self.session("Creek woods", "The marsh")
        run.trip.open_map = Mock(return_value=dict(current="The marsh", places={"Town": (1, 2)}))
        self.assertTrue(run.request_recovery("Unknown shore"))
        self.assertFalse(run.travel_to_water())
        self.assertTrue(run.travel_to_water())
        self.assertEqual(run.trip.travel, [])
        run.trip.navigate.assert_not_called()

    def test_go_cannot_reacquire_a_button_in_a_different_area(self):
        trip = self.session("Town", "The marsh").trip
        initial = dict(current="The marsh", places={"Town": (1, 2)})
        changed = dict(current="Creek woods", places={"Town": (1, 2)})
        trip.click_point = Mock(side_effect=lambda p, verify: verify(changed))
        trip.stable_map = Mock(return_value=changed)
        with patch.dict(env, travel_ui=lambda frame: frame):
            self.assertFalse(Trip.go(trip, "Town", initial))
        trip.click_point.assert_called_once()
        trip.stable_map.assert_called_once_with("Town")
        self.assertFalse(trip.traveled)

    def test_detour_checks_return_button_after_cooldown(self):
        for current in ("The marsh", "Creek woods"):
            with self.subTest(current=current):
                trip = self.session("Town", "Town").trip
                trip.open_map = Mock(return_value=dict(current="The marsh", places={}))
                buttons = {} if current == "The marsh" else {"Town": (1, 2)}
                trip.stable_map = Mock(return_value=dict(current=current, places=buttons))
                self.assertFalse(trip.jump("Town", dict(current="Town",
                                                        places={"The marsh": (3, 4)})))
                self.assertEqual(trip.travel, ["The marsh"])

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
