"""Replay shop interactions with a virtual clock, no screen capture or input."""
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
Merchant = macro["Merchant"]
env = Merchant.__init__.__globals__


def hazel_stall(*, count="13", price="764", header_count="13", header_price="764",
                hover=False, cursor=False, coin=True, loaded=True, enabled=True, dialog=False):
    """Synthetic Sell tab with a separate small tray header and large offer."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    panel = frame[144:930, 158:1762]
    panel[:] = (243, 230, 200)
    plum = (42, 34, 48)

    def word(label, x, y, width, height, color=plum):
        data = np.frombuffer(bytes.fromhex(macro["_STALL_WORDS"][label]), np.uint8)
        mask = np.unpackbits(data).reshape(8, 24)
        stamp(mask, x, y, width, height, color)

    def stamp(mask, x, y, width, height, color):
        scaled = Image.fromarray(mask).resize((width, height), Image.Resampling.NEAREST)
        panel[y:y+height, x:x+width][np.asarray(scaled) > 0] = color

    def number(value, x, y, height, color=plum):
        for digit in value:
            if digit == ",":
                # A thousands separator sits below the baseline and has
                # more space after it than neighboring digits.
                panel[y+height-4:y+height+int(height*.14), x:x+int(height*.13)] = color
                x += round(height*.35)
                continue
            width = round(height * (.42 if digit == "1" else .58))
            glyph = macro["_BAG_DIGITS"][int(digit)].reshape(16, 10)
            stamp(glyph, x, y, width, height, color)
            x += width + round(height * .12)
        return x

    if dialog:
        frame[:] = 0
        panel = frame[431:821, 570:1350]
        panel[:] = (250, 241, 219)
        panel[278:342, 460:671] = (176, 218, 204)
        word("Cancel", 135, 296, 94, 31)
        word("Sell batch", 490, 296, 62, 31)
        word("Sell batch", 191, 91, 62, 32)
        x = number(count, 266, 91, 32)
        word("fish", x+10, 91, 59, 32)
        word("for", x+83, 91, 45, 32)
        end = number(price, x+143, 91, 32)
        word("?", end, 91, 16, 32)
        return frame

    word("Buy", 466, 43, 57, 34)
    word("Sell", 698, 43, 58, 34)
    word("Close", 1537, 48, 18, 18)
    word("YOURS", 31, 127, 122, 29)
    word("SELLING", 816, 127, 152, 29)
    panel[256:278, 72:194] = plum
    if not loaded:
        word("Select all", 420, 131, 96, 22)
        for x in (381, 555):
            panel[133:151, x:x+3] = plum
        return frame

    word("Take all back", 1387, 131, 144, 22)
    panel[260:282, 850:1010] = plum
    x = number(header_count, 985, 131, 23)
    word("fish", x+6, 130, 41, 24)
    panel[144:148, x+56:x+60] = plum
    word("+", x+68, 138, 14, 15)
    end = number(header_price, x+84, 131, 23)
    panel[133:154, end+6:end+65] = plum  # coins

    color = (176, 218, 204) if enabled else (190, 190, 190)
    panel[656:746, 814:1571] = color
    size = 35 if hover else 32
    word("Sell batch", 1019, 684, 68 if hover else 62, size)
    x = number(count, 1101 if hover else 1094, 685, size)
    word("fish", x+10, 683, 59, size+2)
    teal = (25, 95, 91)
    word("+", x+82, 694, 21, 22, teal)
    end = number(price, x+107, 685, size, teal)
    if coin:
        panel[676:724, end+10:end+58] = plum
        panel[681:719, end+15:end+53] = (255, 200, 105)
    if cursor:
        panel[701:727, 1472:1489] = plum
        panel[704:724, 1475:1486] = 255
    return frame


class Shop(macro["Trip"]):
    """Use Trip.wait's real polling loop against synthetic panel observations."""

    def __init__(self, *, batches=1, drop_add=0, drop_sell=0, sale_delay=0, after_sell=None):
        self.now = 0.0
        self.run = SimpleNamespace(capture=self.capture, center_pointer=Mock(), report=Mock(),
                                   stop=SimpleNamespace(wait=self.advance, is_set=lambda: False))
        self.open = self.selected = self.paused = False
        self.batches = batches
        self.drop_add = drop_add
        self.drop_sell = drop_sell
        self.sale_delay = sale_delay
        self.after_sell = after_sell
        self.tray = self.clear_at = None
        self.actions = []
        self.prompt_clicks = 0
        self.terms = (1, [np.ones((16, 12), bool), np.eye(16, 12, dtype=bool)])

    def active(self):
        return not self.paused

    def advance(self, seconds):
        self.now += seconds
        if self.now > 120:
            raise AssertionError("Shop did not finish within two simulated minutes")
        if self.clear_at is not None and self.now >= self.clear_at:
            self.batches -= 1
            self.tray = self.clear_at = None
        return False

    def step(self, key, duration, record):
        assert self.active() and not self.open and key == "e"
        self.open = True
        self.advance(duration)

    def capture(self):
        if not self.open:
            return "prompt"
        staged = self.tray is not None
        stock = self.selected and self.batches > int(staged)
        return dict(selected=self.selected, stock=stock, batch=staged, ready=staged,
                    terms=self.terms if staged else None,
                    tray_id=self.tray, scale=1.0, x=(1547, 56), tab=(660, 57),
                    add=(460, 141) if stock else None,
                    sell=(1194, 701) if self.selected else None,
                    take_back=(1460, 141) if staged else None)

    def click_point(self, point, verify):
        self.advance(.08)
        panel = self.capture()
        if not self.active() or not verify(panel):
            return False
        if panel == "prompt":
            self.prompt_clicks += 1
            self.open = True
            return True
        controls = ("x", "tab", "add", "sell", "take_back")
        name = min((n for n in controls if panel[n]),
                   key=lambda n: sum((a-b)**2 for a, b in zip(panel[n], point)))
        self.actions.append(name)
        if name == "tab":
            self.selected = True
        elif name == "add":
            if self.drop_add:
                self.drop_add -= 1
            else:
                self.tray = (bytes([self.batches]), 0)
        elif name == "sell":
            if self.after_sell == "pause":
                self.paused = True
            elif self.after_sell == "change":
                self.tray = (b"different fish", 0)
            elif self.drop_sell:
                self.drop_sell -= 1
            else:
                self.clear_at = self.now + self.sale_delay
        elif name == "take_back":
            self.tray = None
        elif name == "x":
            self.open = False
        self.advance(.074 + .34)
        return True

    def trade(self, dry_run=False):
        clock = SimpleNamespace(monotonic=lambda: self.now)
        with patch.dict(env, time=clock, stall_ui=lambda f: f if isinstance(f, dict) else None,
                        shop_prompt_point=lambda f: (10, 10) if f == "prompt" else None):
            return Merchant(self).trade(dry_run=dry_run)


