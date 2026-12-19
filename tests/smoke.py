"""Exercise both modes without game input, screen capture, or global hotkeys."""
import hashlib
from pathlib import Path
import platform
import runpy
import sys
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
m = runpy.run_path(str(root / 'Meowfishing.pyw'))
env = m['App'].__init__.__globals__


class Preview(m['App']):
    def listen_hotkeys(self):
        pass


class Checks(unittest.TestCase):
    def test_icons(self):
        from PIL import Image
        with Image.open(root / "Meowfishing.ico") as icon:
            self.assertTrue({(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.info["sizes"])
        with Image.open(root / "Meowfishing.icns") as icon, Image.open(root / "Meowfishing.png") as dock:
            self.assertEqual(icon.size, (1024, 1024))
            self.assertEqual(icon.convert("RGBA").tobytes(), dock.convert("RGBA").tobytes())

    def test_maps(self):
        digest = hashlib.sha256((root/'shorelines.npz').read_bytes()).hexdigest()
        self.assertEqual(digest, '6739cb788eb5870189742a7d9af8ef229177337dd4aa25cd8590c1fe9d3680ad')
        data = m['shore_data']()
        for steps, label, aim in m['ROUTES'].values():
            self.assertIn('ready_'+label, data)
            self.assertTrue(steps)

    def test_update_button(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        updates = m['update_check']
        release = updates.ForkBuild('a' * 40, ())
        self.assertEqual(app.panel._hit(32, 37), 'update')
        launched = Mock()
        # Run only the short mocked work item here, so there is no network or setup.
        with patch('threading.Thread.start', lambda thread: thread.run()), \
                patch.object(updates, 'check_fork', side_effect=[
                    updates.UpdateError('No network'), None, release]), \
                patch.object(updates, 'install_update', return_value=(['app'],root)) as install, \
                patch.object(m['messagebox'], 'askyesno', side_effect=[False, True]) as confirm, \
                patch.object(m['subprocess'], 'Popen', launched):
            for expected in ('offline', 'current', 'available'):
                app.panel.targets['update'][1]()
                self.assertEqual(app.update_state, 'checking')
                self.assertNotIn('update', app.panel.targets)
                app.poll()
                self.assertEqual(app.update_state, expected)
                install.assert_not_called()
            with patch.object(app, 'worker', Mock()), patch.object(m['messagebox'], 'showinfo') as info:
                app.panel.targets['update'][1]()
                info.assert_called_once()
                confirm.assert_not_called()
                install.assert_not_called()
            app.panel.targets['update'][1]()
            self.assertIn('mortified-cs/meowfishing_macro @ feature/multi-area-selling',
                          confirm.call_args.args[1])
            self.assertIn(release.tag, confirm.call_args.args[1])
            install.assert_not_called()
            launched.assert_not_called()
            with patch.object(app, 'close') as close:
                app.panel.targets['update'][1]()
                self.assertEqual(app.update_state, 'installing')
                self.assertNotIn('update', app.panel.targets)
                app.poll()
                install.assert_called_once_with(release)
                launched.assert_called_once_with(['app'], cwd=root)
                close.assert_called_once()

    def test_modes(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        if sys.platform == 'darwin':
            dock = m['mac_backend'].AppKit.NSApplication.sharedApplication().applicationIconImage()
            self.assertTrue(dock.isValid())
        panel = app.panel
        self.assertNotIn('Locations', panel.targets)
        self.assertFalse(app.get('christmas'))
        panel.targets['christmas'][1]()
        self.assertTrue(app.get('christmas'))
        self.assertFalse(app.get('auto_sell'))
        panel._mode(True)
        self.assertIn('auto_sell', panel.targets)
        self.assertTrue(app.christmas.is_set())
        panel._switch_tab('Locations')
        for location in m['BIOMES']:
            panel._location(location)
            self.assertEqual(app.get('biome'),location)
        panel._location('The marsh')
        panel._toggle('auto_sell')
        panel._switch_tab('Activity')
        panel.refresh()
        # Never dispatch the worker or touch the desktop during CI.
        with patch.dict(env, roblox_window=lambda: 37, foreground=lambda: 0, focus=lambda hwnd: None), \
                patch('threading.Thread.start'):
            if sys.platform == 'darwin':
                with patch.object(m['mac_backend'], 'check_permissions', return_value=None):
                    self.compare_modes(app)
            else:
                self.compare_modes(app)

    def test_ocean_side_control_refreshes_and_passes_to_advanced_run(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        panel = app.panel
        panel._mode(True)
        panel._switch_tab('Locations')
        panel._location('Town')
        self.assertFalse(app.get('ocean_side') or app.get('best_spot'))
        self.assertEqual(panel._hit(712, 431), 'ocean_side')
        self.assertEqual(panel._hit(712, 388), 'best_spot')
        panel.targets['best_spot'][1]()
        panel._toggle('auto_sell')
        before = panel._photo
        panel.targets['ocean_side'][1]()
        self.assertIsNot(panel._photo, before)
        self.assertTrue(app.get('ocean_side'))
        for biome in ('Creek woods', 'The marsh'):
            panel._location(biome)
            self.assertIn('ocean_side', panel.targets)
        panel._location('Ice lake')
        self.assertNotIn('ocean_side', panel.targets)
        self.assertNotIn('best_spot', panel.targets)
        panel._location('Current spot')
        self.assertIn('ocean_side', panel.targets)
        panel._location('Town')
        if sys.platform == 'darwin':
            permission = patch.object(m['mac_backend'], 'check_permissions', return_value=None)
            permission.start()
            self.addCleanup(permission.stop)
        with patch.dict(env, roblox_window=lambda: 37, foreground=lambda: 37), \
                patch('threading.Thread') as thread:
            thread.return_value.is_alive.return_value = True
            app.hotkeys.put(m['F8'])
            app.poll()
            self.assertTrue(app.running and app.run.ocean_side and app.run.best_spot)
            self.assertEqual((app.run.biome, app.run.bay), ('Town', False))
            self.assertNotIn('ocean_side', panel.targets)
            self.assertNotIn('best_spot', panel.targets)
            app.run.biome, app.run.ocean_side = 'Crystal cave', False
            with patch.object(panel, '_text', wraps=panel._text) as text:
                panel.refresh()
            self.assertIn('Crystal cave · Cave pool', [c.args[2] for c in text.call_args_list])
            self.assertEqual(panel._sale_area(), 'Crystal cave')
            panel._toggle('best_spot')
            self.assertTrue(app.get('best_spot'))
            panel._toggle('ocean_side')
            self.assertTrue(app.get('ocean_side'))
            app.hotkeys.put(m['F9'])
            app.poll()
            thread.return_value.is_alive.return_value = False
            app.poll()
            self.assertTrue(app.stop.is_set())
            panel.targets['ocean_side'][1]()
            self.assertFalse(app.get('ocean_side'))

    def test_local_bay_choice_belongs_to_the_selected_area(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        panel = app.panel
        panel._mode(True)
        panel._switch_tab('Locations')
        for area in ('Town', 'Creek woods', 'The marsh', 'The beach', 'Current spot'):
            with self.subTest(area=area):
                panel._location(area)
                self.assertFalse(app.get('ocean_side'))
                panel.targets['ocean_side'][1]()
                self.assertTrue(app.get('ocean_side'))
        for area in ('Crystal cave', 'Ice lake'):
            with self.subTest(area=area), patch.object(panel, '_text', wraps=panel._text) as text:
                panel._location(area)
                labels = [c.args[2] for c in text.call_args_list]
                self.assertIn('Ocean bay in ' + area.title(), labels)
                self.assertTrue(any('not mapped yet' in label for label in labels))
                self.assertNotIn('ocean_side', panel.targets)
                panel._toggle('ocean_side')
                self.assertFalse(app.get('ocean_side'))
        panel._location('The beach')
        self.assertTrue(app.get('ocean_side'))
        panel.targets['ocean_side'][1]()
        self.assertFalse(app.get('ocean_side'))
        panel._location('Bay')
        self.assertTrue(app.get('ocean_side'))
        panel._location('The beach')
        self.assertFalse(app.get('ocean_side'))
        panel._location('Town')
        self.assertTrue(app.get('ocean_side'))

    def test_seller_controls_and_locations(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        panel = app.panel
        self.assertNotIn('auto_sell', panel.targets)
        panel.targets['Advanced'][1]()
        self.assertEqual(panel.tab, 'Fishing')
        self.assertFalse(app.get('auto_sell'))
        self.assertEqual(panel._hit(720, 224), 'auto_sell')
        panel.targets['auto_sell'][1]()
        self.assertTrue(app.get('auto_sell'))
        for area, seller in [('Town', 'Biscuit'), ('Creek woods', 'Hazel'),
                             ('The marsh', 'Tansy'), ('Current spot', None),
                             ('The beach', 'Biscuit in Town'), ('Bay', 'Biscuit in Town'),
                             ('Ice lake', None),
                             ('Crystal cave', 'Quartz')]:
            with self.subTest(area=area):
                panel.targets['Locations'][1]()
                panel.refresh()
                panel.targets[area][1]()
                panel.targets['Fishing'][1]()
                with patch.object(panel, '_text', wraps=panel._text) as text, \
                        patch.object(panel, '_switch', wraps=panel._switch) as switch:
                    panel.refresh()
                labels = [call.args[2] for call in text.call_args_list]
                self.assertIn('Auto sell every 10 fish', labels)
                self.assertTrue({'Town', 'Creek Woods', 'The Marsh',
                                 'Biscuit', 'Hazel', 'Tansy', 'Crystal Cave', 'Quartz'} <= set(labels))
                available = bool(seller) or area == 'Current spot'
                self.assertEqual('auto_sell' in panel.targets, available)
                switch.assert_any_call(224, available, 'auto_sell', available)
                if seller:
                    title = 'Beach bay' if area == 'Bay' else area.title()
                    self.assertIn(f'0/10 fish · {title} · {seller}', labels)
                    if area == 'Bay':
                        self.assertIn('The Beach · Ocean bay', labels)
                elif not available:
                    self.assertTrue(any('Unavailable here' in label for label in labels))
                    self.assertIsNone(panel._hit(720, 224))

    def test_sale_worker_settings_status_and_hotkeys(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        panel = app.panel
        panel._mode(True)
        panel._toggle('open_crates')
        if sys.platform == 'darwin':
            permission = patch.object(m['mac_backend'], 'check_permissions', return_value=None)
            permission.start()
            self.addCleanup(permission.stop)
        with patch.dict(env, roblox_window=lambda: 37, foreground=lambda: 37), \
                patch('threading.Thread') as thread:
            def start():
                thread.return_value.is_alive.return_value = True
                app.hotkeys.put(m['F8'])
                app.poll()
                self.assertTrue(app.running)
                self.assertNotIn('auto_sell', panel.targets)
                self.assertNotIn('Simple', panel.targets)
                return app.run

            def stop():
                app.hotkeys.put(m['F9'])
                app.poll()
                self.assertTrue(app.stop.is_set())
                thread.return_value.is_alive.return_value = False
                app.poll()
                self.assertFalse(app.running)
                self.assertIn('auto_sell', panel.targets)

            self.assertFalse(start().auto_sell)
            stop()
            panel.targets['auto_sell'][1]()
            run = start()
            self.assertTrue(run.auto_sell and run.selling_enabled)
            self.assertFalse(run.open_crates)
            self.assertEqual(run.biome, 'Current spot')
            panel._toggle('auto_sell')
            panel._location('Town')
            panel._mode(False)
            self.assertTrue(app.get('auto_sell') and app.get('advanced'))
            self.assertEqual(app.get('biome'), 'Current spot')
            run.sale_progress = 7
            run.biome = 'Creek woods'
            run.report('Caught 8')  # One catch was a crate.
            with patch.object(panel, '_text', wraps=panel._text) as text:
                app.poll()
            self.assertIn('7/10 fish · Creek Woods · Hazel',
                          [call.args[2] for call in text.call_args_list])
            self.assertEqual((app.caught, app.sale_progress), (8, 7))
            for message, paused in [('Paused · Return to Roblox to resume', True),
                                    ('Checking the line', False)]:
                old = panel._photo
                run.report(message)
                app.poll()
                self.assertIsNot(panel._photo, old)
                self.assertEqual(app.paused, paused)
                self.assertEqual(app.status.get(), message)
                self.assertNotIn('auto_sell', panel.targets)
            stop()
            panel._location('The marsh')
            run = start()
            self.assertEqual((run.biome, run.bay, run.sale_progress), ('The marsh', False, 7))
            run.sale_progress = 0
            run.report('Sale complete · Returning to The marsh')
            app.poll()
            self.assertEqual(app.sale_progress, 0)
            stop()
            self.assertEqual(start().sale_progress, 0)
            stop()
            for selection, bay in [('The beach', False), ('Bay', True)]:
                panel._location(selection)
                run = start()
                self.assertTrue(run.auto_sell and run.selling_enabled)
                self.assertEqual((run.biome, run.bay), ('The beach', bay))
                self.assertEqual(m['seller_area'](run.biome), 'Town')
                stop()
            panel._location('The beach')
            panel._toggle('ocean_side')
            run = start()
            self.assertTrue(run.ocean_side and run.bay)
            self.assertEqual(run.biome, 'The beach')
            stop()
            panel.targets['auto_sell'][1]()
            self.assertFalse(start().auto_sell)
            stop()

    def compare_modes(self, app):
        app.start()
        self.assertTrue(app.run.auto_sell and app.run.christmas.is_set())
        self.assertEqual(app.run.biome, 'The marsh')
        app.halt()
        self.assertTrue(app.run.stop.is_set())
        app.worker = None
        app.panel._mode(False)
        app.start()
        self.assertTrue(app.run.simple)
        self.assertEqual(app.run.biome, 'Current spot')
        self.assertFalse(any([app.run.approach, app.run.auto_aim, app.run.auto_sell,
                              app.run.fullscreen]))
        self.assertTrue(app.run.christmas.is_set())
        app.panel.targets['christmas'][1]()
        self.assertFalse(app.run.christmas.is_set())
        app.halt()
        app.worker = None

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_mac_api(self):
        backend = m['mac_backend']
        self.assertTrue(backend.AX.AXIsProcessTrustedWithOptions)
        self.assertTrue(backend.Q.CGPreflightScreenCaptureAccess)
        self.assertTrue(backend.SC.SCScreenshotManager)
        self.assertTrue(backend.SC.SCStreamConfiguration.alloc().init().setSourceRect_)
        self.assertTrue(backend.AppKit.NSRunningApplication)


if __name__ == '__main__':
    print(platform.platform(), platform.machine(), 'Tk', tk.TkVersion)
    unittest.main(verbosity=2)