class ShopTests(unittest.TestCase):
    def test_fishing_run_through_shop_and_back_to_shore(self):
        for batches, dropped, outcome in [(2, 0, "Sale complete"), (0, 0, "No eligible fish"),
                                          (1, 5, "Sale interrupted")]:
            with self.subTest(batches=batches, dropped=dropped):
                trip = Shop(batches=batches, drop_sell=dropped)
                run = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
                run.stop.wait = trip.advance
                run.active = trip.active
                run.sale_progress = run.caught = 10
                run.auto_sell = True
                run.capture = trip.capture
                run.move = run.center_pointer = Mock()
                trip.run = run
                trip.box = (0, 0, 800, 600)
                trip.open_map = Mock(return_value=dict(current="The marsh", places={}))
                trip.back_to_game = Mock(return_value=True)
                trip.locate = Mock(return_value="spawn")
                trip.navigate = Mock(return_value=(.4, .25))
                recording = Mock(enabled=True)
                with patch.dict(env, Trip=lambda _: trip, SaleRecording=lambda: recording,
                                mouse=Mock(), bag_count=lambda _: trip.batches,
                                time=SimpleNamespace(monotonic=lambda: trip.now),
                                stall_ui=lambda f: f if isinstance(f, dict) else None,
                                shop_prompt_point=lambda f: (10, 10) if f == "prompt" else None):
                    self.assertEqual(run.visit_stall(), bool(dropped))
                recording.finish.assert_called_once_with(outcome)
                self.assertIsNone(run.sale_recording)
                self.assertEqual(trip.prompt_clicks, 1)
                self.assertFalse(trip.open)
                self.assertEqual(trip.actions.count("sell"), 3 if dropped else batches)
                if dropped:
                    self.assertTrue(run.sale_interrupted)
                    self.assertEqual(run.sale_progress, 10)
                    self.assertIn("take_back", trip.actions)
                    trip.navigate.assert_not_called()
                else:
                    trip.locate.assert_called_once_with("The marsh")
                    trip.navigate.assert_called_once_with("The marsh", False)
                    self.assertTrue(run.arrived)
                    self.assertEqual(run.sale_progress, 0)
                    self.assertEqual(run.aim, (.4, .25))

    def test_same_batch_reappearing_after_a_clear_is_not_resold(self):
        shop = Shop(batches=2)
        capture = shop.capture

        def identical():
            frame = capture()
            if isinstance(frame, dict) and frame["batch"]:
                frame["tray_id"] = (b"repeated fish", 0)
            return frame

        shop.run.capture = shop.capture = identical
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "add", "take_back", "x"])

    def test_select_all_and_protected_remainder(self):
        shop = Shop()
        capture = shop.capture

        def select_all():
            frame = capture()
            if isinstance(frame, dict):
                frame["add_label"] = "Select all"
                frame["disabled"] = not shop.batches
            return frame

        shop.run.capture = shop.capture = select_all
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "x"])
        shop.run.report.assert_any_call("Fish stall · Select all (1/3)")

    def test_dropped_sell(self):
        for dropped in (1, 2):
            with self.subTest(dropped=dropped):
                shop = Shop(drop_sell=dropped)
                self.assertTrue(shop.trade())
                self.assertEqual(shop.actions, ["tab", "add"] + ["sell"] * (dropped+1) + ["x"])

    def test_dropped_add_all(self):
        shop = Shop(drop_add=2)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "add", "add", "sell", "x"])

    def test_add_all_never_stages(self):
        shop = Shop(drop_add=100)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("add"), 3)
        self.assertNotIn("sell", shop.actions)

    def test_delayed_sale(self):
        shop = Shop(sale_delay=.95)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "x"])

    def test_timeout_limits_retries(self):
        shop = Shop(drop_sell=100)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("sell"), 3)
        self.assertEqual(shop.actions.count("add"), 1)

    def test_two_batches(self):
        shop = Shop(batches=2)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "add", "sell", "x"])

    def test_next_batch_after_dropped_clicks(self):
        shop = Shop(batches=2, drop_sell=2, sale_delay=.95)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "sell", "sell", "add", "sell", "x"])

    def test_no_fish(self):
        shop = Shop(batches=0)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "x"])

    def test_pause_prevents_further_input(self):
        shop = Shop(after_sell="pause")
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell"])

    def test_pixel_variation_allowed_only_in_names(self):
        merchant = Merchant(Shop())
        merchant.tray_id = (b"8 fish 7488", 0)
        self.assertTrue(merchant._same_tray(dict(tray_id=(b"8 fish 7488", 0b101))))
        self.assertFalse(merchant._same_tray(dict(tray_id=(b"8 fish 7489", 0))))
        self.assertFalse(merchant._same_tray(dict(tray_id=(b"8 fish 7488", 0xffff))))
        self.assertFalse(merchant._same_tray(dict(tray_id=None)))

    def test_replaced_tray_stops_retries(self):
        shop = Shop(after_sell="change")
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("sell"), 1)

    def test_unrecognized_price_prevents_sell(self):
        shop = Shop()
        original = shop.capture

        def no_price():
            panel = original()
            if isinstance(panel, dict):
                panel["tray_id"] = None
            return panel

        shop.run.capture = no_price
        self.assertFalse(shop.trade())
        self.assertNotIn("sell", shop.actions)

    def test_do_not_take_over_existing_tray(self):
        shop = Shop()
        shop.tray = (b"already loaded", 0)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions, ["tab"])

    def test_unreadable_offer_and_price_change_prevent_sell(self):
        for when in ("missing", "settling", "hover"):
            with self.subTest(when=when):
                shop = Shop()
                capture = shop.capture
                clicks = shop.click_point
                seen = 0

                def frame():
                    nonlocal seen
                    panel = capture()
                    if isinstance(panel, dict) and panel["batch"]:
                        seen += 1
                        if when == "missing":
                            panel["terms"] = None
                        elif when == "settling" and seen >= 3:
                            panel["terms"] = (1, [shop.terms[1][0], ~shop.terms[1][1]])
                    return panel

                def click(point, verify):
                    if when == "hover" and shop.tray and point[1] == 701:
                        changed = capture()
                        changed["terms"] = (1, [shop.terms[1][0], ~shop.terms[1][1]])
                        self.assertFalse(verify(changed))
                        return False
                    return clicks(point, verify)

                shop.run.capture, shop.click_point = frame, click
                self.assertFalse(shop.trade())
                self.assertEqual(shop.prompt_clicks, 1)
                self.assertNotIn("sell", shop.actions)
                self.assertIn("take_back", shop.actions)

    def test_no_confirmation_credit_for_skipped_click(self):
        trip = Shop()
        trip.open = trip.selected = True
        trip.click_point = Mock(return_value=False)
        with patch.dict(env, time=SimpleNamespace(monotonic=lambda: trip.now),
                        stall_ui=lambda f: f):
            self.assertIsNone(Merchant(trip)._confirm(trip.terms, (12, 34)))
        trip.click_point.assert_called_once()

    def test_sold_toast_delays_close_without_another_click(self):
        for delay in (5.5, 30):
            with self.subTest(delay=delay):
                shop = Shop()
                capture = shop.capture
                covered_at = []

                def covered():
                    view = capture()
                    if view == "prompt" and "x" in shop.actions:
                        if not covered_at:
                            covered_at.append(shop.now)
                        if shop.now - covered_at[0] < delay:
                            return "Sold toast over the prompt"
                    return view

                shop.run.capture = covered
                self.assertEqual(shop.trade(), delay == 5.5)
                self.assertEqual(shop.actions, ["tab", "add", "sell", "x"])

    def test_unverified_close_fails_even_after_tray_clears(self):
        shop = Shop()
        click = shop.click_point

        def stuck(point, verify):
            if point[1] == 56:
                return False
            return click(point, verify)

        shop.click_point = stuck
        self.assertFalse(shop.trade())
        self.assertTrue(shop.open)
        self.assertEqual(shop.actions, ["tab", "add", "sell"])

    def test_preexisting_tray_is_not_closed_on_hover(self):
        shop = Shop()
        shop.open = shop.selected = True
        clear = shop.capture()
        shop.tray = (b"new tray", 0)
        with patch.dict(env, stall_ui=lambda f: f):
            self.assertFalse(Merchant(shop)._click(clear, "x"))
        self.assertEqual(shop.actions, [])

    def test_preview_never_sells(self):
        for flag in (True, None, 0):
            with self.subTest(dry_run=flag):
                shop = Shop()
                self.assertTrue(shop.trade(flag))
                self.assertEqual(shop.actions, ["tab", "add", "take_back", "x"])


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def timeline(self, folder):
        text = (folder / "timeline.js").read_text(encoding="utf8")
        self.assertTrue(text.startswith("window.sale=") and text.endswith(";"))
        return json.loads(text[len("window.sale="):-1])

    def test_shop_only_and_normalized_clicks(self):
        recording = macro["SaleRecording"](self.directory)
        self.assertTrue(recording.enabled)
        self.assertTrue((recording.path / "index.html").is_file())
        image = np.zeros((900, 1600, 3), dtype=np.uint8)
        recording.observe(image, force=True)
        self.assertEqual(list(recording.path.glob("*.jpg")), [])
        recording.in_shop = True
        recording.observe(image, force=True)
        recording.note("Mouse down", (1200, 225))
        recording.finish("Sale complete")
        self.assertFalse(recording.in_shop)
        recording.observe(image, force=True)
        timeline = self.timeline(recording.path)
        self.assertEqual(timeline["status"], "Sale complete")
        self.assertEqual(timeline["events"][-1]["event"], "Sale complete")
        points = [e["point"] for e in timeline["events"] if "point" in e]
        self.assertEqual(points, [[.75, .25]])
        files = list(recording.path.glob("*.jpg"))
        self.assertEqual(len(files), 1)
        with Image.open(files[0]) as saved:
            self.assertEqual(saved.size, (1280, 720))

    def test_finish_even_when_trade_raises(self):
        run = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
        run.auto_sell = True
        run.sale_progress = macro["SALE_AT"]
        run._visit_stall = Mock(side_effect=RuntimeError("interrupted"))
        with patch.dict(env, replay_root=lambda: self.directory):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                run.visit_stall()
        self.assertIsNone(run.sale_recording)
        folder, = self.directory.glob("Sale-*")
        self.assertEqual(self.timeline(folder)["status"], "Sale interrupted")
        self.assertEqual(list(folder.glob("*.jpg")), [])

    def test_only_three_owned_replays_kept(self):
        # Different timestamps keep the expected order independent of UUIDs.
        older = []
        for n in range(4):
            folder = self.directory / f"Sale-20200101-00000{n}-0123abcd"
            folder.mkdir()
            (folder / "timeline.js").touch()
            if n:
                (folder / ".sale-replay").touch()
            older.append(folder)
        newest = macro["SaleRecording"](self.directory)
        newest.finish("Sale complete")
        self.assertTrue((older[0] / "timeline.js").exists())  # No ownership marker
        self.assertFalse(older[1].exists())
        self.assertEqual({p.parent for p in self.directory.glob("Sale-*/.sale-replay")},
                         {older[2], older[3], newest.path})

    def test_frame_limit_preserves_events_without_broken_links(self):
        recording = macro["SaleRecording"](self.directory)
        recording.in_shop = True
        image = np.zeros((8, 16, 3), dtype=np.uint8)
        recording.note("Opened stall")
        for _ in range(242):
            recording.observe(image, force=True)
        recording.finish("Sale complete")
        files = sorted(p.name for p in recording.path.glob("*.jpg"))
        self.assertEqual(len(files), 240)
        self.assertEqual((files[0], files[-1]), ("00003.jpg", "00242.jpg"))
        events = self.timeline(recording.path)["events"]
        self.assertIn("Opened stall", [e["event"] for e in events])
        self.assertEqual(files, [e["frame"] for e in events if "frame" in e])


class UpdatedShopTests(unittest.TestCase):
    def test_mint_button_matches_tray_across_scales_and_hover(self):
        for changes in ({}, dict(hover=True, cursor=True),
                        dict(count="9", header_count="9", price="3512", header_price="3512")):
            panel = Image.fromarray(hazel_stall(**changes)[144:930, 158:1762])
            for width in (1604, 1280, 890):
                with self.subTest(width=width, changes=changes):
                    resized = panel.resize((width, round(width*786/1604)), Image.Resampling.BILINEAR)
                    ui = macro["stall_ui"](np.asarray(resized))
                    self.assertTrue(ui["ready"] and ui["sell"] and ui["terms"])
                    self.assertEqual(ui["terms"][0], len(changes.get("count", "13")))
                    self.assertTrue(ui["batch"] and ui["take_back"])

    def test_recorded_coins_spacing_and_gray_edges_on_hover(self):
        frame = hazel_stall(count="18", header_count="18", price="1,362", header_price="1,362")
        panel = frame[144:930, 158:1762]
        # In Biscuit's stall the gap between the i and n in coins is
        # wider than the gap between several digits of the price.
        row = panel[140, 1140:1320, 0] < 100
        end = 1140 + np.flatnonzero(row)[-1] + 1
        panel[131:155, end-30:end-24] = (243, 230, 200)
        panel[133, end-24:end] = 130
        panel[260, 880:960] = 130
        start = macro["stall_ui"](frame)
        self.assertTrue(start["ready"])
        merchant = Merchant(Shop())
        merchant.tray_id = start["tray_id"]
        panel[133, end-24:end] = 140
        panel[260, 880:960] = 140
        self.assertTrue(merchant._same_tray(macro["stall_ui"](frame)))
        panel[133, end-24:end] = 220
        self.assertFalse(merchant._same_tray(macro["stall_ui"](frame)))

    def test_summary_alone_during_redraw_does_not_confirm_sale(self):
        frame = hazel_stall()
        panel = frame[144:930, 158:1762]
        panel[120:163, 1370:1550] = (243, 230, 200)
        panel[200:344, 833:1040] = (243, 230, 200)
        ui = macro["stall_ui"](frame)
        self.assertFalse(Merchant._clear(ui))
        self.assertIsNone(ui["sell"])

    def test_large_offer_survives_spacing_scaling_and_hover(self):
        for hover in (False, True):
            for width in (1612, 1280, 890):
                with self.subTest(hover=hover, width=width):
                    frame = hazel_stall(count="493", header_count="493", price="7,042",
                                        header_price="7,042", hover=hover, cursor=hover)
                    panel = Image.fromarray(frame[144:930, 158:1762])
                    scaled = panel.resize((width, round(width*786/1604)), Image.Resampling.BILINEAR)
                    ui = macro["stall_ui"](np.asarray(scaled))
                    self.assertTrue(ui["ready"] and ui["batch"] and ui["take_back"])
                    self.assertEqual(ui["terms"][0], 3)
                    self.assertIsNone(ui["terms"][1][4])
                    (left, top), (right, bottom) = ui["sell_bounds"]
                    x, y = ui["sell"]
                    self.assertTrue(left < x < right and top < y < bottom)

    def test_large_offer_checks_every_digit_and_separator_before_clicking(self):
        for count, price in [("492", "7,042"), ("493", "7,043"), ("493", "7,142"),
                             ("493", "7042"), ("493", "70,42")]:
            with self.subTest(count=count, price=price):
                frame = hazel_stall(count=count, price=price, header_count="493", header_price="7,042")
                ui = macro["stall_ui"](frame)
                self.assertFalse(ui["ready"])
                self.assertIsNone(ui["sell"])

    def test_large_batch_clicks_the_verified_button_and_waits_for_clear(self):
        trip = Shop()
        merchant = Merchant(trip)
        amounts = dict(count="493", header_count="493", price="7,042", header_price="7,042")
        empty, loaded = hazel_stall(loaded=False), hazel_stall(**amounts)
        hovered = hazel_stall(hover=True, cursor=True, **amounts)
        clicks = []
        trip.run.capture = lambda: loaded if len(clicks) == 1 else empty
        trip.wait = lambda check, timeout: check(trip.run.capture())

        def click(point, verify):
            self.assertTrue(verify(hovered if clicks else empty))
            clicks.append(point)
            return True

        trip.click_point = click
        staged = merchant._stage(macro["stall_ui"](empty))
        self.assertIsNotNone(staged)
        self.assertTrue(merchant._clear(merchant._sell(staged)))
        self.assertEqual(len(clicks), 2)
        self.assertEqual(clicks[1], staged["sell"])
        dialog = hazel_stall(dialog=True, **amounts)
        self.assertIsNotNone(macro["sale_confirmation"](dialog, staged["terms"]))
        dialog = hazel_stall(dialog=True, **dict(amounts, price="7,142"))
        self.assertIsNone(macro["sale_confirmation"](dialog, staged["terms"]))

    def test_no_sell_target_for_mismatch_disabled_or_missing_coin(self):
        for changes in (dict(count="12"), dict(price="784"), dict(header_count="3"),
                        dict(header_price="704"), dict(coin=False), dict(enabled=False)):
            with self.subTest(changes=changes):
                ui = macro["stall_ui"](hazel_stall(**changes))
                self.assertTrue(ui["batch"] and ui["take_back"])
                self.assertFalse(ui["ready"])
                self.assertIsNone(ui["terms"])
                self.assertIsNone(ui["sell"])

    def test_cards_redrawing_with_take_back_visible_cannot_confirm_sale(self):
        frame = hazel_stall()
        frame[144+260:144+282, 158+850:158+1010] = (243, 230, 200)
        ui = macro["stall_ui"](frame)
        self.assertFalse(ui["ready"])
        self.assertIsNone(ui["sell"])
        self.assertFalse(Merchant._clear(ui))

    def test_select_all_mint_click_and_verified_clear_from_pixels(self):
        trip = Shop()
        merchant = Merchant(trip)
        empty = hazel_stall(loaded=False)
        loaded = hazel_stall()
        hovered = hazel_stall(hover=True, cursor=True)
        clicks = []
        trip.run.capture = Mock(side_effect=lambda: loaded if len(clicks) == 1 else empty)
        trip.wait = lambda detector, timeout: detector(trip.run.capture())

        def click(point, verify):
            self.assertTrue(verify(hovered if clicks else empty))
            clicks.append(point)
            return True

        trip.click_point = click
        start = macro["stall_ui"](empty)
        self.assertEqual(start["add_label"], "Select all")
        staged = merchant._stage(start)
        self.assertTrue(staged["ready"])
        result = merchant._sell(staged)
        self.assertTrue(merchant._clear(result))
        self.assertEqual(len(clicks), 2)
        self.assertLess(clicks[0][0], 800)
        x, y = clicks[1]
        self.assertTrue(1550 < x < 1710 and 800 < y < 890)
        self.assertGreaterEqual(trip.run.capture.call_count, 5)

    def test_confirmation_pixels_must_match_the_mint_offer(self):
        terms = macro["stall_ui"](hazel_stall())["terms"]
        confirm = macro["sale_confirmation"]
        dialog = hazel_stall(dialog=True)
        point = confirm(dialog, terms)
        self.assertIsNotNone(point)
        self.assertEqual(confirm(dialog, terms, point), point)
        self.assertIsNone(confirm(dialog, terms, (0, 0)))
        self.assertIsNone(confirm(hazel_stall(dialog=True, count="12"), terms))
        self.assertIsNone(confirm(hazel_stall(dialog=True, price="704"), terms))

    def test_changed_or_displaced_offer_during_hover_cancels_click(self):
        trip = Shop()
        merchant = Merchant(trip)
        start = macro["stall_ui"](hazel_stall())
        merchant.tray_id = start["tray_id"]
        for fresh in (hazel_stall(price="784", header_price="784"),
                      hazel_stall(count="12", header_count="12"),
                      hazel_stall(enabled=False), np.roll(hazel_stall(), 105, axis=1)):
            trip.click_point = lambda point, verify: verify(fresh)
            self.assertFalse(merchant._click(start, "sell"))

    def test_compact_map_has_split_top_row(self):
        # The short Town card and the neighboring House card share one row.
        rgb = np.zeros((740, 1200, 3), dtype=np.uint8)
        for i, (base, icon) in enumerate([
                ((232,194,122), (192,86,47)), ((127,176,105), (62,125,70)),
                ((143,163,122), (107,127,58)), ((191,227,242), (79,134,184))]):
            y = 180+i*88
            edge = 630 if not i else 910
            rgb[y:y+80,206:310] = base
            rgb[y+25:y+55,235:274] = icon
            rgb[y:y+80,310:edge] = (247,214,150) if i == 2 else (250,241,219)
            if i != 2:
                rgb[y+12:y+68,edge-102:edge-10] = (42,127,127)
                rgb[y+31:y+49,edge-72:edge-40] = (251,251,248)
        rgb[180:260,634:910] = (214,160,112)
        rgb[204:234,665:690] = (150,90,45)
        rgb[100:152,865:917] = (250,241,219)
        rgb[102:150,867:915] = 0
        menu = macro["travel_ui"](rgb)
        self.assertIsNotNone(menu)
        self.assertEqual(menu["current"], "The marsh")
        self.assertEqual(menu["places"]["Town"], (574,220))
        self.assertEqual(menu["places"]["Ice lake"], (854,484))
        # A second current-area highlight is an ambiguous transition.
        rgb[180:260, 310:630] = (247, 214, 150)
        self.assertIsNone(macro["travel_ui"](rgb))

    def test_wait_for_map_to_stop_moving(self):
        trip = Shop()
        menus = [{"places": {"Ice lake": (1244,y)}} for y in (696,729,800,800,800)]
        trip.run.capture = Mock(side_effect=menus)
        clock = SimpleNamespace(monotonic=lambda: trip.now)
        with patch.dict(env, travel_ui=lambda frame: frame, time=clock):
            self.assertEqual(trip.stable_map("Ice lake"), menus[-1])
        self.assertEqual(trip.run.capture.call_count, 5)

    def test_confirmation_retry_does_not_restage_fish(self):
        for dropped in (0,1,2,3):
            with self.subTest(dropped=dropped):
                trip = Shop()
                trip.open = trip.selected = True
                trip.tray = (b"fish", 12)
                panel = trip.capture()
                original = panel["terms"]
                merchant = Merchant(trip)
                dialog = "confirmation"
                def click(point, verify):
                    if "sell" not in trip.actions:
                        self.assertTrue(verify(panel))
                        trip.actions.append("sell")
                    else:
                        self.assertTrue(verify(dialog))
                        trip.actions.append("confirm")
                        if trip.actions.count("confirm") > dropped:
                            trip.tray = None
                    return True
                def confirm(frame, terms, point=None):
                    if frame == dialog and terms is original:
                        return (1222,743)
                trip.run.capture = lambda: dialog if trip.actions and trip.tray else trip.capture()
                trip.click_point = click
                clock = SimpleNamespace(monotonic=lambda: trip.now)
                with patch.dict(env, time=clock, sale_confirmation=confirm,
                                stall_ui=lambda f: f if isinstance(f,dict) else None):
                    result = merchant._sell(panel)
                self.assertEqual(bool(result), dropped<3)
                self.assertEqual(trip.actions, ["sell"]+["confirm"]*min(3, dropped+1))

    def test_reject_unmatched_confirmation_terms(self):
        number = np.ones((16,12), bool)
        zero = np.zeros_like(number)
        original = (2, [number, zero, number, None, zero])
        matches = macro["_terms_match"]
        self.assertTrue(matches(original,original))
        self.assertFalse(matches(None,original))
        self.assertFalse(matches(original,(1,original[1])))
        self.assertFalse(matches(original,(2,[number,number,number,None,zero])))
        self.assertFalse(matches(original,(2,[number,zero,number,None,number])))
        self.assertFalse(matches(original,(2,[number,zero,number,number,zero])))


    def test_prompt_point_from_pixels_requires_title_key_and_icon(self):
        # Reconstruct only the known banner anchors, without a game capture.
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        tile = frame[450:585, 353:927]
        tile[:] = (250, 241, 219)
        tile[24:111, 29:115] = (230, 175, 74)
        tile[30:105, 474:550] = 0
        for name, x, y, scale, color in [
                ("Shop / Sell", 160, 52, (4, 10), 0), ("E", 500, 52, (4, 1), 255)]:
            bits = np.frombuffer(bytes.fromhex(macro["_STALL_WORDS"][name]), np.uint8)
            mask = np.kron(np.unpackbits(bits).reshape(8, 24), np.ones(scale, bool))
            tile[y:y+mask.shape[0], x:x+mask.shape[1]][mask.astype(bool)] = color
        point = macro["shop_prompt_point"]
        self.assertEqual(point(frame), (638, 518))
        for left, right in [(29, 115), (120, 447), (487, 537)]:
            damaged = frame.copy()
            damaged[470:560, 353+left:353+right] = (250, 241, 219)
            self.assertIsNone(point(damaged))
        for invalid in (None, np.zeros((0, 0, 3), np.uint8), np.zeros((100, 100), np.uint8),
                        np.zeros((720, 1280, 4), np.uint8)):
            self.assertIsNone(point(invalid))
            self.assertIsNone(macro["stall_ui"](invalid))

    def test_no_e_after_vanished_or_moved_prompt_focus_loss_or_late_open(self):
        for result in ("gone", "moved", "paused", "late"):
            with self.subTest(result=result):
                trip = Shop()
                trip.step = Mock()
                panel = {"selected": False}

                def click(point, verify):
                    self.assertTrue(verify("prompt"))
                    self.assertFalse(verify("moved"))
                    trip.paused = result == "paused"
                    trip.run.capture = Mock(return_value=panel if result == "late" else result)
                    return False

                trip.click_point = Mock(side_effect=click)
                with patch.dict(env, time=SimpleNamespace(monotonic=lambda: trip.now),
                                stall_ui=lambda frame: panel if frame is panel else None,
                                shop_prompt_point=lambda f: (10, 10) if f == "prompt" else
                                (90, 10) if f == "moved" else None):
                    self.assertEqual(Merchant(trip)._open(), panel if result == "late" else None)
                trip.step.assert_not_called()
                trip.click_point.assert_called_once()

    def test_click_accepted_but_no_panel_uses_e_and_verifies_panel(self):
        for opens in (True, False):
            with self.subTest(opens=opens):
                trip = Shop()
                order = []
                trip.click_point = Mock(side_effect=lambda *args: order.append("click") or True)

                def press(key, duration, record):
                    order.append(key)
                    trip.open = opens

                trip.step = press
                with patch.dict(env, time=SimpleNamespace(monotonic=lambda: trip.now),
                                stall_ui=lambda frame: frame if isinstance(frame, dict) else None,
                                shop_prompt_point=lambda f: (10, 10) if f == "prompt" else None):
                    self.assertEqual(bool(Merchant(trip)._open()), opens)
                self.assertEqual(order, ["click", "e"] * (1 if opens else Merchant.LIMIT))

    def test_shop_prompt_click_opens_panel_without_e_fallback(self):
        trip = Shop()
        panel = {"selected": False}
        opened = {"value": False}
        trip.run.capture = Mock(side_effect=lambda: panel if opened["value"] else "prompt")
        def click(point, verify):
            self.assertTrue(verify("prompt"))
            opened["value"] = True
            return True
        trip.click_point = Mock(side_effect=click)
        trip.step = Mock()
        trip.wait = Mock(side_effect=lambda detector, timeout:
                         panel if detector(panel) and opened["value"] else None)
        merchant = Merchant(trip)
        with patch.dict(env, shop_prompt_point=lambda frame: (10, 10),
                        has_shop_prompt=lambda frame: frame == "prompt",
                        stall_ui=lambda frame: frame if isinstance(frame, dict) else None):
            self.assertIs(merchant._open(), panel)
        trip.click_point.assert_called_once()
        trip.step.assert_not_called()

    def test_shop_prompt_uses_e_only_after_click_fails(self):
        trip = Shop()
        panel = {"selected": False}
        opened = {"value": False}
        trip.run.capture = Mock(side_effect=lambda: panel if opened["value"] else "prompt")
        trip.click_point = Mock(return_value=False)
        def press(key, duration, record):
            self.assertEqual((key, duration, record), ("e", .11, False))
            opened["value"] = True
        trip.step = Mock(side_effect=press)
        trip.wait = Mock(side_effect=lambda detector, timeout:
                         panel if detector(panel) and opened["value"] else None)
        merchant = Merchant(trip)
        with patch.dict(env, shop_prompt_point=lambda frame: (10, 10),
                        has_shop_prompt=lambda frame: frame == "prompt",
                        stall_ui=lambda frame: frame if isinstance(frame, dict) else None):
            self.assertIs(merchant._open(), panel)
        trip.click_point.assert_called_once()
        trip.step.assert_called_once_with("e", .11, False)


class HudTests(unittest.TestCase):
    def test_only_mask_visible_player_list(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[48:210, 1070:1265] = (243, 230, 200)
        frame[117:126, 1120:1132] = frame[284:293, 795:807] = (202, 128, 72)
        floats = macro["bobber_blobs"](frame)
        self.assertEqual(len(floats), 1)
        self.assertAlmostEqual(floats[0][0], 801/1280)
        frame[48:210, 1070:1265] = 0
        frame[117:126, 1120:1132] = (202, 128, 72)
        self.assertEqual(len(macro["bobber_blobs"](frame)), 2)

    def test_marsh_recovery_uses_shaded_water(self):
        frame = np.zeros((540, 960, 3), dtype=np.uint8)
        frame[110:230, 270:506] = (54, 68, 58)
        target = macro["water_target"](frame, retry=True)
        self.assertIsNotNone(target)
        self.assertTrue(270 < 960*target[0] < 506 and 110 < 540*target[1] < 230)
        self.assertIsNone(macro["water_target"](frame))

    def test_shifted_tab_pair_needs_both_labels(self):
        ink = np.zeros((100, 1604), dtype=bool)
        for name, left in (("Buy", 450), ("Sell", 707)):
            bits = bytes.fromhex(macro["_STALL_WORDS"][name])
            pixel = np.unpackbits(np.frombuffer(bits, dtype=np.uint8)).reshape(8,24)
            ink[42:66, left:left+48] = np.repeat(np.repeat(pixel, 2, axis=1), 3, axis=0)
        self.assertEqual(macro["_sell_tab_center"](ink), 731)
        ink[:, :600] = False
        self.assertIsNone(macro["_sell_tab_center"](ink))


class TitleTests(unittest.TestCase):
    @staticmethod
    def title(label="Play"):
        from PIL import ImageDraw, ImageFont
        img = Image.new("RGB", (680, 383), (180, 199, 210))
        draw = ImageDraw.Draw(img)
        # Abstract test swatches for the two halves of the outlined title.
        draw.rectangle((55, 65, 383, 109), (32, 19, 40))
        draw.rectangle((60, 70, 190, 104), (255, 149, 70))
        draw.rectangle((202, 70, 373, 104), (249, 249, 245))
        draw.rectangle((110, 236, 348, 314), (253, 201, 130))
        draw.rectangle((110, 271, 348, 314), (244, 165, 84))
        draw.text((230, 276), label, (30, 24, 40), font=ImageFont.load_default(size=26), anchor="mm")
        return img

    def test_play_requires_all_anchors(self):
        for w, h in [(1280,720), (1920,1080), (2560,1440)]:
            frame = np.asarray(self.title().resize((w,h)))
            self.assertEqual(macro["title_play_target"](frame), (round(.21*w),round(.72*h)))
        for label in ("", "OK", "Back", "Sell", "Continue", "Pay", "Buy", "Retry", "Deny", "Okay"):
            self.assertIsNone(macro["title_play_target"](np.asarray(self.title(label))))
        for y0, y1 in [(0, 50), (55, 130), (236, 320)]:
            frame = np.array(self.title())
            frame[y0:y1] = 0
            self.assertIsNone(macro["title_play_target"](frame))

    def setUp(self):
        run = self.run_state = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
        run.stop.wait = Mock(return_value=False)
        run.active = Mock(return_value=True)
        run.center_pointer = Mock()
        run.capture = Mock(return_value=np.asarray(self.title()))
        run.caught = 30
        run.sale_progress = 57

    def test_play_requires_three_views_and_observes_cooldown(self):
        run = self.run_state
        point = macro["title_play_target"](run.capture())
        self.assertIsNotNone(point)
        trip = Mock()
        trip.click_point.side_effect = lambda pt, verify: verify(run.capture())
        with patch.dict(env, Trip=lambda _: trip):
            self.assertFalse(run.resume_title(point))
            self.assertTrue(run.respawning)
            self.assertFalse(run.resume_title(point))
            trip.click_point.assert_called_once()
            run.last_play = -float("inf")
            run.capture.return_value = np.zeros((720,1280,3), dtype=np.uint8)
            self.assertFalse(run.resume_title(point))
            trip.click_point.assert_called_once()

    def test_no_title_recovery_before_fishing_or_in_simple(self):
        run = self.run_state
        for run.simple, run.caught in [(True, 1), (False, 0)]:
            run.active.side_effect = [True, False]
            run.recover_current_screen = Mock(return_value=True)
            run.resume_title = Mock()
            run.fish()
            run.resume_title.assert_not_called()

    def test_loading_timeout_never_clicks(self):
        run = self.run_state
        run.respawning = True
        run.capture.return_value = np.zeros((360,640,3),dtype=np.uint8)
        run.click = Mock()
        self.assertTrue(run.fish())
        run.click.assert_not_called()
        run._report.assert_called_with("Stopped · No hotbar after Play")

    def test_game_pointer_stays_clear_of_play_label(self):
        image = np.array(self.title())
        image[275:294, 142:160] = 0
        self.assertIsNotNone(macro["title_play_target"](image))
        run = self.run_state
        run.click = Mock()
        self.assertFalse(run.collect())
        run.click.assert_not_called()

    def test_after_play_reset_stale_targets_and_keep_counters(self):
        run = self.run_state
        for selection in ("Current spot", "The marsh"):
            run.biome = selection
            run.respawning = run.arrived = run.line_out = run.travel_started = True
            run.last_target = run.last_bobber = (.6,.31)
            trip = Mock()
            trip.open_map.return_value = {"current": "Town"}
            with patch.dict(env, Trip=lambda _: trip, rod_slot=lambda frame: False):
                self.assertFalse(run.resume_after_play())
            self.assertEqual(run.biome, "Town" if selection == "Current spot" else selection)
            self.assertEqual(trip.open_map.call_count, int(selection == "Current spot"))
            self.assertEqual((run.caught,run.sale_progress),(30,57))
            self.assertFalse(run.respawning or run.arrived or run.line_out or run.travel_started)
            self.assertIsNone(run.last_target)
            self.assertIsNone(run.last_bobber)


class RecoveryTests(unittest.TestCase):
    def test_saved_scene_without_target_reacquires_water(self):
        run = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
        run.recovery_attempts = 1
        run.last_target = None
        frame = np.zeros((100, 160, 3), dtype=np.uint8)
        run.known_spot = macro["fishing_view"](frame)
        with patch.dict(env, water_target=lambda _, **kwargs: (.65, .4)):
            self.assertFalse(run.recover_spot(frame))
        self.assertEqual(run.aim, (.65, .4))
        self.assertIsNone(run.known_spot)
        self.assertIsNone(run.last_target)


if __name__ == "__main__":
    unittest.main(verbosity=2)
