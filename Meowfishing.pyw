import ctypes as ct
from ctypes import wintypes as wt
from collections import deque
import queue
import struct
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image
from scipy import ndimage

# The bundled Windows Python runs in isolated mode (-I).
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import update_check
finally:
    sys.path.pop(0)


F8, F9 = 0x77, 0x78
BITE_TIMEOUT = 11.0
SALE_AT = 10
# Travel and shoreline data use sentence case for area keys.
SELLERS = {'Town': 'Biscuit', 'Creek woods': 'Hazel', 'The marsh': 'Tansy',
           'Crystal cave': 'Quartz'}


# Measured relative to each area's existing overhead spawn reference.
OCEAN_HEADINGS = {'Town': 8.3, 'Creek woods': -42.7, 'The marsh': 5.}


# Each area has an ocean side. Only offer walks with known landmarks.
# The Beach has an existing shoreline route instead of an overhead heading.
MAPPED_BAYS = (*OCEAN_HEADINGS, 'The beach')

# Highest first. Ranked preferences are independent of which bays are mapped.
RANKED_SHORES = {'Crystal cave': 'pond', 'The beach': 'pond', 'The marsh': 'bay',
                 'Creek woods': 'bay', 'Town': 'bay'}


def seller_area(shore):
    # Keep a fishing destination separate from the trip to Biscuit.
    return 'Town' if shore in ('The beach', 'Bay') else shore


def best_return(menu):
    # A quest stamp or a visible card alone doesn't authorize travel.
    if not menu or not menu.get('current'):
        return None
    return next((p for p in RANKED_SHORES
                 if p == menu['current'] or p in menu['places']), None)


def supports_selling(place):
    return place == 'Current spot' or seller_area(place) in SELLERS


if sys.platform == 'darwin':
    import mac_backend
    from mac_backend import (roblox_window, foreground, focus, is_window, minimized,
                             bounds, get_cursor, set_cursor, mouse, keyboard, ScreenCapture)
elif sys.platform == 'win32':
    user32 = ct.WinDLL('user32', use_last_error=True)
    kernel32 = ct.WinDLL('kernel32', use_last_error=True)
    gdi32 = ct.WinDLL('gdi32', use_last_error=True)
    user32.SetProcessDPIAware()


    def api(dll, name, result, *arguments):
        function = getattr(dll, name)
        function.restype = result
        function.argtypes = arguments
        return function


    foreground = api(user32, 'GetForegroundWindow', wt.HWND)
    focus = api(user32, 'SetForegroundWindow', wt.BOOL, wt.HWND)
    client_rect = api(user32, 'GetClientRect', wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    to_screen = api(user32, 'ClientToScreen', wt.BOOL, wt.HWND, ct.POINTER(wt.POINT))
    get_cursor = api(user32, 'GetCursorPos', wt.BOOL, ct.POINTER(wt.POINT))
    set_cursor = api(user32, 'SetCursorPos', wt.BOOL, ct.c_int, ct.c_int)
    mouse = api(user32, 'mouse_event', None, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ct.c_size_t)
    keyboard = api(user32, 'keybd_event', None, wt.BYTE, wt.BYTE, wt.DWORD, ct.c_size_t)
    register_hotkey = api(user32, 'RegisterHotKey', wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT)
    unregister_hotkey = api(user32, 'UnregisterHotKey', wt.BOOL, wt.HWND, ct.c_int)
    peek_message = api(user32, 'PeekMessageW', wt.BOOL, ct.POINTER(wt.MSG), wt.HWND,
                       wt.UINT, wt.UINT, wt.UINT)
    visible = api(user32, 'IsWindowVisible', wt.BOOL, wt.HWND)
    is_window = api(user32, 'IsWindow', wt.BOOL, wt.HWND)
    minimized = api(user32, 'IsIconic', wt.BOOL, wt.HWND)
    window_title = api(user32, 'GetWindowTextW', ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
    window_pid = api(user32, 'GetWindowThreadProcessId', wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
    open_process = api(kernel32, 'OpenProcess', wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    process_name = api(kernel32, 'QueryFullProcessImageNameW', wt.BOOL, wt.HANDLE,
                       wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
    close_handle = api(kernel32, 'CloseHandle', wt.BOOL, wt.HANDLE)
    enum_callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    enum_windows = api(user32, 'EnumWindows', wt.BOOL, enum_callback, wt.LPARAM)
    get_dc = api(user32, 'GetDC', wt.HDC, wt.HWND)
    release_dc = api(user32, 'ReleaseDC', ct.c_int, wt.HWND, wt.HDC)
    create_dc = api(gdi32, 'CreateCompatibleDC', wt.HDC, wt.HDC)
    delete_dc = api(gdi32, 'DeleteDC', wt.BOOL, wt.HDC)
    create_dib = api(gdi32, 'CreateDIBSection', wt.HBITMAP, wt.HDC, ct.c_void_p,
                     wt.UINT, ct.POINTER(ct.c_void_p), wt.HANDLE, wt.DWORD)
    select_object = api(gdi32, 'SelectObject', wt.HANDLE, wt.HDC, wt.HANDLE)
    delete_object = api(gdi32, 'DeleteObject', wt.BOOL, wt.HANDLE)
    copy_bits = api(gdi32, 'BitBlt', wt.BOOL, wt.HDC, ct.c_int, ct.c_int, ct.c_int,
                    ct.c_int, wt.HDC, ct.c_int, ct.c_int, wt.DWORD)
    flush_gdi = api(gdi32, 'GdiFlush', wt.BOOL)

    class MonitorInfo(ct.Structure):
        _fields_ = [('size',wt.DWORD), ('monitor',wt.RECT), ('work',wt.RECT), ('flags',wt.DWORD)]

    monitor_for = api(user32,'MonitorFromWindow',wt.HANDLE,wt.HWND,wt.DWORD)
    monitor_info = api(user32,'GetMonitorInfoW',wt.BOOL,wt.HANDLE,ct.POINTER(MonitorInfo))

    def roblox_window():
        found = []

        @enum_callback
        def inspect(hwnd, _):
            title = ct.create_unicode_buffer(100)
            if not visible(hwnd) or not window_title(hwnd, title, len(title)) or title.value != 'Roblox':
                return True
            pid = wt.DWORD()
            window_pid(hwnd, ct.byref(pid))
            handle = open_process(0x1000, False, pid.value)
            if handle:
                try:
                    path = ct.create_unicode_buffer(1024)
                    size = wt.DWORD(len(path))
                    if process_name(handle, 0, path, ct.byref(size)):
                        if Path(path.value).name.lower() == 'robloxplayerbeta.exe':
                            found.append(hwnd)
                finally:
                    close_handle(handle)
            return True

        enum_windows(inspect, 0)
        if foreground() in found:
            return foreground()
        return found[0] if len(found) == 1 else None


    def bounds(hwnd):
        rect, origin = wt.RECT(), wt.POINT()
        if not client_rect(hwnd, ct.byref(rect)) or not to_screen(hwnd, ct.byref(origin)):
            raise RuntimeError('The Roblox window closed.')
        if rect.right < 500 or rect.bottom < 360:
            raise RuntimeError('Make the Roblox window at least 500 × 360.')
        return origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom


    class ScreenCapture:
        def __init__(self, box):
            x0, y0, x1, y1 = box
            self.x = x0
            self.y = y0
            self.width = x1 - x0
            self.height = y1 - y0
            self.screen = None
            self.memory = None
            self.bitmap = None
            self.previous = None

        def __enter__(self):
            self.screen = get_dc(None)
            self.memory = create_dc(self.screen) if self.screen else None
            if not self.memory:
                self.__exit__()
                raise RuntimeError('Could not capture Roblox.')
            info = ct.create_string_buffer(struct.pack('<IiiHHIIiiII', 40, self.width,
                                                      -self.height, 1, 32, 0, 0, 0, 0, 0, 0))
            bits = ct.c_void_p()
            self.bitmap = create_dib(self.memory, info, 0, ct.byref(bits), None, 0)
            if not self.bitmap or not bits.value:
                self.__exit__()
                raise RuntimeError('Could not capture Roblox.')
            self.previous = select_object(self.memory, self.bitmap)
            buffer = (ct.c_ubyte * (self.width * self.height * 4)).from_address(bits.value)
            self.pixels = np.ctypeslib.as_array(buffer).reshape(self.height, self.width, 4)
            return self

        def __exit__(self, *_):
            if self.previous:
                select_object(self.memory, self.previous)
            if self.bitmap:
                delete_object(self.bitmap)
            if self.memory:
                delete_dc(self.memory)
            if self.screen:
                release_dc(None, self.screen)

        def read(self):
            if not copy_bits(self.memory, 0, 0, self.width, self.height,
                             self.screen, self.x, self.y, 0x00CC0020):
                raise RuntimeError('Could not capture Roblox.')
            flush_gdi()
            return self.pixels[:, :, 2::-1]


else:
    raise SystemExit('Meowfishing requires Windows or macOS.')


def charge_meter(rgb):
    red, green, blue = rgb.transpose(2, 0, 1)
    fill = (red == 95) & (green == 168) & (blue == 160)
    gold = (red == 242) & (green == 181) & (blue == 78)
    return int(fill.sum(axis=1).max()), int(gold.sum(axis=1).max())


def bite_markers(rgb, roi=None, broad=False):
    """Find the bottom of a bite prompt, including a gear or charm in place of the dot.
    roi=(x0, y0, x1, y1) limits the search to a small area.

    broad=True also accepts markers whose outer rim is a different light color
    (rare or event fish). It is only used next to the player's own bobber.
    """
    height = rgb.shape[0]
    left = top = 0
    if roi is not None:
        left, top = max(0, int(roi[0])), max(0, int(roi[1]))
        rgb = rgb[top:max(top, int(roi[3])), left:max(left, int(roi[2]))]
        if rgb.shape[0] < 12 or rgb.shape[1] < 12:
            return []
    red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
    light = (red >= 235) & (green >= 225) & (blue >= 202) & (blue <= 240)
    dark = ((red >= 35) & (red <= 49) & (green >= 27) & (green <= 41) &
            (blue >= 41) & (blue <= 55))
    strict_light = light
    if broad:
        low = np.minimum(np.minimum(red, green), blue)
        high = np.maximum(np.maximum(red, green), blue)
        light = light | ((low >= 160) & (red + green + blue >= 600) & (high - low <= 100))
        dark = dark | ((high <= 80) & (high - low <= 40))
    shadow = (red <= 96) & (green <= 96) & (blue <= 96)
    # Thin cream edges can be antialiased away on small windows. Only use
    # this relaxed mask for stems with a matching outlined emblem below.
    cream = (red >= 218) & (green >= 206) & (blue >= 173)
    icons = []
    # Snow can merge with the relaxed rim. Retry with the narrower color
    # range before looking for a conventional round dot.
    for rim in (cream, strict_light):
        for x, y in bite_outline(rim, frame_height=height, pixels=rgb):
            x, y = x + left, y + top
            if all(abs(x - px) > .035 * height or abs(y - py) > .05 * height for px, py in icons):
                icons.append((x, y))
        if icons:
            break
    markers = icons.copy()
    for mask, inner, stripes in ((light, dark, None), (dark, None, None), (shadow, None, rgb)):
        for x, y in bite_outline(mask, inner, stripes, height):
            x, y = x + left, y + top
            if any(abs(x - px) < .055 * height and abs(y - py) < .095 * height for px, py in icons):
                continue
            if all(abs(x - px) > .035 * height or abs(y - py) > .05 * height for px, py in markers):
                markers.append((x, y))
    return markers


def global_markers(rgb):
    """Search every part of the client, then verify shapes on the original pixels."""
    h, w = rgb.shape[:2]
    # Each exclamation stem spans at least .058h vertically. Sample across
    # the entire width often enough to see even a small stem on several rows.
    step = max(2, h // 150)
    r, g, b = rgb[::step].transpose(2, 0, 1)
    bright = (r > 180) & (g > 166) & (b > 145)
    dark = (r < 105) & (g < 100) & (b < 110)
    # Find cream-to-plum and plum-to-cream transitions on the same row.
    y, x = np.nonzero(bright[:, :-2] & (dark[:, 1:-1] | dark[:, 2:]))
    ry, rx = np.nonzero(bright[:, 2:] & (dark[:, 1:-1] | dark[:, :-2]))
    if not x.size or not rx.size:
        return []
    right = np.searchsorted(ry*w + rx, y*w + x + max(5, round(.009*h)))
    valid = right < rx.size
    y, x, right = y[valid], x[valid], right[valid]
    paired = (ry[right] == y) & (rx[right] - x < .095*h)
    grid = np.zeros((len(r), w//step + 2), np.uint8)
    grid[y[paired], (x[paired] + rx[right[paired]] + 2)//(2*step)] = 1
    # Permit tilt, the rounded cap and a few antialiased or obscured rows.
    wide = ndimage.maximum_filter1d(grid, 3, axis=1, mode='constant')
    counts = ndimage.convolve1d(wide, np.ones(9, np.uint8), axis=0, mode='constant')
    runs = counts >= 6
    if not runs.any():
        return []
    merged = ndimage.maximum_filter(runs, (9, 7), mode='constant')
    hits = []
    for rows, cols in ndimage.find_objects(ndimage.label(merged)[0]):
        left, right = cols.start * step, cols.stop * step
        area = (left - .04*h, rows.start*step - .053*h,
                right + .04*h, rows.stop*step + .122*h)
        for px, py in bite_markers(rgb, area):
            # A cropped neighboring HUD element can resemble half an icon.
            if not left - .01*h <= px <= right + .01*h:
                continue
            if all(abs(px-u) > .035*h or abs(py-v) > .05*h for u, v in hits):
                hits.append((px, py))
    return hits


def float_pixels(rgb):
    red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
    orange = (red >= 165) & (red - green >= 58) & (green - blue >= 25) & (red - blue >= 100)
    # In the night snow effect the same float appears tan, with a blue shadow.
    tan = ((red >= 164) & (red <= 218) & (green >= 140) & (blue >= 90) &
           (red - green > 10) & (red - green < 45) & (green - blue > 25) & (red - blue > 50))
    return orange | tan


def player_list_box(rgb):
    """Detect the cream leaderboard by its actual edges. It may be collapsed."""
    h, w = rgb.shape[:2]
    left = round(w * .63)
    r, g, b = rgb[:round(h * .56):4, left::4].transpose(2, 0, 1)
    paper = (r > 220) & (g > 203) & (b > 163)
    joined = ndimage.binary_closing(paper, np.ones((4, 3), bool))
    for rows, cols in ndimage.find_objects(ndimage.label(joined)[0]):
        top, bottom = rows.start*4, rows.stop*4
        x, right = left + cols.start*4, left + cols.stop*4
        if (.035*h < top < .135*h and right > .94*w and .09*w < right-x < .34*w
                and bottom-top > .06*h and paper[rows, cols].mean() > .60):
            return x-4, top-4, right+4, bottom+4
    return None


def bobber_blobs(rgb):
    """Orange bobber-sized blobs, as (x, y) fractions of the window."""
    height, width = rgb.shape[:2]
    left, top, bottom = int(width * .05), int(height * .07), int(height * .8)
    orange = float_pixels(rgb[top:bottom, left:])
    # The fish icons in the player list have the size and color of real floats.
    leaderboard = player_list_box(rgb)
    if leaderboard:
        x0, y0, x1, y1 = leaderboard
        orange[max(0, y0-top):max(0, y1-top), x0-left:x1-left] = False
    orange = ndimage.binary_closing(orange, np.ones((3, 5), dtype=bool))
    labels, _ = ndimage.label(orange, structure=np.ones((3, 3), dtype=bool))
    blobs = []
    for label, (rows, columns) in enumerate(ndimage.find_objects(labels), 1):
        blob_w, blob_h = columns.stop - columns.start, rows.stop - rows.start
        if not (max(6, height * .009) <= blob_w <= height * .05 and 4 <= blob_h <= height * .045):
            continue
        if not .25 <= blob_h / blob_w <= 1.6 or (labels[rows, columns] == label).mean() < .35:
            continue
        blobs.append(((left + (columns.start + columns.stop) / 2) / width,
                      (top + (rows.start + rows.stop) / 2) / height))
    return blobs


def near(point, other, dx, dy):
    return abs(point[0] - other[0]) <= dx and abs(point[1] - other[1]) <= dy


def above_bobber(marker, bobber):
    # The local "!" floats just above the player's own bobber.
    return abs(marker[0] - bobber[0]) <= .035 and -.10 <= marker[1] - bobber[1] <= .05


def bite_emblem(rgb, rows, columns):
    """Check for an outlined icon under a two-tone exclamation stem."""
    height = rows.stop - rows.start
    width = columns.stop - columns.start
    if not 1.8 <= height / width <= 4.1:
        return None
    cx = (columns.start + columns.stop) / 2
    # Use the stem height for scale. The angled animation changes its
    # bounding width, and individual gear teeth can look like little dots.
    radius = round(.61 * height)
    left = max(0, round(cx) - radius)
    patch = rgb[rows.start:rows.stop + height, left:round(cx) + radius]
    # The dark outline is plum, even on an orange gear. A gray halo can
    # otherwise connect the outline to the water or the stem.
    r, g, b = patch.astype(np.int16).transpose(2, 0, 1)
    high = np.maximum(np.maximum(r, g), b)
    low = np.minimum(np.minimum(r, g), b)
    edge = (high <= 94) & (high - low <= 47) & (b >= g) & (r >= g - 5)
    stem = edge[height//4:3*height//4, columns.start-left:columns.stop-left]
    mid = width//2
    both_sides = stem[:, :mid].any(axis=1) & stem[:, mid:].any(axis=1)
    if both_sides.mean() < .68:
        return None
    # Accept gold-rimmed medallions as well as plum-outlined symbols.
    # Measure the emblem itself without matching a particular rod or motif.
    gold = (r >= 170) & (g >= 108) & (r >= g) & (g - b >= 27) & (r - b >= 56)
    for outline in (edge, gold):
        labels, _ = ndimage.label(outline, structure=np.ones((3, 3), bool))
        for i, (y, x) in enumerate(ndimage.find_objects(labels), 1):
            w, h = x.stop - x.start, y.stop - y.start
            if not (.38*height <= w <= .96*height and .33*height <= h <= .94*height
                    and .58 <= w/h <= 1.65 and -.1*height <= y.start-height <= .27*height):
                continue
            center = left + (x.start + x.stop) / 2
            if abs(center - cx) > .22*height:
                continue
            if .09 < (labels[y, x] == i).mean() < .72:
                return int(center), rows.start + y.stop
    return None


def bite_outline(rims, inner_rim=None, candy_cane=None, frame_height=None, pixels=None):
    frame_height = frame_height or rims.shape[0]
    components, _ = ndimage.label(rims, structure=np.ones((3, 3), dtype=bool))
    stems, dots = [], []
    for label, bounds in enumerate(ndimage.find_objects(components), 1):
        rows, columns = bounds
        width, height = columns.stop - columns.start, rows.stop - rows.start
        if width < 11 or width > 155 or height < 10:
            continue
        aspect = height / width
        if 1.65 <= aspect <= 4.25:
            stems.append((label, rows, columns, width))
        elif .69 <= aspect <= 1.38:
            dots.append((label, rows, columns, width))

    for label, rows, columns, width in stems:
        if pixels is not None:
            if rows.stop - rows.start < frame_height * .058:
                continue
            coverage = (components[rows, columns] == label).mean()
            if .075 <= coverage <= .48:
                icon = bite_emblem(pixels, rows, columns)
                if icon:
                    yield icon
            continue
        center_x = (columns.start + columns.stop) / 2
        for dot_label, dot_rows, dot_columns, dot_width in dots:
            gap = dot_rows.start - rows.stop
            dot_x = (dot_columns.start + dot_columns.stop) / 2
            if not (-.12 * width <= gap <= .78 * width and
                    .48 * width <= dot_width <= 1.26 * width and
                    abs(dot_x - center_x) <= .68 * width):
                continue
            stem_component = components[rows, columns] == label
            dot_component = components[dot_rows, dot_columns] == dot_label
            if not (.10 < stem_component.mean() < .76 and .09 < dot_component.mean() < .83):
                continue
            if inner_rim is not None and np.count_nonzero(inner_rim[rows, columns]) < width:
                continue
            if candy_cane is not None and not striped_bite(candy_cane[rows, columns],
                                                          candy_cane[dot_rows, dot_columns]):
                continue
            if rows.stop - rows.start >= frame_height * .058:
                yield int(dot_x), dot_rows.stop
            break


def striped_bite(stem, dot):
    def stripe_colors(pixels):
        red, green, blue = pixels.astype(np.int16).transpose(2, 0, 1)
        red_stripe = (red >= 105) & (red - green >= 35) & (red - blue >= 26)
        white_stripe = (red >= 179) & (green >= 172) & (blue >= 160)
        return red_stripe, white_stripe

    center = stem.shape[1] // 2
    half_width = max(2, stem.shape[1] // 9)
    red, white = stripe_colors(stem[:, center - half_width:center + half_width + 1])
    red_rows = red.mean(axis=1) > .25
    white_rows = white.mean(axis=1) > .25
    if np.count_nonzero(red_rows[1:] & ~red_rows[:-1]) < 3 or white_rows.mean() < .17:
        return False
    red, white = stripe_colors(dot)
    return red.mean() >= .08 and white.mean() >= .08


def luck_glyph(rgb):
    """Read the multiplier beside the top-right clover, ignoring the food timer."""
    height, width = rgb.shape[:2]
    hud = rgb[:min(round(height * .17), 120), max(width // 2, width - 650):].astype(np.int16)
    red, green, blue = hud.transpose(2, 0, 1)
    clover = ((green > 155) & (green - red > 38) & (green - blue > 8) &
              (blue - red > 10) & (blue > 105))
    labels, _ = ndimage.label(clover)
    for rows, columns in ndimage.find_objects(labels):
        if not columns.start or rows.stop == hud.shape[0]:
            continue
        w = columns.stop - columns.start
        h = rows.stop - rows.start
        if not (13 <= w <= 30 and .70 < w / h < 1.25 and clover[rows, columns].mean() > .37):
            continue
        x = columns.start + w // 2
        y = rows.start + h // 2
        if y < 8 or y + 9 > hud.shape[0] or x + 45 > hud.shape[1]:
            continue
        digits = hud[y - 8:y + 9, x + 14:x + 45].min(axis=2) > 138
        if 20 <= digits.sum() <= 210:
            return digits
    return None


def luck_changed(before, after):
    """Compare readable multiplier masks with tolerance for one-pixel HUD shifts."""
    if before is None or after is None:
        return None
    difference = min(np.count_nonzero(before ^ np.roll(after, (dy, dx), axis=(0, 1)))
                     for dy in (-1, 0, 1) for dx in (-1, 0, 1))
    return bool(difference > 24)


def centered_nameplate(rgb):
    """The camera centers our nameplate between casts, even in a crowd."""
    h, w = rgb.shape[:2]
    middle = w // 2
    patch = rgb[int(h * .24):int(h * .54), middle - 120:middle + 120]
    r, g, b = patch.astype(np.int16).transpose(2, 0, 1)
    dark = ((r < 80) & (g < 75) & (b < 95) & (b >= g - 5) &
            (b >= r - 12) & (np.abs(r - g) < 23))
    for rows, cols in ndimage.find_objects(ndimage.label(dark)[0]):
        width = cols.stop - cols.start
        height = rows.stop - rows.start
        if (32 <= width <= 180 and 14 <= height <= 60 and 1.12 <= width / height <= 4
                and abs((cols.start + cols.stop) // 2 - 120) <= 3):
            return True
    return False


def line_to_player(rgb, point):
    """Look for a thin line extending from a float toward the local rod."""
    height, width = rgb.shape[:2]
    bx, by = point[0] * width, point[1] * height
    # The rod can be on either side of center depending on casting direction.
    direction = np.arctan2(height * .56 - by, width * .50 - bx)
    length = max(45, int(height * .078))
    angles = direction + np.linspace(-.96, .96, 101)[:, None]
    # For a very short cast the float can hang *below* the rod's tip.
    if .42 < point[1] < .62 and abs(point[0] - .5) < .12:
        angles = np.vstack((angles, np.linspace(-2.6, -.54, 105)[:, None]))
    distance = np.arange(7, length)[None, :]
    offsets = np.arange(-12, 5, 2)[:, None, None]
    xs = np.rint(bx + np.cos(angles) * distance).astype(int)
    ys = np.rint(by + offsets + np.sin(angles) * distance).astype(int)
    # A cast near an edge still has valid rays pointing into the window.
    # Ignore out-of-bounds samples without wrapping negative indices.
    visible = None
    if xs.min() < 3 or ys.min() < 3 or xs.max() >= width - 3 or ys.max() >= height - 3:
        visible = (xs >= 3) & (xs < width - 3) & (ys >= 3) & (ys < height - 3)
        xs = xs.clip(3, width - 4)
        ys = ys.clip(3, height - 4)
    # Sample cross-sections of the line. A bright reflection is much wider.
    across_x = np.rint(3 * np.sin(angles)).astype(int)
    across_y = np.rint(3 * np.cos(angles)).astype(int)
    center = rgb[ys, xs, 0].astype(np.int16)
    edge = np.maximum(rgb[ys - across_y, xs + across_x, 0],
                      rgb[ys + across_y, xs - across_x, 0])
    thin = (center - edge > 27) & (center > 115)
    if visible is not None:
        thin &= visible
    return bool(thin.mean(axis=2).max() > .58)


def linked_bite(rgb, anchor=None, markers=None):
    """Require a unique local fishing line, even at the client edges."""
    h, w = rgb.shape[:2]
    if markers is None:
        if anchor is None:
            markers = global_markers(rgb)
        else:
            x, y = anchor
            area = ((x - .075) * w, (y - .4) * h, (x + .075) * w, (y + .085) * h)
            markers = bite_markers(rgb, area, broad=True)
    matches = []
    for px, py in markers:
        p = px / w, py / h
        if anchor is not None and not above_bobber(p, anchor):
            continue
        # The camera can go overhead and project the end of the line
        # slightly above the dot, particularly on the narrow Creek bridge.
        # With a large icon the line starts right at its lower edge.
        offsets = (0., .022, .035, .05, .065)
        if p[1] < .32:
            offsets += (-.020, -.038, -.055, -.065, -.075)
        if (any(line_to_player(rgb, (p[0], p[1] + dy)) for dy in offsets)
                or (not centered_nameplate(rgb) and offset_line(rgb,p))):
            matches.append(p)
    return matches[0] if len(matches) == 1 else None


def water_target(rgb, *, retry=False, ocean=False, heat=False):
    """Find an open patch of water in an unobstructed gameplay view."""
    small = Image.fromarray(rgb).resize((160, 90), Image.Resampling.BOX)
    r, g, b = np.asarray(small, dtype=np.int16).transpose(2, 0, 1)
    pond = (g > 70) & (g > r + 32) & (b > r + 23) & (b * 2 > g)
    deep = (b > 39) & (g > 24) & (g > r + 13) & (b > r + 28) & (b > g) & (b < g + 35)
    cave = (b > 200) & (b > r + 85) & (b > g + 60) & (g > 40)
    y, x = np.indices(r.shape)
    play_area = (x >= 18) & (x < 142) & (y >= 15) & (y < 61)
    play_area &= (y < 26) | (abs(x - 80) > 13)
    if ocean:
        # Rank only clear patches beyond the front of the pier.
        play_area &= (x >= 61) & (x <= 98) & (y <= 27)
    leaderboard = player_list_box(rgb)
    if leaderboard:
        h, w = rgb.shape[:2]
        x0, y0, x1, y1 = leaderboard
        play_area &= ~((x*w >= x0*160) & (x*w <= x1*160) &
                       (y*h >= y0*90) & (y*h <= y1*90))
    # Smooth water can contain small ripples, snowflakes and crossing lines.
    shade = (r + g + b) / 3
    texture = abs(shade - ndimage.uniform_filter(shade, 3))
    surface = (pond | cave | deep) & (texture < 10) & play_area
    if ocean and heat:
        surface |= _heat_water(r, g, b) & (texture < 5) & play_area
    if retry:
        # Dark marsh water is much less saturated than the other shores.
        # Only try smooth, shaded patches after a missed cast.
        marsh = ((g > 47) & (g < 125) & (g > r + 11) & (g > b + 5) &
                 (b > r + 1) & (g < r + 45) & (texture < 4))
        surface |= marsh & play_area
    coverage = ndimage.uniform_filter(surface.astype(float), (7, 9))
    clear = ndimage.distance_transform_edt(coverage > .67)
    score = clear - .24 * abs(x - 80) - .1 * abs(y - 21)
    score[~surface | (clear < 2) | (coverage < .79)] = -np.inf
    row, col = np.unravel_index(score.argmax(), score.shape)
    if np.isfinite(score[row, col]):
        return (col + .5) / 160, (row + .5) / 90
    return None


def ocean_terrain(frame):
    """Sample in screen-height units so a different aspect ratio only crops the sides."""
    h, w = frame.shape[:2]
    width = round(w*270/h)
    small = Image.fromarray(frame).resize((width,270), Image.Resampling.BOX)
    return np.asarray(small.crop((width//2-240, 0, width//2+240, 270)), dtype=np.int16).transpose(2,0,1)


def _heat_water(r, g, b):
    # During the Marsh heat wave even the open sea is amber. Only used
    # for an ocean pier, where the boardwalk must also be distinguishable.
    return ((r > 105) & (b > 44) & (r-g > 27) & (r-g < 54) & (g-b > 28) & (g-b < 52))


def ocean_trail(frame, place, *, junction=False, bridge=False):
    """Distance to the right branch, or lateral offset of the trail after turning."""
    r, g, b = ocean_terrain(frame)
    marsh = place == 'The marsh'
    if bridge and marsh:
        # The heat wave tints nearby grass amber too. In normal light
        # the wooden slats are darker and less saturated.
        warm = _heat_water(r, g, b)[35:110, 150:330].mean() > .20
        trail = (r > g+(47 if warm else 26)) & (g > b+16) & (r > 65)
    else:
        trail = (r > g+(15 if marsh else -20)) & (g > b+16) & (r > 75)
    if junction:
        # Look right of the player, away from the nameplate and quest HUD.
        band = trail[:, 285:330].mean(axis=1) > .66
        origin, tolerance = 135, 82
    else:
        band = trail[45:104].mean(axis=0) > .55
        origin, tolerance = 240, 44
    band = ndimage.binary_closing(band, np.ones(5, bool))
    spans = np.flatnonzero(np.diff(np.r_[False, band, False])).reshape(-1, 2)
    low, high = (49, 94) if marsh else (25, 67)
    matches = [int((a+b)//2)-origin for a,b in spans
               if low <= b-a <= high and abs((a+b)//2-origin) <= tolerance]
    return matches[0] if len(matches) == 1 else None


def ocean_edge(frame, place):
    """Find a pier ending in open water, with water on both sides of its tip."""
    if place == 'Town':
        return town_dock(frame)[1]
    r, g, b = ocean_terrain(frame)
    water = (g > r+9) & (b > r+13) & (b*2 > g)
    if place == 'The marsh':
        water |= _heat_water(r, g, b)
    deck = (r > g-18) & (g > b+16) & (r > 65) & ~water
    # The nameplate can cover the lip when the player reaches the end.
    # Use the silhouette for its edge and check for wood underneath it.
    solid = water[:, 220:260].mean(axis=1) < .36
    rows = np.flatnonzero(ndimage.uniform_filter1d(solid.astype(float), 9) > .65)
    rows = rows[rows >= 36]
    if not len(rows):
        return None
    edge = int(rows[0])-1
    if (not 45 <= edge <= 127
            or water[edge-30:edge-4, 148:332].mean() < .75
            or water[edge:edge+24, 179:196].mean() < .57
            or water[edge:edge+24, 284:301].mean() < .57
            or deck[edge+4:edge+54, 220:260].mean() < .36):
        return None
    return edge


def _cave_view(frame):
    h, w = frame.shape[:2]
    width = round(w*144/h)
    image = Image.fromarray(frame).resize((width, 144), Image.Resampling.BOX)
    return np.asarray(image.crop((width//2-128, 0, width//2+128, 144)), dtype=np.float32)


def cave_stairs(frame):
    """Offset of the repeated horizontal step edges between the crystal banks."""
    r, g, b = _cave_view(frame).transpose(2, 0, 1)
    edges = ((b[2:]-b[:-2] > 8) & (r[2:] < 65) & (g[2:] < 65)
             & (b[2:] > 54) & (b[2:] < 175))
    # Allow a little camera roll. Require several broad treads and bridge
    # narrow interruptions from the avatar or the fishing rod.
    rows = ndimage.maximum_filter1d(edges[21:109], 3, axis=0)
    broad = ndimage.uniform_filter1d(rows.astype(float), 13, axis=1) > .64
    count = (broad[1:] & ~broad[:-1]).sum(axis=0)
    spans = ndimage.binary_closing(count >= 4, np.ones(13, bool))
    offsets = [(s.start+s.stop)/2-128 for s, in ndimage.find_objects(ndimage.label(spans)[0])
               if 44 <= s.stop-s.start <= 90 and count[s].max() >= 6]
    return offsets[0] if len(offsets) == 1 and abs(offsets[0]) <= 32 else None


def cave_floor(frame):
    """Blue-channel relief of the cobbles. Omit the HUD, cat and nameplate."""
    blue = _cave_view(frame)[:, :, 2]
    detail = blue - ndimage.gaussian_filter(blue, 3)
    contrast = np.sqrt(ndimage.gaussian_filter(detail*detail, 5))
    terrain = np.clip(detail / np.maximum(3, contrast), -2, 2)
    terrain[:20] = terrain[105:] = 0
    terrain[:, :32] = terrain[:, 224:] = 0
    terrain[48:86, 106:150] = 0
    return terrain


def cave_offset(reference, current):
    """Horizontal correction to a live landmark, in 144-pixel view units."""
    # A lone bright edge or a blank capture cannot identify a junction.
    if any((part*part).sum() < 250 for view in (reference, current)
           for part in (view[:, :128], view[:, 128:])):
        return None
    shape = (160, 320)

    def spectrum(view):
        return np.fft.rfft2(view, s=shape, axes=(0, 1))
    pairs = spectrum(current) * spectrum(reference).conj()
    y, x = np.ogrid[-8:9, -35:36]
    match = np.fft.irfft2(pairs, s=shape, axes=(0, 1))[y, x]
    row, col = np.unravel_index(match.argmax(), match.shape)
    power = np.sqrt((current*current).sum() * (reference*reference).sum())
    if match[row, col] < .36*power or abs(row-8) > 5:
        return None
    return int(col)-35


def town_path_offset(frame):
    """Find the orange path between two hedges beyond Town square."""
    r, g, b = ocean_terrain(frame)
    path = (r > g+24) & (g > b+24) & (b*4 < g*3)
    green = (g > r-18) & (g > b+18)
    rows = ndimage.binary_closing(path[32:115], np.ones((1, 5), bool))
    centers = []
    for row, hedge in zip(rows, green[32:115]):
        spans = np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2)
        for a, b in spans:
            if (21 <= b-a <= 42 and abs((a+b)//2-240) <= 100
                    and hedge[a-14:a].sum() >= 8 and hedge[b:b+14].sum() >= 8):
                centers.append((a+b)//2)
    if len(centers) < 12:
        return None
    center = int(np.median(centers))
    if np.mean(np.abs(np.array(centers)-center) <= 7) < .8:
        return None
    return center - 240


def town_dock(frame):
    """Locate the near edge over grass and the outer edge over water independently."""
    r, g, b = ocean_terrain(frame)
    wood = (r > g+25) & (g > b+25) & (r > 125) & (b*4 < g*3)
    water = (g > r+9) & (b > r+13) & (b*2 > g)
    # A broad deck across the left of the screen ends at a corner
    # on the right, with open ocean in front and beside it.
    green = (g > r-18) & (g > b+18)
    wide = wood[:220,60:284].mean(axis=1) > .65
    rows = np.flatnonzero(ndimage.uniform_filter1d(wide.astype(float), 14) > .65)
    if not len(rows):
        return None, None
    entry, edge = int(rows[-1])+2, int(rows[0])-2
    if not 30 <= entry <= 182 or green[entry+6:entry+36, 74:210].mean() < .48:
        entry = None
    if (not 27 <= edge <= 127
            or water[max(0,edge-38):edge-4, 61:284].mean() < .46
            or water[edge:edge+42, 340:398].mean() < .45
            or wood[edge+5:edge+65, 52:284].mean() < .62):
        edge = None
    return entry, edge


def fishing_view(image):
    if isinstance(image, np.ndarray):
        image = Image.fromarray(image)
    thumbnail = image.resize((80, 48), Image.Resampling.BOX)
    return np.asarray(thumbnail, dtype=np.int16)[6:40, 4:76]


def local_bite_motion(view, reference):
    # The local bite pulls the camera. A nearby marker alone changes only a small patch.
    difference = view - reference
    difference -= np.median(difference, axis=(0, 1)).astype(np.int16)
    changed = np.abs(difference).max(axis=2) > 12
    tiles = changed.reshape(2, 17, 4, 18).mean(axis=(1, 3))
    return np.count_nonzero(tiles > .08) >= 4 or np.count_nonzero(tiles > .16) >= 3


def camera_shift(view, reference):
    # Verify that background details actually moved in different parts of the
    # player's camera. An avatar walking across one patch also changes its colors.
    columns, rows = set(), set()
    for y in (4, 14, 25):
        for x in (6, 22, 40, 58):
            patch = reference[y:y + 6, x:x + 8]
            if patch.mean(axis=2).std() < 4:
                continue
            area = view[y - 3:y + 9, x - 4:x + 12]
            windows = np.lib.stride_tricks.sliding_window_view(area, (6, 8), axis=(0, 1))
            error = np.abs(windows.transpose(0, 1, 3, 4, 2) - patch).mean(axis=(2, 3, 4))
            if error.min() + 1.2 < error[3, 4] * .85:
                columns.add(x)
                rows.add(y)
        if len(columns) >= 2 and len(rows) >= 2:
            return True
    return False


def own_marker(markers, size, anchor, frame=None):
    width, height = size
    if frame is not None and any(y > .8 * height for _, y in markers):
        # The rod slot and adjacent event timer can look like punctuation.
        # Require a real line here instead of accepting camera motion alone.
        slot = rod_slot(frame, True)
        if slot:
            cx, top, side = slot
            markers = [(x, y) for x, y in markers
                       if not (top <= y <= top + side and cx - 4.5*side <= x <= cx + 1.75*side)]
    points = [(x / width, y / height) for x, y in markers]
    if anchor is not None:
        ax, ay = anchor
        points = [(x, y) for x, y in points
                  if ((x - ax) / .065) ** 2 + ((y - ay) / .095) ** 2 <= 1]
    return points[0] if len(points) == 1 else None


def reel_positions(rgb, width=None):
    # A diagonal cast can move the meter to either side of the player.
    height = rgb.shape[0]
    width = width or rgb.shape[1]
    left, right = int(width * .085), min(rgb.shape[1], int(width * .915))
    # The reel follows the cat. A full overhead cast can push the red
    # bobber as far down as 92% of the client, well below the hotbar top.
    top, bottom = int(height * .02), height
    red, green, blue = rgb[top:bottom, left:right].transpose(2, 0, 1)
    muted = ((red >= 137) & (red <= 145) & (green >= 180) & (green <= 188) &
             (blue >= 103) & (blue <= 111))
    bright = ((red >= 162) & (red <= 170) & (green >= 208) & (green <= 216) &
              (blue >= 122) & (blue <= 130))
    target = muted | bright
    column_counts = target.sum(axis=0)
    center = int(column_counts.argmax())
    if column_counts[center] < 12:
        return None
    start, end = max(0, center - 36), min(right - left, center + 37)
    rows = np.flatnonzero(target[:, start:end].sum(axis=1) >= 5)
    if len(rows) < 12 or np.ptp(rows) > height * .34:
        return None
    red, green, blue = red[:, start:end], green[:, start:end], blue[:, start:end]
    bobber = ((red >= 210) & (red <= 224) & (green >= 65) & (green <= 80) &
              (blue >= 52) & (blue <= 69))
    # The event reel's red bow can share pixels with the bobber's color.
    # Select the densest group of red rows, so the bow cannot invalidate a valid bobber.
    reds_by_row = bobber.sum(axis=1)
    band = max(23, round(height * .037))
    density = np.convolve(reds_by_row, np.ones(band, dtype=int), mode='valid')
    first = int(density.argmax())
    if density[first] < 22:
        return None
    bobber_rows = np.repeat(np.arange(first, first + band), reds_by_row[first:first + band])
    return (float((rows.min() + rows.max()) / 2 + top),
            float(np.median(bobber_rows) + top))


def catch_dialog(rgb):
    height, width = rgb.shape[:2]
    top = round(height * .56)
    # The centered cream panel grows upward for event badges and quest text.
    area = rgb[top::2, ::2]
    r, g, b = area.transpose(2, 0, 1)
    cream = (r >= 232) & (r <= 254) & (g >= 217) & (g <= 246) & (b >= 180) & (b <= 222)
    labels, _ = ndimage.label(cream)
    for rows, cols in ndimage.find_objects(labels):
        panel_w = cols.stop - cols.start
        panel_h = rows.stop - rows.start
        # Short catches such as Old Boot use a narrower panel on wide screens.
        # Coordinates here are half-resolution from the sampling above.
        if panel_w < min(width * .14, height * .18) or panel_h < height * .038:
            continue
        if abs(cols.start + cols.stop - width / 2) > width * .06:
            continue
        if top + rows.stop * 2 < height * .86 or cream[rows, cols].mean() < .52:
            continue
        # The advance arrow stays near the panel's lower right across dialog sizes.
        corner = area[rows.start + panel_h // 2:rows.stop,
                      cols.start + 3 * panel_w // 4:cols.stop]
        red, green, blue = corner.transpose(2, 0, 1)
        pink = (red >= 148) & (red <= 183) & (green >= 78) & (green <= 112) & (blue >= 94) & (blue <= 131)
        if pink.sum() >= max(3, round(panel_w * .018)):
            return True
    return False


def title_play_target(rgb):
    """Recognize the game's title screen only. Never handle Roblox system prompts."""
    h, w = rgb.shape[:2]
    if not 1.67 <= w / h <= 1.93:
        return None
    # Check the blue title backdrop before doing the more expensive matching.
    sky = rgb[round(.04*h):round(.12*h):6, round(.20*w):round(.80*w):6]
    if not sky.size or sky.min() < 135 or np.ptp(sky.astype(np.int16), axis=(0,1)).max() > 28:
        return None
    r, g, b = sky.mean(axis=(0, 1))
    if not (145 < r < 218 and r + 4 < g < b + 2 and r + 12 < b < 247):
        return None
    image = np.asarray(Image.fromarray(rgb).resize((680, 383), Image.Resampling.BILINEAR))
    dark = image.max(axis=2) < 105
    # Separate the warm and white halves of the outlined title above the button.
    text = image[55:128, 45:416].astype(np.int16)
    red, green, blue = text.transpose(2, 0, 1)
    warm = (red > 210) & (red > blue + 55) & (green > 95)
    if (warm[:, :155].sum() < 850 or (text[:, 155:].min(axis=2) > 224).sum() < 1100
            or dark[55:128, 45:416].sum() < 850):
        return None
    # A wide orange button, its two-tone fill, and the centered Play text.
    pad = image[236:316, 105:355].astype(np.int16)
    r, g, b = pad.transpose(2, 0, 1)
    orange = (r > 206) & (g > 120) & (r > b + 55) & (g > b + 25)
    if orange.mean() < .67 or g[14:30, 163:223].mean() < g[45:65, 163:223].mean() + 13:
        return None
    ink = dark[251:303, 171:288]
    ys, xs = np.nonzero(ink)
    if not 105 < len(xs) < 640:
        return None
    if not (34 < np.ptp(xs) < 63 and 20 < np.ptp(ys) < 39 and
            abs(int(xs.min()) + int(xs.max()) - 118) < 15):
        return None
    word = ink[ys.min():ys.max()+1, xs.min():xs.max()+1]
    # Verify the tall P stem, narrow lower-case l and descending y.
    # An orange button with a short label such as Pay or Buy is insufficient.
    spans = np.flatnonzero(np.diff(np.r_[False, word.any(axis=0), False])).reshape(-1,2)
    if len(spans) not in (3,4):
        return None
    left, right = spans[1]
    stroke = word[:, left:right]
    bowl = word[:round(.76*len(word)), spans[0,1]//2:spans[0,1]]
    if (not .26 <= left / word.shape[1] <= .43 or right-left > .15*word.shape[1]
            or not stroke[:4].any() or stroke.sum(axis=0).max() < .59*len(word)
            or word[:, :4].sum(axis=0).max() < .58*len(word)
            or bowl[-4:].mean() > .20 or bowl[:len(bowl)//2].mean() < .09
            or word[-3:, :word.shape[1]//2].any() or not word[-3:, -16:].any()):
        return None
    # Avoid covering the letters on the verification frame.
    return round(w * .21), round(h * .72)


def menu_close_button(rgb):
    """Find the circular X in the header of a large centered game menu."""
    h, w = rgb.shape[:2]
    r, g, b = rgb[::3, ::3].transpose(2, 0, 1)
    cream = (r > 230) & (g > 220) & (b >= 185) & (r.astype(np.int16) > b.astype(np.int16) + 17)
    for rows, cols in ndimage.find_objects(ndimage.label(cream)[0]):
        top, left, right = rows.start * 3, cols.start * 3, cols.stop * 3
        if not (.4 * w < right - left < .96 * w and (rows.stop - rows.start) * 3 > .5 * h
                and top < h * .28 and abs(left + right - w) < .06 * w):
            continue
        x0 = right - round(.14 * h)
        area = rgb[top:top + round(.14 * h), x0:right]
        r1, g1, b1 = area.transpose(2, 0, 1)
        ink = (r1 < 70) & (g1 < 60) & (b1 < 80)
        pieces = ndimage.find_objects(ndimage.label(ink)[0])
        for ys, xs in pieces:
            d = xs.stop - xs.start
            if not (.036 * h < d < .086 * h and .90 * d < ys.stop - ys.start < 1.1 * d):
                continue
            if not .15 < ink[ys, xs].mean() < .38:
                continue
            cx, cy = (xs.start + xs.stop) // 2, (ys.start + ys.stop) // 2
            for dy, dx in pieces:
                if not (.22 * d < dx.stop - dx.start < .40 * d and .22 * d < dy.stop - dy.start < .40 * d):
                    continue
                if abs(dx.start + dx.stop - 2 * cx) + abs(dy.start + dy.stop - 2 * cy) > .15 * d:
                    continue
                cross = ink[dy, dx]
                if cross.trace() > .58 * len(cross) and np.fliplr(cross).trace() > .58 * len(cross):
                    return x0 + cx, top + cy
    return None


def rod_slot(rgb, basket_box=False):
    """Return rod selection when both hotbar slots are visible."""
    height, width = rgb.shape[:2]
    top = int(height * .73)
    left = int(width * .12)
    area = rgb[top:, left:int(width * .88)]
    r, g, b = area.transpose(2, 0, 1)
    dark = (r >= 28) & (r <= 58) & (g >= 20) & (g <= 58) & (b >= 34) & (b <= 84)
    # Plum has both more red and more blue than green. Ice Lake water
    # and the brown roof at Marsh spawn can otherwise join the two slots.
    dark &= (r > g) & (b > g)
    for y in np.flatnonzero(dark.sum(axis=1) > height * .19):
        runs = np.flatnonzero(np.diff(np.r_[False, dark[y], False])).reshape(-1, 2)
        wide = [(x, end) for x, end in runs if end - x >= height * .045]
        for (x, end), (basket, edge) in zip(wide, wide[1:]):
            size = edge - basket
            if not (2.8 * size < end - x < 3.9 * size and size * .07 < basket - end < size * .45):
                continue
            if abs(left + (x + edge) / 2 - width / 2) > size * .35:
                continue
            strip = area[y + 1:y + max(5, round(size * .13)), x + size // 2:end - size // 2]
            if not strip.size:
                continue
            r1, g1, b1 = strip.transpose(2, 0, 1)
            pink = (r1 >= 161) & (r1 <= 220) & (g1 >= 102) & (g1 <= 146) & (b1 >= 119) & (b1 <= 174)
            cream = (r1 > 235) & (g1 > 225) & (b1 > 196)
            selected = pink.mean(axis=1).max() > .82
            if selected or cream.mean(axis=1).max() > .82:
                if basket_box:
                    return left + (basket + edge)//2, top + y, size
                return bool(selected)
    return None


# Normalized digits from the hotbar, ordered 0 through 9.
_BAG_DIGITS = np.unpackbits(np.frombuffer(bytes.fromhex(
    '1f0fe71983e0f03c0f03c0f03c0f83e1dce7f87c'
    '01c0f0fc7f79fc7e1c0701c0701c0701c0701c07'
    '1e1fc63806018060180e0e0703c0e070380fffff'
    '3f1fee180701c0e0707c0bc0700c03c0fc77f8fc'
    '701c0f03c0e0386e3f8fffbfe0380e0380e03806'
    'ffbfec0b00c03f8ff99e01c0300c03c1fce7f0f8'
    '070180c0f0381e0701c8fff87e1f87e1fcf7f9fc'
    'f03fc0f00c0300c3fc7f02018060180601806008'
    '3f1fee1f0341dce1f07c3f1cfe1f03c0f877f8fc'
    '3f1fef3b87e1f87e3dff23c0f03c0701c0701c06'
), np.uint8)).reshape(10,160)


def bag_count(frame):
    box = rod_slot(frame, True)
    if not box:
        return None
    x, y, size = box
    crop = frame[y+round(.777*size):y+round(.94*size), x-size//3:x+size//3]
    if not crop.size:
        return None
    ink = (crop[:,:,0] < 189) & (crop[:,:,0] > 96)
    runs = np.flatnonzero(np.diff(np.r_[False,ink.any(0),False])).reshape(-1,2)
    digits = []
    for left,right in runs:
        glyph = ink[:,left:right]
        rows = np.flatnonzero(glyph.any(1))
        if len(rows) < .085*size:
            continue
        if right-left > size*.11:
            return None
        glyph = glyph[rows[0]:rows[-1]+1]
        bits = np.asarray(Image.fromarray(glyph.astype('uint8')*255).resize((10,16))) > 120
        errors = np.count_nonzero(_BAG_DIGITS != bits.ravel(), axis=1)
        if errors.min() > 38:
            return None
        digits.append(str(errors.argmin()))
    return int(''.join(digits)) if 1 <= len(digits) <= 4 else None


def crate_prompt(rgb):
    height, width = rgb.shape[:2]
    top, bottom = round(height * .49), round(height * .91)
    left, right = round(width * .26), round(width * .74)
    area = rgb[top:bottom, left:right]
    red, green, blue = area.transpose(2, 0, 1)
    gold = (red >= 244) & (green >= 183) & (green <= 211) & (blue >= 90) & (blue <= 122)
    cream = (red >= 239) & (green >= 224) & (blue >= 186) & (blue <= 230)
    components, _ = ndimage.label(gold)
    for box in ndimage.find_objects(components):
        rows, columns = box
        button_w, button_h = columns.stop - columns.start, rows.stop - rows.start
        if button_h < 15 or not 3.2 <= button_w / button_h <= 7.5:
            continue
        x = (columns.start + columns.stop) // 2
        if abs(left + x - width / 2) > width * .055:
            continue
        if gold[box].mean() < .52 or rows.start < button_h:
            continue
        # The centered gold Open crate button sits directly below a slightly wider cream prompt.
        prompt_top = max(0, rows.start - round(button_h * 1.13))
        prompt_bottom = rows.start - max(2, round(button_h * .27))
        half = button_w // 2
        prompt = cream[prompt_top:prompt_bottom, max(0, x - half):x + half]
        if prompt.size and prompt.mean() > .57:
            return True
    return False


def replay_root():
    import os
    if sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local'))
    return base / 'MeowfishingMacro' / 'Sales'


class SaleRecording:
    """Local shop-only replay. Failures writing diagnostics never change gameplay."""
    def __init__(self, directory=None):
        import uuid
        self.start = time.monotonic()
        self.last = -float('inf')
        self.frames = 0
        self.images = deque()
        self.size = None
        self.enabled = True
        self.in_shop = False
        self.data = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), status='Recording', events=[])
        directory = directory or replay_root()
        self.path = directory / (time.strftime('Sale-%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
        try:
            self.path.mkdir(parents=True, mode=0o700)
            template = Path(__file__).with_name('sale_replay.html').read_bytes()
            (self.path/'index.html').write_bytes(template)
            (self.path/'.sale-replay').touch()
            self._trim(directory)
            self.note('Auto sell started')
        except OSError:
            self.enabled = False

    def _trim(self, directory):
        import re
        owned = sorted((p for p in directory.glob('Sale-*') if p != self.path
                        and re.fullmatch(r'Sale-\d{8}-\d{6}-[0-9a-f]{8}', p.name)
                        and not p.is_symlink() and p.resolve().parent == directory.resolve()
                        and (p/'.sale-replay').is_file()), reverse=True)
        for folder in owned[2:]:
            try:
                for file in folder.iterdir():
                    if file.name in ('.sale-replay','index.html','timeline.js','timeline.tmp') or re.fullmatch(r'\d{5}\.jpg',file.name):
                        file.unlink()
                folder.rmdir()
            except OSError:
                pass

    def _save(self):
        import json
        temp = self.path/'timeline.tmp'
        temp.write_text('window.sale=' + json.dumps(self.data, separators=(',',':')) + ';', encoding='utf8')
        temp.replace(self.path/'timeline.js')

    def note(self, event, point=None, frame=None):
        if not self.enabled:
            return
        entry = dict(t=round(time.monotonic()-self.start,3), event=event)
        if frame:
            entry['frame'] = frame
        if point is not None and self.size:
            w, h = self.size
            entry['point'] = [round(float(point[0])/w,5), round(float(point[1])/h,5)]
        self.data['events'].append(entry)
        try:
            if not frame or self.frames % 4 == 1:
                self._save()
        except OSError:
            self.enabled = False

    def observe(self, rgb, force=False):
        now = time.monotonic()
        if not self.enabled or not self.in_shop or (not force and now-self.last < .30):
            return
        self.last = now
        self.frames += 1
        name = f'{self.frames:05d}.jpg'
        try:
            h,w = rgb.shape[:2]
            self.size = w,h
            image = Image.fromarray(rgb)
            image.thumbnail((1280,800),Image.Resampling.BILINEAR)
            image.save(self.path/name,quality=86)
            self.images.append(name)
            self.note('Game view',frame=name)
            # Preserve the event log even on a very long sale. Retain the latest images.
            if len(self.images) > 240:
                old = self.images.popleft()
                (self.path/old).unlink(missing_ok=True)
                for e in self.data['events']:
                    if e.get('frame') == old:
                        del e['frame']
                        break
        except (OSError,ValueError):
            self.enabled = False

    def finish(self, status):
        self.data['status'] = status
        self.note(status)
        self.in_shop = False


class FishingRun:
    def __init__(self, hwnd, aim, stop, report, diagnostics, christmas=None):
        self.hwnd = hwnd
        self.christmas = christmas if christmas is not None else threading.Event()
        self.next_idle_cast = None
        self.retract_pending = False
        self.verify_stowed = False
        self.stow_checks = self.retrieval_failures = 0
        self.aim = aim
        self.default_aim = aim
        self.cast_luck = None
        self.line_out = False
        self.check_existing = True
        self.recovery_attempts = 0
        self.last_target = None
        self.known_spot = None
        self.steps = 0
        self.approach = True
        self.simple = False
        self.auto_aim = False
        self.open_crates = True
        self.biome, self.bay = 'Current spot', False
        self.ocean_side = self.best_spot = False
        self.pan_rate = 1.615
        self.stall_views = {}
        self.return_to_spot = True
        self.fullscreen = True
        self.arrived = False
        self.route_failures = 0
        # Keep the travel leg and budget across focus changes and Trip objects.
        self.travel_started = False
        self.route_recoveries = 0
        self.recovery_pending = self.returning = False
        self.unproductive_casts = 0
        self.equip_failures = 0
        self.route_phase = None
        self.auto_sell = False
        self.sale_progress = 0
        self.sale_outcome = None
        self.sale_interrupted = False
        self.stop = stop
        self._report = report
        self.sale_recording = None
        self.diagnostics = diagnostics
        self.held = False
        self.collect_pending = False
        self.last_menu = -float('inf')
        self.caught = 0
        self.attempt = 0
        self.last_equip = -float('inf')
        self.respawning = False
        self.last_play = -float('inf')
        self.play_attempts = 0
        self.confirmed_bite = None
        self.cast_scene = None
        self.pre_cast_bobbers = []
        self.last_bobber = None

    def active(self):
        return not self.stop.is_set() and foreground() == self.hwnd and not minimized(self.hwnd)

    def report(self, message):
        if self.sale_recording:
            self.sale_recording.note(message)
        self._report(message)

    def release(self):
        if self.held:
            mouse(4, 0, 0, 0, 0)
            self.held = False

    def press(self):
        if not self.held and self.active():
            # A resume can start in the middle of a reel with the pointer
            # still on the macro window, possibly on a different monitor.
            point = wt.POINT()
            left, top, right, bottom = bounds(self.hwnd)
            if not get_cursor(ct.byref(point)) or not (left <= point.x < right and top <= point.y < bottom):
                self.center_pointer()
                if not self.active():
                    return
            mouse(2, 0, 0, 0, 0)
            self.held = True

    def center_pointer(self):
        x0, y0, x1, y1 = bounds(self.hwnd)
        self.move((x0 + x1) // 2, (y0 + y1) // 2)

    def click(self, duration):
        self.press()
        try:
            self.stop.wait(duration)
        finally:
            self.release()

    def move(self, x, y):
        if not self.active():
            return
        point = wt.POINT()
        if get_cursor(ct.byref(point)) and abs(point.x - x) <= 2 and abs(point.y - y) <= 2:
            return
        set_cursor(x, y)
        self.stop.wait(.05)

    def key(self, virtual_key, scan_code, duration=.05):
        if not self.active():
            return
        keyboard(virtual_key, scan_code, 0, 0)
        try:
            if duration <= .1:
                self.stop.wait(duration)
            else:
                end = time.monotonic() + duration
                while self.active():
                    remaining = end - time.monotonic()
                    if remaining <= 0 or self.stop.wait(min(.05, remaining)):
                        break
        finally:
            keyboard(virtual_key, scan_code, 2, 0)

    def capture(self):
        # Direct BitBlt capture: much faster than PIL ImageGrab, returns an RGB array.
        recording = self.sale_recording
        observe = recording and recording.in_shop and self.active()
        with ScreenCapture(bounds(self.hwnd)) as capture:
            frame = np.ascontiguousarray(capture.read())
        if observe and self.active():
            recording.observe(frame)
        return frame

    def save(self, rgb, name, **options):
        if self.diagnostics:
            Image.fromarray(rgb).save(self.diagnostics / name, **options)

    def prefix(self):
        return f'Caught {self.caught}  ·  ' if self.caught else ''

    def prepare_screen(self):
        """Set up a 16:9 client once at the start of an advanced run."""
        if not self.fullscreen or not self.active():
            return
        if sys.platform == 'darwin':
            return mac_backend.prepare_screen(self)
        info = MonitorInfo()
        info.size = ct.sizeof(info)
        if not monitor_info(monitor_for(self.hwnd,2),ct.byref(info)):
            return
        area = info.monitor
        target = (area.left,area.top,area.right,area.bottom)
        def full():
            return max(abs(x-y) for x,y in zip(bounds(self.hwnd),target)) <= 2
        if abs((area.right-area.left)/(area.bottom-area.top)-16/9) < .015:
            if full():
                return
            self.report('Setting up full screen')
            self.key(0x7A,0x57,.11)
            for _ in range(20):
                if self.stop.wait(.1) or not self.active():
                    return
                if full():
                    self.stop.wait(.55)
                    return
        elif full():
            self.key(0x7A,0x57,.11)
            self.stop.wait(.8)
        if not self.active() or full():
            return
        # Fit a 16:9 client on non-widescreen and ultrawide monitors.
        show = api(user32,'ShowWindow',wt.BOOL,wt.HWND,ct.c_int)
        outer = api(user32,'GetWindowRect',wt.BOOL,wt.HWND,ct.POINTER(wt.RECT))
        move = api(user32,'MoveWindow',wt.BOOL,wt.HWND,*([ct.c_int]*4),wt.BOOL)
        show(self.hwnd,9)
        if self.stop.wait(.25) or not self.active():
            return
        rect = wt.RECT()
        if not outer(self.hwnd,ct.byref(rect)):
            return
        l,t,r,b = bounds(self.hwnd)
        dw,dh = rect.right-rect.left-r+l, rect.bottom-rect.top-b+t
        a = info.work
        unit = min(120,(a.right-a.left-dw)//16,(a.bottom-a.top-dh)//9)
        if unit >= 40:
            w,h = unit*16+dw,unit*9+dh
            move(self.hwnd,(a.left+a.right-w)//2,(a.top+a.bottom-h)//2,w,h,True)
            self.stop.wait(.55)

    def run(self):
        try:
            self.stop.wait(.3)
            starting = True
            while not self.stop.is_set() and is_window(self.hwnd):
                if not self.active():
                    self.release()
                    self.check_existing = True
                    self.report('Paused · Return to Roblox to resume')
                    while not self.active() and not self.stop.is_set() and is_window(self.hwnd):
                        self.stop.wait(.15)
                    if not self.active():
                        break
                try:
                    if starting:
                        starting = False
                        self.prepare_screen()
                        if not self.active():
                            continue
                    if self.sale_interrupted:
                        self.report('Stopped · Check the shop before restarting')
                        return
                    if self.fish():
                        return
                except Exception as error:
                    self.release()
                    if self.sale_interrupted:
                        self.report('Stopped · Check the shop before restarting')
                        return
                    if self.simple:
                        if not isinstance(error, (OSError, RuntimeError)):
                            raise
                        self.report(f'{error} · Retrying in 3 seconds')
                        self.stop.wait(3)
                    elif self.stop.is_set() or not is_window(self.hwnd):
                        break
                    elif not self.active():
                        continue
                    elif not self.request_recovery(type(error).__name__):
                        raise
                    else:
                        self.check_existing = True
                        self.stop.wait(1.2)
            self.report('Stopped' if self.stop.is_set() else 'Stopped · Roblox closed')
        except Exception as error:
            # Leave a local source location if a future UI change trips a new path.
            import traceback
            try:
                directory = replay_root().parent
                directory.mkdir(parents=True, mode=0o700, exist_ok=True)
                trace = traceback.extract_tb(error.__traceback__)
                lines = [f'{Path(f.filename).name} {f.name} line {f.lineno}' for f in trace]
                (directory/'last-error.txt').write_text(
                    '\n'.join([time.strftime('%Y-%m-%d %H:%M:%S'), type(error).__name__, *lines]),
                    encoding='utf8')
            except OSError:
                pass
            self.report('Stopped · ' + str(error))
        finally:
            self.release()

    def request_recovery(self, reason):
        """Queue a verified reset. Only collecting a catch replenishes the budget."""
        if self.simple or self.sale_interrupted or self.stop.is_set():
            return False
        self.release()
        self.recovery_pending = False
        if self.route_recoveries >= 2:
            self.report('Stopped · ' + reason + ' after two route resets')
            return False
        self.route_recoveries += 1
        self.recovery_pending = True
        self.arrived = self.travel_started = False
        self.route_phase = None
        self.unproductive_casts = self.equip_failures = 0
        self.recovery_attempts = self.steps = 0
        via = 'The marsh' if self.biome == 'Town' else 'Town'
        plan = 'Checking return area' if self.biome == 'Current spot' else 'Reset via ' + via
        self.report(f'{reason} · {plan} ({self.route_recoveries}/2)')
        return True

    def select_shore(self, selection, ocean=False):
        # Keep the Travel area separate from its local pond or ocean side.
        self.biome, shortcut = destination(selection)
        self.ocean_side = shortcut or (ocean and self.biome in (*MAPPED_BAYS, 'Current spot'))
        # bay selects the alternate entry in ROUTES. Other mapped areas
        # use their own overhead ocean walks in Trip.navigate.
        self.bay = self.ocean_side and (self.biome, True) in ROUTES

    def travel_to_water(self):
        """A failed route may retry via a fresh, verified spawn."""
        if self.simple or self.sale_interrupted or not self.active():
            return False
        if self.arrived and not self.request_recovery('Casts keep missing'):
            return True
        trip = Trip(self)
        if self.recovery_pending:
            if not trip.reset_route():
                if not self.active():
                    return False
                trip.back_to_game()
                if not self.active():
                    return False
                self.stop.wait(2)
                return not self.request_recovery('Could not verify Travel')
            self.recovery_pending = self.returning = False
            self.travel_started = True
            self.route_phase = None
        target = trip.navigate(self.biome, self.bay)
        if not self.active():
            return False
        if target is None:
            self.route_failures += 1
            return not self.request_recovery('Shore not verified')
        return self._ready_to_cast(target)

    def _ready_to_cast(self, target):
        self.route_failures = self.recovery_attempts = self.steps = 0
        self.line_out = self.retract_pending = self.verify_stowed = False
        self.stow_checks = self.retrieval_failures = 0
        self.aim = self.default_aim = target
        self.last_target = self.known_spot = None
        self.confirmed_bite = self.cast_scene = self.last_bobber = None
        self.cast_luck = None
        self.pre_cast_bobbers = []
        self.arrived = True
        self.check_existing = False
        return False

    @property
    def selling_enabled(self):
        return not self.simple and self.auto_sell and supports_selling(self.biome)

    def visit_stall(self):
        """Only enter a sale between catches, never midway through a cast."""
        if (not self.selling_enabled or self.sale_progress < SALE_AT or self.line_out
                or self.collect_pending or self.retract_pending or self.sale_interrupted):
            return False
        if self.stop.is_set():
            return True
        recording = self.sale_recording = SaleRecording()
        self.report('Auto sell starting · Saving local replay' if recording.enabled
                    else 'Auto sell starting · Replay unavailable')
        self.sale_outcome = 'Sale interrupted'
        try:
            stopped = self._visit_stall()
        finally:
            recording.finish(self.sale_outcome)
            self.sale_recording = None
        if not recording.enabled and not stopped:
            self.report('Could not save local replay · Check storage')
        return stopped

    def _visit_stall(self):
        self.sale_interrupted = True
        trip = Trip(self)
        self.sale_recording.in_shop = True
        before = bag_count(self.capture()) if trip.active() else None
        found = trip.find_stall()
        place = self.biome
        ranked = False
        if found:
            self.sale_recording.in_shop = True
            merchant = Merchant(trip)
            if not merchant.trade(dry_run=False):
                self.report('Stopped · ' + (merchant.failure or 'Check the shop before restarting'))
                return True
            if merchant.batches:
                # A stable empty tray is required for every batch. If the HUD
                # is readable too, a contradictory bag count needs inspection.
                if before is not None and before > 0 and trip.active():
                    after = bag_count(self.capture())
                    if after is not None and after >= before:
                        self.stop.wait(.6)
                        after = bag_count(self.capture()) if trip.active() else None
                        if after is None or after >= before:
                            self.report('Stopped · Bag count did not decrease after sale')
                            return True
                self.sale_outcome = 'Sale complete'
                ranked = self.best_spot
            else:
                self.sale_outcome = 'No eligible fish'
            if getattr(trip, 'stall_view', None) is not None:
                area, view = trip.stall_view
                self.stall_views[area] = view
        elif trip.search_exhausted:
            self.sale_outcome = 'Stall not found'
        else:
            self.report('Stopped · ' + (trip.seller_failure or 'Could not verify the seller route'))
            return True

        # Never retry an uncertain transaction or turn a failed Travel check
        # into an unrelated recovery trip. Only a clean miss can retry later.
        self.sale_recording.in_shop = False
        self.sale_progress = 0
        self.report(self.sale_outcome + (' · Checking unlocked spots' if ranked
                                        else ' · Returning to ' + place))
        target = None
        if found and place == 'Crystal cave' and trip.cave_walk and trip.active():
            # The confirmed current Cave is already the highest ranked pond.
            # A failed shortcut falls back to the normal verified landing.
            target = trip.cave_pond()
        if not trip.active() or (target is None and not trip.spawn(place, ranked=ranked)):
            self.report('Stopped · Could not verify best spot landing' if ranked else
                        'Stopped · Could not verify return to ' + place + ' spawn')
            return True
        self.arrived = False
        self.travel_started = True
        self.route_phase = None
        self.recovery_pending = self.returning = False
        self.route_failures = self.unproductive_casts = self.equip_failures = 0
        self.sale_interrupted = False
        self.check_existing = False
        if target is not None:
            self.report('Crystal Cave pond verified · Resuming fishing')
            return self._ready_to_cast(target)
        if not found:
            self.report(f'Seller not found · Retrying after {SALE_AT} more fish')
        self.report('Spawn verified · Resuming shore route')
        return self.travel_to_water()

    def fish(self):
        no_meter = 0
        missing_since = None
        self.center_pointer()
        while self.active():
            frame = self.capture()
            if not self.simple and self.caught and (self.respawning or rod_slot(frame) is None):
                if self.respawning and rod_slot(frame) is not None:
                    if self.resume_after_play():
                        return True
                    no_meter = 0
                    continue
                point = title_play_target(frame)
                if point:
                    if self.resume_title(point):
                        return True
                    continue
                if self.respawning:
                    if time.monotonic() - self.last_play > 45:
                        self.report('Stopped · No hotbar after Play')
                        return True
                    self.stop.wait(.3)
                    continue
            if self.recover_current_screen(frame):
                self.line_out = False
                self.retract_pending = self.verify_stowed = False
                self.retrieval_failures = 0
                missing_since = None
                no_meter = 0
                self.stop.wait(.02)
                continue
            if not self.simple and rod_slot(frame) is None:
                # Unknown UI, loading screen or disconnected client. Never send
                # gameplay inputs until controls are visible again.
                if missing_since is None:
                    missing_since = time.monotonic()
                    self.report('Waiting for the fishing controls')
                elif time.monotonic() - missing_since >= 30 and not self.recovery_pending:
                    if not self.request_recovery('Fishing controls missing'):
                        return True
                    self.report('Recovery paused · Waiting for Roblox controls')
                self.stop.wait(.25)
                continue
            missing_since = None
            if self.retract_pending:
                self.retract_line(frame)
                if not self.retract_pending:
                    self.retrieval_failures = 0
                elif not self.simple and self.retrieval_failures >= 2:
                    self.line_out = self.retract_pending = self.verify_stowed = False
                    self.retrieval_failures = 0
                    if not self.request_recovery('Line would not retract'):
                        return True
                continue
            if self.christmas.is_set():
                if self.wait_for_lights(frame):
                    continue
            else:
                self.next_idle_cast = None
            # Finish any visible reel, catch, crate or retrieval first. A failed
            # equip can also require travel, but never press T on an unknown HUD.
            if (self.recovery_pending and not self.line_out and not self.check_existing
                    and rod_slot(frame) is not None):
                no_meter = 0
                if self.travel_to_water():
                    return True
                continue
            if not self.rod_ready(frame):
                if not self.simple and self.equip_failures >= 5 and rod_slot(frame) is False:
                    if not self.request_recovery('Rod did not equip'):
                        return True
                self.stop.wait(.25)
                continue
            if self.check_existing:
                self.check_existing = False
                marker = None if centered_nameplate(frame) else linked_bite(frame)
                if marker and self.active():
                    self.stop.wait(.065)
                    if self.active() and linked_bite(self.capture(), (marker[0], marker[1] + .035)):
                        self.report('Resuming waiting bite')
                        self.click(.05)
                        self.finish_bite(marker)
                        no_meter = 0
                        continue
                self.line_out = self.resume_line(frame)
            if not self.line_out:
                # Count every unproductive cycle, including missing meters,
                # timeouts, failed reels and missed result cards.
                # Give Current spot one extra cast after re-equipping before
                # giving up the user's exact position for the area's usual shore.
                limit = 5 if self.biome == 'Current spot' else 4
                if not self.simple and (self.recovery_pending or self.unproductive_casts >= limit):
                    if not self.recovery_pending and not self.request_recovery('Repeated missed catches'):
                        return True
                    no_meter = 0
                    if self.travel_to_water():
                        return True
                    continue
                if self.selling_enabled and self.sale_progress >= SALE_AT:
                    if self.visit_stall():
                        return True
                    continue
                if self.biome != 'Current spot':
                    if not self.arrived or (self.return_to_spot and self.recovery_attempts >= 3):
                        no_meter = 0
                        if self.travel_to_water():
                            return True
                        continue
                    # A coastal location can show two different bodies of water.
                    # The route's own target keeps casts on the selected side.
                    self.aim = self.default_aim
                    if self.recovery_attempts:
                        # Vary cast distance on the same side of the dock.
                        # Never switch from the local pool to the bay.
                        scale = (.87, 1.06)[self.recovery_attempts % 2]
                        self.aim = tuple(.5+(v-.5)*scale for v in self.default_aim)
                else:
                    if not self.simple and self.recovery_attempts and self.recover_spot(frame):
                        continue
                    if self.auto_aim and not self.recovery_attempts:
                        self.aim = self.last_target or water_target(frame) or self.default_aim
                self.attempt += 1
                meter_seen, full_charge = self.cast(frame)
                if not self.active():
                    self.check_existing = True
                    return False
                if self.christmas.is_set() and time.localtime().tm_min >= 10:
                    self.retract_pending = meter_seen
                    continue
                self.unproductive_casts += 1
                if not meter_seen:
                    no_meter += 1
                    reset_every = 4 if self.simple or self.biome == 'Current spot' else 3
                    if no_meter % reset_every == 0 and rod_slot(self.capture()) is True:
                        self.report('Checking rod · Resetting equipment')
                        self.key(0x31,0x02)
                        self.stop.wait(.4)
                    self.report(self.prefix() + 'Checking rod after missed cast')
                    # The input may have retrieved a previously cast line or
                    # missed the charge during an animation. Inspect again first.
                    self.stop.wait(min(3, .35 + .15 * no_meter))
                    self.check_existing = True
                    continue
                no_meter = 0
                bonus = '1.25× · ' if full_charge else ''
                self.report(self.prefix() + bonus + 'Checking the line')
            self.line_out = True
            marker = self.wait_for_bite(BITE_TIMEOUT)
            if not self.active():
                self.check_existing = True
                return False
            self.line_out = False
            if marker:
                no_meter = 0
                self.finish_bite(marker)
            elif not self.retract_pending:
                self.stop.wait(.18)
            if self.diagnostics and (self.caught >= 2 or self.attempt >= 4):
                return True
        return False

    def resume_title(self, point):
        """Only after a catch in this Advanced run, outside of a sale."""
        if time.monotonic() - self.last_play < 12:
            self.stop.wait(.4)
            return False
        if self.play_attempts >= 2:
            self.report('Stopped · Play did not open the game')
            return True
        if self.stop.wait(.6) or not self.active():
            return False
        trip = Trip(self)
        if title_play_target(self.capture()) != point or not trip.active():
            return False
        self.report('Title screen · Returning to the game')
        self.last_play = time.monotonic()
        self.play_attempts += 1
        if trip.click_point(point, lambda rgb: title_play_target(rgb) == point):
            self.respawning = True
            if self.active():
                self.center_pointer()
            self.report('Waiting for the hotbar after Play')
        return False

    def resume_after_play(self):
        # Play can put the character back at spawn. A cast that worked before
        # the title screen is no longer useful. Keep the bag and catch counters.
        if self.stop.wait(.6) or not self.active() or rod_slot(self.capture()) is None:
            return False
        if self.biome == 'Current spot':
            trip = Trip(self)
            menu = trip.open_map()
            place = menu.get('current') if menu else None
            if (place, False) not in ROUTES or not trip.back_to_game():
                if not self.active():
                    return False
                self.report('Stopped · Could not verify the area after Play')
                return True
            self.select_shore(place, self.ocean_side)
        self.release()
        self.respawning = self.arrived = self.travel_started = False
        self.route_phase = self.last_target = self.known_spot = None
        self.confirmed_bite = self.last_bobber = self.cast_scene = self.cast_luck = None
        self.check_existing = self.line_out = self.collect_pending = False
        self.retract_pending = self.verify_stowed = False
        self.recovery_pending = self.returning = False
        self.steps = self.recovery_attempts = self.route_failures = 0
        self.unproductive_casts = self.equip_failures = 0
        self.stow_checks = self.retrieval_failures = self.play_attempts = 0
        self.report('Game resumed · Looking for the shore at ' + self.biome)
        return False

    def finish_bite(self, marker):
        self.line_out = False
        if self.reel():
            self.confirmed_bite = marker
            self.remember_spot()
            self.collect()
        else:
            self.last_bobber = self.confirmed_bite = None
            self.check_existing = True
            self.stop.wait(.2)

    def remember_spot(self):
        self.recovery_attempts = self.steps = 0
        if self.cast_scene is not None:
            self.known_spot = self.cast_scene
            self.last_target = self.aim

    def resume_line(self, frame):
        """Recognize an existing float on start or after switching windows."""
        if self.line_out and luck_changed(self.cast_luck, luck_glyph(frame)) is True:
            self.report(self.prefix() + 'Resuming cast')
            return True
        if centered_nameplate(frame):
            return False
        candidates = [p for p in bobber_blobs(frame)
                      if .26 < p[0] < .87 and .14 < p[1] < .77 and line_to_player(frame, p)]
        if not candidates:
            return False
        self.stop.wait(.18)
        if not self.active():
            return False
        latest = self.capture()
        settled = [p for p in bobber_blobs(latest)
                   if any(near(p, q, .012, .02) for q in candidates) and line_to_player(latest, p)]
        if len(settled) != 1 or rod_slot(latest) is not True or centered_nameplate(latest):
            return False
        if not self.line_out:
            self.cast_luck = self.cast_scene = None
            self.pre_cast_bobbers = []
        self.last_bobber = settled[0]
        self.report(self.prefix() + 'Following existing line')
        return True

    def recover_spot(self, frame):
        """Re-aim first. Approach a visible shore only after repeated misses."""
        if self.simple:
            return False
        scene = fishing_view(frame)
        if (self.known_spot is not None and self.last_target is not None
                and self.recovery_attempts == 1):
            if np.abs(scene - self.known_spot).mean() < 12:
                self.aim = self.last_target
                return False
        target = water_target(frame, retry=True)
        if target is None:
            self.aim = self.default_aim
            self.report('Looking for open water · Retrying')
            self.stop.wait(min(4, self.recovery_attempts * .65))
            if not self.active() or rod_slot(self.capture()) is not True:
                return True
            return False
        self.aim = target
        # A missed charge can immediately enter recovery a second time.
        # Invalidate the scene and its target together.
        self.known_spot = self.last_target = None
        self.confirmed_bite = None
        self.last_bobber = None
        if (not self.approach or self.steps >= 2 or self.recovery_attempts < 2
                or self.recovery_attempts % 2 or not self.active()):
            return False
        x,y = target
        if abs(x-.5) > .18 or y >= .40 or centered_nameplate(frame) is False:
            return False
        self.report('Checking a short step toward water')
        self.steps += 1
        self.recovery_attempts += 1
        self.key(0x57, 0x11, .14)
        if self.stop.wait(.35) or not self.active():
            return True
        after = self.capture()
        if rod_slot(after) is True:
            closer = water_target(after, retry=True)
            if closer and abs(closer[0]-x) < .1 and closer[1] > y+.01:
                self.aim = closer
            else:
                self.report('No closer water · Stepping back')
                self.key(0x53, 0x1f, .14)
                self.steps = 2
                self.stop.wait(.35)
        return True

    def wait_for_lights(self, frame):
        now = time.monotonic()
        clock = time.localtime()
        starting = self.next_idle_cast is None
        if clock.tm_min < 10:
            if not starting:
                # Don't inherit a stale standby line at the top of the hour.
                self.check_existing = True
                self.next_idle_cast = None
                if self.standby_line(frame):
                    return True
            self.next_idle_cast = None
            return False
        if starting:
            self.next_idle_cast = now + 300
        if starting or self.check_existing or now >= self.next_idle_cast:
            self.check_existing = False
            if self.standby_line(frame):
                return True
        if now >= self.next_idle_cast and self.rod_ready(frame):
            self.report('Christmas mode · Five-minute idle cast')
            seen, _ = self.cast(frame)
            self.next_idle_cast = time.monotonic() + (300 if seen else 15)
            self.retract_pending = seen
            if seen:
                self.stop.wait(.55)
            return True
        remaining = max(0, int(self.next_idle_cast - now))
        self.report(f'Christmas mode · Waiting for {(clock.tm_hour + 1) % 24:02d}:00 · Idle cast in {remaining // 60}:{remaining % 60:02d}')
        self.stop.wait(.2 if clock.tm_min == 59 else 1)
        return True

    def standby_line(self, frame):
        if rod_slot(frame) is not True or centered_nameplate(frame):
            return False
        if self.line_out or self.resume_line(frame) or linked_bite(frame):
            self.report('Retrieving previous cast')
            self.line_out = False
            self.retract_pending = True
            self.verify_stowed = False
            return True
        return False

    def retract_line(self, frame):
        slot = rod_slot(frame)
        if slot is False:
            self.retract_pending = self.verify_stowed = False
            self.stow_checks = 0
            return
        if slot is None:
            self.stop.wait(.2)
            return
        if self.verify_stowed:
            if time.monotonic() - self.last_equip >= 1.2:
                if self.stow_checks >= 2:
                    # A mistaken line detection can make the first click
                    # cast instead. The equip key is ignored with a line out.
                    self.verify_stowed = False
                    self.stow_checks = 0
                    self.retrieval_failures += 1
                    return
                self.report('Confirming retrieval · Putting rod away')
                self.key(0x31, 0x02)
                self.last_equip = time.monotonic()
                self.stow_checks += 1
            self.stop.wait(.2)
            return
        x0, y0, x1, y1 = bounds(self.hwnd)
        self.move((x0 + x1) // 2, (y0 + y1) // 2)
        if not self.active():
            return
        # Check for the same newly landed float after clicking. A neighbor's
        # float already visible before our cast is excluded by locate_bobber.
        tracks = []
        now = time.monotonic()
        self.locate_bobber(frame, tracks, now)
        self.stop.wait(.3)
        if not self.active():
            return
        before = self.capture()
        bobber = self.locate_bobber(before, tracks, time.monotonic())
        self.report('Clicking to retract the line')
        self.verify_stowed = True
        self.click(.07)
        self.stop.wait(.85)
        if not self.active():
            return
        after = self.capture()
        float_gone = bobber is not None and not any(
            near(blob, bobber, .012, .02) for blob in bobber_blobs(after))
        camera_returned = False
        if self.cast_scene is not None:
            before_error = np.abs(fishing_view(before) - self.cast_scene).mean()
            after_error = np.abs(fishing_view(after) - self.cast_scene).mean()
            camera_returned = after_error + 2 < before_error * .65
        if float_gone or camera_returned:
            self.retract_pending = self.verify_stowed = False
            self.stow_checks = 0

    def rod_ready(self, frame):
        slot = rod_slot(frame)
        if slot is None:
            self.report('Waiting for rod slot to appear')
            return False
        if slot:
            self.equip_failures = 0
            return True
        self.line_out = False
        # A stowed rod cannot have a live line. Avoid adopting a neighbor's
        # float during the equip animation.
        self.check_existing = False
        if time.monotonic() - self.last_equip >= 1.2:
            self.equip_failures += 1
            self.report('Equipping fishing rod')
            self.key(0x31, 0x02)
            self.last_equip = time.monotonic()
        return False

    def recover_current_screen(self, frame):
        if not self.active():
            return False
        if rod_slot(frame) is None and self.close_menu(frame):
            return True
        if self.collect_pending or catch_dialog(frame):
            self.collect()
            return True
        elif crate_prompt(frame):
            self.open_crate()
            return True
        elif reel_positions(frame):
            if self.reel():
                self.remember_spot()
                self.collect()
            return True
        return False

    def close_menu(self, frame):
        if not self.simple and travel_ui(frame):
            # The tall full-screen Travel panel has a narrower header than
            # some other menus. Resume after switching away mid-navigation.
            if self.active() and time.monotonic() - self.last_menu >= 2:
                self.center_pointer()
                if self.active() and travel_ui(self.capture()):
                    self.report('Closing Travel · Checking location')
                    self.key(0x54,0x14,.085)
                    self.last_menu = time.monotonic()
                    self.stop.wait(.4)
                    self.check_existing = True
            return True
        point = menu_close_button(frame)
        if point is None:
            return False
        self.report('Fishing controls covered · Checking menu')
        self.stop.wait(.25)
        if not self.active() or time.monotonic() - self.last_menu < 2:
            return True
        box = bounds(self.hwnd)
        latest = self.capture()
        if menu_close_button(latest) != point or rod_slot(latest) is not None:
            return True
        self.move(box[0] + point[0], box[1] + point[1])
        if not self.active() or bounds(self.hwnd) != box:
            return True
        # The game enlarges some close controls on hover.
        after = self.capture()
        valid = menu_close_button(after) == point
        if not valid:
            valid = any(ui and ui['x'] == point for ui in (stall_ui(after), travel_ui(after)))
        if valid and self.active() and bounds(self.hwnd) == box:
            self.click(.06)
            self.last_menu = time.monotonic()
            self.stop.wait(.4)
            self.center_pointer()
            self.check_existing = True
        return True

    def cast(self, frame):
        if not self.active():
            return False, False
        x0, y0, x1, y1 = bounds(self.hwnd)
        scene = fishing_view(frame)
        if self.cast_scene is not None:
            # Compare the world above the avatars before each cast. If the view
            # changed a lot, the player moved, so forget the learned spots.
            difference = np.abs(scene[:16] - self.cast_scene[:16]).max(axis=2)
            if np.median(difference) > 30:
                self.confirmed_bite = None
                self.last_bobber = None
        self.cast_scene = scene
        self.cast_luck = luck_glyph(frame)
        self.last_bobber = None
        # Remember every orange blob before casting. Our bobber is the new one.
        self.pre_cast_bobbers = bobber_blobs(frame)
        if self.aim is None:
            self.aim = self.default_aim
        self.move(x0 + round((x1 - x0) * self.aim[0]), y0 + round((y1 - y0) * self.aim[1]))
        if self.active():
            # Roblox sometimes keeps the previous world ray after SetCursorPos.
            mouse(1, 1, 0, 0, 0)
            self.stop.wait(.075)
        self.report(self.prefix() + 'Charging cast')
        return self.charge((x0, y0, x1, y1))

    def locate_bobber(self, rgb, tracks, now):
        """Find our own bobber: a new orange blob since the cast that has stopped moving."""
        fresh = [blob for blob in bobber_blobs(rgb)
                 if not any(near(blob, old, .012, .02) for old in self.pre_cast_bobbers)]
        updated, settled, matched = [], [], set()
        for blob in fresh:
            match = next((track for track in tracks if near(blob, track, .01, .015)), None)
            first_seen = match[2] if match else now
            if match:
                matched.add(id(match))
            updated.append((blob[0], blob[1], first_seen, now))
            if now - first_seen >= .25:
                settled.append(blob)
        # Small, far bobbers can flicker out of a frame or two; keep them briefly.
        updated += [track for track in tracks if id(track) not in matched and now - track[3] < .6]
        tracks[:] = updated
        # Casts follow the camera, so the bobber lands in the middle band of the
        # view (seen between 30% and 75% down the screen in saved casts).
        ax, ay = self.aim
        # On an overhead cast the camera may swing round behind the player.
        if ay > .5 or abs(ax - .5) > .20:
            connected = [blob for blob in settled if .24 < blob[0] < .8 and
                         .11 < blob[1] < .58 and line_to_player(rgb, blob)]
            if len(connected) == 1:
                return connected[0]
        settled = [blob for blob in settled if abs(blob[0] - ax) <= .25 and -.35 <= blob[1] - ay <= .4]
        if len(settled) == 1:
            return settled[0]
        if settled and self.last_bobber:
            close = [blob for blob in settled if near(blob, self.last_bobber, .05, .06)]
            if len(close) == 1:
                return close[0]
        if len(settled) > 1:
            linked = [blob for blob in settled if line_to_player(rgb, blob)]
            if len(linked) == 1:
                return linked[0]
            if linked:
                return None
            ranked = sorted(settled, key=lambda blob: (blob[0] - ax) ** 2 + ((blob[1] - ay) * .6) ** 2)
            first = (ranked[0][0] - ax) ** 2 + ((ranked[0][1] - ay) * .6) ** 2
            second = (ranked[1][0] - ax) ** 2 + ((ranked[1][1] - ay) * .6) ** 2
            if second > 4 * first:
                return ranked[0]
        return None

    def wait_for_bite(self, timeout):
        box = bounds(self.hwnd)
        width, height = box[2] - box[0], box[3] - box[1]
        cast_started = time.monotonic()
        deadline = cast_started + timeout
        views = deque()
        camera_until = 0
        previous_marker = None
        bobber = self.last_bobber
        adopted = bobber is not None and self.cast_scene is None
        next_check = 0
        lost_since = None
        landed = False
        boosted = False
        next_prompt_check = 1.0 if adopted else 1.8
        waiting_marker = None
        tracks = []
        last_scan = 0
        bobber_missing_since = None
        index = 0
        with ScreenCapture(box) as capture:
            while self.active() and time.monotonic() < deadline:
                if self.christmas.is_set() and time.localtime().tm_min >= 10:
                    self.retract_pending = True
                    return False
                rgb = np.ascontiguousarray(capture.read())
                now = time.monotonic()
                elapsed = now - cast_started
                view = fishing_view(rgb)
                while len(views) > 1 and now - views[1][0] >= .5:
                    views.popleft()

                wide_markers = None
                if now >= next_check:
                    next_check = now + .18
                    if bounds(self.hwnd) != box:
                        self.check_existing = True
                        return False
                    slot = rod_slot(rgb)
                    if reel_positions(rgb):
                        return bobber or self.confirmed_bite or self.aim
                    if slot is not True:
                        if catch_dialog(rgb) or crate_prompt(rgb) or slot is False:
                            self.report('Fishing interrupted · Checking controls')
                            return False
                        if elapsed > 1.2:
                            return False
                    bonus = luck_changed(self.cast_luck, luck_glyph(rgb))
                    error = np.abs(view - self.cast_scene).mean() if self.cast_scene is not None else None
                    if elapsed >= .55 and bonus is True and not boosted:
                        boosted = True
                        # Slow bites at the Marsh can start at the 11 s cutoff.
                        # Give a confirmed line one short grace period. An
                        # unverified cast keeps its original deadline.
                        deadline += 3.0
                    if not landed and (boosted or bobber is not None):
                        landed = True
                        self.report(self.prefix() + 'Line out · Waiting for a bite')
                    if elapsed >= next_prompt_check:
                        # Check the entire view even when the tracked float is stale.
                        # Reuse these candidates for all paths on this frame.
                        wide_markers = global_markers(rgb)
                        prompt = linked_bite(rgb, markers=wide_markers)
                        if not prompt and bobber is not None and len(wide_markers) > 1:
                            prompt = linked_bite(rgb, bobber, wide_markers)
                        if not prompt and bobber is None and boosted and elapsed >= 2.5:
                            # When the line disappears, require one marker near
                            # the last catch or this cast's aim, never a HUD icon.
                            p = own_marker(wide_markers, (width, height), self.confirmed_bite, rgb)
                            if p and (self.confirmed_bite or near(p, self.aim, .17, .4)):
                                prompt = p
                        if prompt and waiting_marker and near(prompt, waiting_marker, .035, .055):
                            self.report('Hooking waiting bite')
                            self.click(.05)
                            return prompt
                        waiting_marker = prompt
                        # Confirm on the next fresh frame before a short
                        # animation ends. Never hook from a single icon.
                        delay = .06 if prompt else .18
                        next_prompt_check = elapsed + delay
                        next_check = min(next_check, now + delay)
                    # Require sustained evidence of idle. Brief disappearance
                    # during a bite or a change to a temporary luck buff is normal.
                    centered = elapsed > 1.65 and bonus is not True and centered_nameplate(rgb)
                    returned = centered or (error is not None and error < 10 and bonus is not True)
                    lost = boosted and bonus is False and (returned or bobber_missing_since is not None)
                    missed = elapsed > 1.65 and returned and not boosted and (not adopted or centered)
                    if lost or missed:
                        if lost_since is None:
                            lost_since = now
                        if now - lost_since >= .55:
                            self.recovery_attempts += 1
                            self.last_bobber = None
                            self.report('Line returned · Finding water')
                            return False
                    else:
                        lost_since = None
                if bobber is None and elapsed >= .6 and now - last_scan >= .15:
                    last_scan = now
                    bobber = self.locate_bobber(rgb, tracks, now)
                    if bobber:
                        self.last_bobber = bobber
                        self.report(self.prefix() + 'Bobber locked · Waiting for a bite')

                bobber_gone = False
                if bobber is not None:
                    # Follow the bobber as it drifts; notice when the fish pulls it under.
                    bx, by = round(bobber[0] * width), round(bobber[1] * height)
                    rx, ry = round(width * .03), round(height * .04)
                    patch = rgb[max(0, by - ry):by + ry, max(0, bx - rx):bx + rx]
                    orange = float_pixels(patch)
                    if np.count_nonzero(orange) >= 8:
                        ys, xs = np.nonzero(orange)
                        bobber = ((max(0, bx - rx) + xs.mean()) / width,
                                  (max(0, by - ry) + ys.mean()) / height)
                        bobber_missing_since = None
                    else:
                        bobber_missing_since = bobber_missing_since or now
                        bobber_gone = now - bobber_missing_since >= .12

                marker = None
                if elapsed >= .8:
                    moving = shifted = False
                    if views and now - views[0][0] >= .20:
                        moving = local_bite_motion(view, views[0][1])
                    if moving:
                        shifted = camera_shift(view, views[0][1])
                        if self.confirmed_bite is not None or shifted:
                            camera_until = now + .35
                    if bobber is not None:
                        # Fast path: look only right above our own bobber even without
                        # a detectable camera jerk. This also accepts
                        # "!" markers with unusual rim colors.
                        bx, by = bobber[0] * width, bobber[1] * height
                        roi = (bx - width * .07, by - height * .40, bx + width * .07, by + height * .085)
                        candidates = [(x / width, y / height)
                                      for x, y in bite_markers(rgb, roi, broad=True)]
                        candidates = [point for point in candidates if above_bobber(point, bobber)]
                        marker = candidates[0] if candidates else None
                        if marker is None and bobber_gone and shifted and boosted and bonus is True and (
                                luck_changed(self.cast_luck, luck_glyph(rgb)) is True):
                            # Our bobber was pulled under while the camera jerked:
                            # this is our bite even if the "!" was not recognized.
                            marker = previous_marker = bobber
                    if marker is None and bobber is None and now <= camera_until:
                        # Backup path (bobber hidden behind a player, or not found):
                        # a single "!" on screen during a real camera pull.
                        if wide_markers is None:
                            wide_markers = global_markers(rgb)
                        marker = own_marker(wide_markers, (width, height), self.confirmed_bite, rgb)
                    if (marker and previous_marker and abs(marker[0] - previous_marker[0]) < .035
                            and abs(marker[1] - previous_marker[1]) < .055):
                        self.click(.05)
                        self.report('Bite detected')
                        self.save(rgb, f'{self.attempt}-bite.png')
                        return marker
                    previous_marker = marker
                views.append((now, view))
                if self.diagnostics and index % 3 == 0:
                    self.save(rgb, f'{self.attempt}-wait-{index:03d}.jpg', quality=82)
                index += 1
                self.stop.wait(.018)
        if self.active():
            # One last check before retracting a late bite.
            frame = self.capture()
            if reel_positions(frame):
                return bobber or self.aim
            if rod_slot(frame) is True:
                prompt = linked_bite(frame)
                if prompt and not self.stop.wait(.06) and self.active():
                    second = linked_bite(self.capture())
                    if second and near(second, prompt, .035, .055) and self.active():
                        self.click(.05)
                        return second
            self.report('Line timed out · Resetting cast')
            self.retract_pending = (boosted or adopted or bobber is not None) and lost_since is None
            # A slow bite on a verified line isn't evidence we're off the bank.
            if self.retract_pending:
                self.recovery_attempts = 0
            else:
                self.recovery_attempts += 1
        return False

    def charge(self, box):
        samples = []
        release_frame = None
        full_charge = False
        x0, y0, x1, y1 = box
        center = (x0 + x1) // 2
        height = y1 - y0
        meter_box = (center - 150, y0 + round(height * .45),
                     center + 150, y0 + round(height * .81))
        with ScreenCapture(meter_box) as capture:
            self.press()
            try:
                started = time.monotonic()
                saw_meter_fill = meter_started = False
                while self.active() and time.monotonic() - started < 2.2:
                    pixels = capture.read()
                    fill, gold = charge_meter(pixels)
                    elapsed = time.monotonic() - started
                    if self.diagnostics:
                        samples.append((elapsed, fill, gold))
                    if saw_meter_fill and gold >= 100:
                        full_charge = True
                        if self.diagnostics:
                            release_frame = pixels.copy()
                        break
                    saw_meter_fill = saw_meter_fill or fill >= 55
                    meter_started = meter_started or fill >= 4
                    # The meter normally shows within ~0.05 s and is well filled by ~0.35 s.
                    # If it is not there, let go quickly and try again.
                    if not saw_meter_fill and (elapsed >= .8 or (not meter_started and elapsed >= .3)):
                        break
                    self.stop.wait(.003)
            finally:
                self.release()
            if self.diagnostics and self.active():
                if release_frame is not None:
                    Image.fromarray(release_frame).save(self.diagnostics / f'{self.attempt}-ready.png')
                (self.diagnostics / f'{self.attempt}-charge.txt').write_text(
                    '\n'.join(f'{elapsed:.3f} {fill} {gold}' for elapsed, fill, gold in samples), encoding='utf-8')
        return saw_meter_fill, full_charge

    def reel(self):
        started = time.monotonic()
        history = deque()
        last_seen = None
        notes = []
        end_frame = None
        x0, y0, x1, y1 = bounds(self.hwnd)
        with ScreenCapture((x0, y0, x0 + int((x1 - x0) * .92), y1)) as capture:
            try:
                while self.active() and time.monotonic() - started < 28:
                    frame = capture.read()
                    now = time.monotonic()
                    positions = reel_positions(frame, x1 - x0)
                    if positions:
                        target, bobber = positions
                        if last_seen is None:
                            self.report('Reeling')
                        if last_seen is None or now - last_seen > .13:
                            history.clear()
                        last_seen = now
                        history.append((now, bobber))
                        while len(history) > 2 and now - history[1][0] >= .055:
                            history.popleft()
                        oldest, old_bobber = history[0]
                        motion = (bobber - old_bobber) / max(.04, now - oldest)
                        lead = min(42., max(-42., motion * .14))
                        if bobber + lead > target + (0 if self.held else 2):
                            self.press()
                        else:
                            self.release()
                    elif last_seen is not None and now - last_seen > .16:
                        self.release()
                        # Leave as soon as the result screen shows instead of
                        # always waiting out the full timeout.
                        if now - last_seen > .65:
                            return self.active()
                        full = self.capture()
                        if catch_dialog(full) or crate_prompt(full):
                            if self.diagnostics:
                                end_frame = full
                            return self.active()
                    elif last_seen is None and now - started > 2.3:
                        return False
                    if self.diagnostics:
                        notes.append(f'{now - started:.3f}: {positions} held={self.held}')
                    self.stop.wait(.005)
            finally:
                self.release()
                if self.diagnostics:
                    (self.diagnostics / f'{self.attempt}-reel.txt').write_text('\n'.join(notes), encoding='utf-8')
                    if end_frame is not None:
                        Image.fromarray(end_frame).save(self.diagnostics / f'{self.attempt}-reel-end.png')
        return False

    def wait_for(self, condition, timeout, step=.015):
        deadline = time.monotonic() + timeout
        while self.active() and time.monotonic() < deadline:
            frame = self.capture()
            if condition(frame):
                return frame
            self.stop.wait(step)
        return None

    def collect(self):
        self.collect_pending = True
        started = time.monotonic()
        next_click = started
        result_seen = fish_seen = False
        visible_since = None
        while self.active():
            frame = self.capture()
            now = time.monotonic()
            if rod_slot(frame) is None and (title_play_target(frame) or self.close_menu(frame)):
                self.collect_pending = False
                return False
            if crate_prompt(frame):
                if self.open_crate():
                    fish_seen = False
                    break
                return False
            card = catch_dialog(frame)
            fish_seen = fish_seen or card
            if now - started > 16:
                self.collect_pending = False
                self.report('Checking for fishing controls')
                return False
            if card or rod_slot(frame) is None:
                visible_since = None
                if card or now - started >= .65:
                    result_seen = True
                if now >= next_click and (card or .8 <= now - started <= 12):
                    x0, y0, x1, y1 = bounds(self.hwnd)
                    self.move((x0 + x1) // 2, (y0 + y1) // 2)
                    check = self.capture()
                    if (self.active() and not crate_prompt(check) and not title_play_target(check)
                            and (catch_dialog(check) or rod_slot(check) is None)):
                        self.save(frame, f'{self.attempt}-catch.png')
                        self.click(.06)
                    next_click = time.monotonic() + .75
            else:
                if visible_since is None:
                    visible_since = now
                if result_seen and now - visible_since >= .18:
                    break
                if not result_seen and now - started >= 3.5:
                    self.collect_pending = False
                    self.report('Fishing controls ready · Casting again')
                    return False
            self.stop.wait(.025)
        if not self.active():
            return False
        self.collect_pending = False
        self.caught += 1
        self.unproductive_casts = self.equip_failures = 0
        if self.arrived:
            self.travel_started = False
            self.route_phase = None
            self.route_recoveries = 0
        if self.selling_enabled and fish_seen:
            self.sale_progress += 1
        if self.diagnostics:
            self.save(self.capture(), f'{self.attempt}-bagged.png')
        self.report(f'Caught {self.caught}')
        return True

    def open_crate(self):
        if not self.open_crates:
            self.report('Waiting for you to open the crate')
            while self.active() and (not self.open_crates):
                self.stop.wait(.15)
                if self.active() and not crate_prompt(self.capture()):
                    return True
            if not self.active():
                return False
        self.report('Opening crate · Pressing E')
        self.key(0x45, 0x12)
        if self.wait_for(lambda rgb: not crate_prompt(rgb), 2.5) is not None:
            if self.diagnostics and self.active():
                self.save(self.capture(), f'{self.attempt}-crate-opened.png')
            self.report('Crate opened')
            return True
        if self.active():
            self.report('Crate prompt stayed open')
        return False





# Stall Detector
"""Read the game shop from a Roblox client RGB frame. No input is sent."""
from PIL import Image
import numpy as np
from scipy import ndimage


# Each signature is the packed 24-by-8 foreground of the named text.
_STALL_WORDS = {
    'Shop / Sell': '0000009004869ac4de7d843ebd883fc2c84b008000008000',
    'E': 'fffffef80000f80000fffff07800007800007800007ffff8',
    'Cancel': '30000278000680000683bbfe84aa7e84aa72cdaa6b73abbb',
    'fish': '3f00c03700c03000c0ff7eff3760e3373e63370663377e63',
    'for': '3e0000300000300000fcfc7f30c67831867030c670307c30',
    '?': '3ffffcfc003f0003ff00fff003fc0003fc0000000000ff00',
    '+': '001e00001e00007e00fffffffffffe007e00007e00007800',
    'Hazel': '080006880006880006fbdfe6fa46e68a4cc68a50b78bde63',
    'Biscuit': '400002e40012b00002f5de5ff512d29cd3529477d2e5cdd2',
    'Buy': '7e0000c60240fe6363c36336cf3f1c78100c000018000030',
    'Sell': '3c00cce600ccc030ccf87ccc0edccc03f0ccc746dffe7c7f',
    'Add all': '21980a71981e51987ed7b8fef5d8be95d8be9dd8bf8fb8ff',
    'Select all': '420202e20206820306deff3e7ef22e3ad12eb7b12fef593f',
    'SELLING': 'ff9397ff93df9993dcfd93fb7d93fbb993bdffffbfffff97',
    'YOURS': '9b93e7dff3fff6f39c7473fe6473f766d3fd67debf638c96',
    'Close': 'f0000fff00ffffc3ff0ffff00ffff0ffc3ffff00fff0000f',
    'Take all back': 'c00002480c02400c025b3cbf6d3c7b6f307b6b3cbb59bcbe',
    'Take': 'fc02007c060010020010f24e11339b113bde113a4910fa4f',
    'Sell batch': '7e00c8c000ccc018cc7e64c8077cc80360ccc666dd7c3c7f',
}


def _stall_word(ink, word):
    yy, xx = np.nonzero(ink)
    if len(xx) < 6:
        return False
    text = ink[yy.min():yy.max() + 1, xx.min():xx.max() + 1]
    image = Image.fromarray(text.astype(np.uint8) * 255)
    bits = np.asarray(image.resize((24, 8), Image.Resampling.BOX)) > 82
    expected = np.unpackbits(np.frombuffer(bytes.fromhex(_STALL_WORDS[word]), np.uint8))
    return bool(np.count_nonzero(bits.ravel() != expected) <= 42)


def _shop_frame(rgb):
    return (isinstance(rgb, np.ndarray) and rgb.ndim == 3 and rgb.shape[2] == 3
            and rgb.dtype == np.uint8 and rgb.shape[0] >= 26 and rgb.shape[1] >= 26)


def shop_prompt_point(rgb):
    """Return a verified click point inside the Shop / Sell banner, if visible."""
    if not _shop_frame(rgb):
        return None
    h, w = rgb.shape[:2]
    top = round(h * .38)
    patch = rgb[top:round(h * .95)]
    r, g, b = patch.transpose(2, 0, 1)
    light = (r > 235) & (g > 225) & (b > 200)
    for rows, cols in ndimage.find_objects(ndimage.label(light)[0]):
        width, height = cols.stop - cols.start, rows.stop - rows.start
        if height < 26 or not 2.7 < width / height < 6.3:
            continue
        if abs(cols.start + cols.stop - w) > .12 * w or light[rows, cols].mean() < .58:
            continue
        tile = np.asarray(Image.fromarray(patch[rows, cols]).resize((574, 135)))
        title = tile[16:123, 120:447].max(axis=2) < 130
        key = tile[41:96, 487:537].min(axis=2) > 160
        icon = tile[24:111, 29:115]
        gold = (icon[:, :, 0] > 194) & (icon[:, :, 1] > 115) & (icon[:, :, 2] < 142)
        if gold.mean() > .2 and _stall_word(title, 'Shop / Sell') and _stall_word(key, 'E'):
            # Click the center of the title, away from the E key badge.
            return (cols.start + round(width * 285 / 574),
                    top + rows.start + round(height * 68 / 135))
    return None


def has_shop_prompt(rgb):
    return shop_prompt_point(rgb) is not None


def _coin_signs(pixels, *, distant=False):
    """Find the outlined gold coin even if a quest marker covers its left side."""
    h, w = pixels.shape[:2]
    r, g, b = pixels.transpose(2, 0, 1)
    cream = (r > 232) & (g > 220) & (b > 192) & (b < 245)
    gold = (r > 212) & (g > 146) & (g < 225) & (b < 143)
    dark = (r < 96) & (g < 96) & (b < 110)
    min_size, min_y = (.038, .025) if distant else (.055, .09)
    for rows, cols in ndimage.find_objects(ndimage.label(cream)[0]):
        size = rows.stop - rows.start
        # The cream pointer can touch the left edge of the pin after
        # scaling. Its right edge and height still define the circle.
        if not max(12, min_size*h) < size < .18*h or not .5*size < cols.stop-cols.start < 1.3*size:
            continue
        radius = size / 2
        x, y = cols.stop - radius, rows.start + radius
        if not .08*w < x < .92*w or not min_y*h < y < .95*h:
            continue
        # Ignore the gold bag icon in the centered hotbar.
        if y > .87*h and abs(x-w/2) < .26*h:
            continue
        ys = slice(max(0, int(y-size)), min(h, int(y+size)))
        xs = slice(max(0, int(x-size)), min(w, int(x+size)))
        yy, xx = np.ogrid[ys, xs]
        dist = ((xx-x+.5)**2 + (yy-y+.5)**2) / radius**2
        if (gold[ys, xs][dist < .6**2].mean() > .13
                and cream[ys, xs][(.65**2 < dist) & (dist < .95**2)].mean() > .34
                and dark[ys, xs][(1 < dist) & (dist < 1.16**2)].mean() > .15):
            yield x, y, size


def _stall_names(rgb, word, left, top, right, bottom):
    """Find small backed nameplates in a bounded part of the game view."""
    h = rgb.shape[0]
    patch = rgb[top:bottom, left:right]
    if not patch.size:
        return
    dark = patch.max(axis=2) < 108
    # The dark plate can merge with the stall or the coin outline. Group
    # adjacent letters instead, then check the backing and the actual word.
    brightness = patch.min(axis=2)
    ink = brightness > (140 if word == 'Hazel' else 148)
    words = ndimage.binary_closing(ink, np.ones((1, max(3, round(.006*h))), bool))
    for rows, cols in ndimage.find_objects(ndimage.label(words)[0]):
        height, width = rows.stop-rows.start, cols.stop-cols.start
        if not (.032*h < width < .075*h and .009*h < height < .024*h
                and (2.1 if word == 'Hazel' else 2.5)*height < width < 4.6*height):
            continue
        cx, cy = left+(cols.start+cols.stop)//2, top+(rows.start+rows.stop)//2
        pad = max(1, height//3)
        plate = dark[max(0, rows.start-pad):rows.stop+pad, max(0, cols.start-pad):cols.stop+pad]
        if plate.mean() < .55:
            continue
        # At small sizes a single antialiased edge can change a glyph.
        # Check both the full strokes and their brighter cores in place.
        if (_stall_word(ink[rows, cols], word)
                or (height < 14 and _stall_word(brightness[rows, cols] > 158, word))):
            yield cx, cy


def _biscuit_name(rgb, x, y, size):
    reach = round(1.3*size)
    for cx, cy in _stall_names(rgb, 'Biscuit', max(0, x-reach), y+size//2, x+reach, y+2*size):
        if abs(cx-x) <= .6*size and cy < .48*rgb.shape[0]:
            return cx, cy
    return None


def stall_walk_target(place, rgb):
    """Locate a stall by its coin and canopy or Town name. Never click a marker."""
    # Quartz's coin can be offscreen even within prompt range. Its path
    # starts at the verified Cave spawn, never at a Creek Woods lookalike.
    if place not in SELLERS or place == 'Crystal cave' or not _shop_frame(rgb):
        return None
    height, width = rgb.shape[:2]
    h = min(height, 480)
    w = round(width * h / height)
    pixels = np.asarray(Image.fromarray(rgb).resize((w, h), Image.Resampling.BOX))
    targets = []
    signs = list(_coin_signs(pixels, distant=place == 'Town'))
    if not signs and place == 'Creek woods':
        # The quest bar can hide Hazel's coin when looking straight down.
        # Require her full name AND the striped roof directly underneath.
        names = list(_stall_names(rgb, 'Hazel', width//4, 0, 3*width//4, height//4))
        if len(names) == 1:
            nx, ny = names[0]
            signs.append((nx*w/width, ny*h/height, None))
    for cx, cy, size in signs:
        # The Town awning is strongly foreshortened on arrival. Its coin
        # and name are readable before the overhead view hides both.
        if place == 'Town':
            name = _biscuit_name(rgb, round(cx*width/w), round(cy*height/h), round(size*height/h))
            if name:
                targets.append(np.array([name[0]*w/width, name[1]*h/height]))
                continue
            # A tiny badge alone is not evidence for the roof detector.
            if size <= .055*h:
                continue
        left, top = max(0, round(cx-.26*h)), max(0, round(cy-.26*h))
        patch = pixels[top:round(cy+.26*h), left:round(cx+.26*h)].astype(np.int16)
        r, g, b = patch.transpose(2, 0, 1)
        saturation = np.ptp(patch, axis=2)
        pale = (r > 95) & (r < 229) & (saturation < 23)
        # In sunset lighting the cream stripes turn yellow or tan.
        warm = (r > 145) & (g > 125) & (b > 70) & (g > b+30) & (g < b+95)
        if place == 'Town':
            pale |= warm & (r > g+30) & (r < g+73)
            colored = (g > r+12) & (g > b+10)
        elif place == 'The marsh':
            pale |= warm & (r > g+8) & (r < g+32)
            colored = (g > r+8) & (g > b+12) & (g < 210)
        else:  # Creek Woods
            pale |= warm & (np.abs(r-g) < 14)
            # Hazel's pale stripes have a green tint next to brown fabric.
            pale |= (r > 115) & (g > r+8) & (g < r+45) & (b > r) & (g > b)
            colored = ~pale & ((saturation > 32) | ((r > g+9) & (g > b+3)))
        # At an angle the ends of Hazel's stripes are offset by up to
        # a third of their length. Still require parallel bars and a
        # contrasting center band.
        offset_limit = .34 if place == 'Creek woods' else .30
        labels, _ = ndimage.label(ndimage.binary_opening(pale))
        stripes = []
        for label, (rows, cols) in enumerate(ndimage.find_objects(labels), 1):
            if max(rows.stop-rows.start, cols.stop-cols.start) < .05*h:
                continue
            y, x = np.nonzero(labels[rows, cols] == label)
            if x.size < .0006*h*h:
                continue
            # Estimate each stripe's axes, regardless of camera yaw.
            values, axes = np.linalg.eigh(np.cov((x, y)))
            thickness, length = np.sqrt(12 * values.clip(min=0))
            if not (.009*h < thickness < .05*h and .065*h < length < .24*h
                    and 2.5 < length/thickness < 12):
                continue
            center = np.array([cols.start+x.mean(), rows.start+y.mean()])
            normal, along = axes.T
            for other, axis, other_length in stripes:
                gap = center - other
                if (abs(axis @ normal) <= .96
                        or abs(gap @ along) >= offset_limit*max(length, other_length)
                        or not 1.45*thickness < abs(gap @ normal) < 2.7*thickness):
                    continue
                # The NPC name and quest counter can hide the *outer*
                # stripes. Sample the colored band between two pale bars.
                # The longer bar better estimates the middle when a label
                # clips one end of the other bar.
                anchor = center if length >= other_length else other
                midpoint = (center+other)/2
                middle = anchor + normal * ((midpoint-anchor) @ normal)
                samples = middle + np.linspace(-.32, .32, 11)[:, None] * length * along
                sx, sy = np.rint(samples).astype(int).T
                if (0 <= sx.min() and sx.max() < patch.shape[1] and 0 <= sy.min()
                        and sy.max() < patch.shape[0] and colored[sy, sx].mean() >= .73):
                    roof = middle + (left, top)
                    if size is not None or np.hypot(roof[0]-cx, roof[1]-cy) < .10*h:
                        targets.append(roof)
            stripes.append((center, normal, length))
    # A four-stripe roof gives several pairs. The nameplate can hide
    # the middle pair, leaving only the two ends of the same awning.
    if not targets or np.ptp(targets, axis=0).max() > .14*h:
        return None
    x, y = np.mean(targets, axis=0)
    return round(x * width/w), round(y * height/h)


def seller_sighting(place, frame):
    if has_shop_prompt(frame):
        return 'prompt'
    return stall_walk_target(place, frame)


def _sell_tab_center(ink):
    # The stall name moves the tab group. Locate the two rendered words
    # first, then verify their spacing and labels independently.
    occupied = ndimage.binary_closing(ink[28:89].any(axis=0), np.ones(12, bool))
    spans = ndimage.find_objects(ndimage.label(occupied)[0])
    centers = [(s.start + s.stop) // 2 for s, in spans if 38 <= s.stop - s.start <= 70]
    for buy in centers:
        if not 260 < buy < 680 or not _stall_word(ink[24:91, buy-36:buy+36], 'Buy'):
            continue
        for sell in centers:
            if 198 <= sell - buy <= 268 and _stall_word(ink[24:89, sell-36:sell+36], 'Sell'):
                return sell
    return None


def _sale_terms(ink, question=False, *, header=False):
    """Read the quantity and price separately from each rendering of an offer."""
    # The smaller header reads "13 fish · +764 coins". The main button
    # reads "Sell 13 fish +764" followed by the coin, outside this crop.
    # Locate the fixed labels first. The space after a thousands
    # separator can be wider than a word gap, especially on hover.
    # Keep the whole price between its anchors for the digit comparison.
    # In the small "coins" suffix even the i/n gap reaches six pixels.
    gap = 7 if header else 8
    mask = ndimage.binary_closing(ink.any(axis=0), np.ones(gap, bool))
    spans = [span for span, in ndimage.find_objects(ndimage.label(mask)[0])]
    if header:
        if len(spans) < 5 or not _stall_word(ink[:, spans[1]], 'fish'):
            return None
        dot = ink[:, spans[2]]
        if dot.shape[1] > 8 or dot.any(axis=1).sum() > 8 or spans[-1].stop-spans[-1].start < 30:
            return None
        quantity = ink[:, spans[0]]
        price_spans = spans[3:-1]
    else:
        if (len(spans) < (5 if question else 4)
                or not _stall_word(ink[:, spans[0]], 'Sell batch')
                or not _stall_word(ink[:, spans[2]], 'fish')):
            return None
        if question and not _stall_word(ink[:, spans[3]], 'for'):
            return None
        quantity = ink[:, spans[1]]
        price_spans = spans[4 if question else 3:]
    if any(b.start-a.stop > 2*gap for a, b in zip(price_spans, price_spans[1:])):
        return None
    amount = ink[:, price_spans[0].start:price_spans[-1].stop]

    def parts(word):
        edges = np.flatnonzero(np.diff(np.r_[False, word.any(axis=0), False]))
        return [word[:, a:b] for a,b in edges.reshape(-1,2)]

    count = parts(quantity)
    price = parts(amount)
    if not 1 <= len(count) <= 4 or not 2 <= len(price) <= 11:
        return None
    if question:
        if not _stall_word(price.pop(), '?'):
            return None
    elif not _stall_word(price.pop(0), '+'):
        return None
    result = []
    for part in count + price:
        y = np.flatnonzero(part.any(axis=1))
        crop = part[y[0]:y[-1]+1]
        if crop.shape[0] <= (7 if header else 10):
            result.append(None)  # Decimal point or thousands separator
            continue
        img = Image.fromarray(crop.astype('uint8') * 255)
        result.append(np.asarray(img.resize((12,16), Image.Resampling.BOX)) > 100)
    if any(x is None for x in result[:len(count)]) or all(x is None for x in result[len(count):]):
        return None
    return len(count), result


def _terms_match(first, second):
    if not first or not second or first[0] != second[0] or len(first[1]) != len(second[1]):
        return False
    for a, b in zip(first[1], second[1]):
        if a is None or b is None:
            if a is not b:
                return False
        elif np.count_nonzero(a != b) > 34:
            return False
    return True


def sale_confirmation(rgb, terms, target=None):
    """Confirm only the offer opened by this run with a matching quantity and price."""
    if not terms or not _shop_frame(rgb):
        return None
    h,w = rgb.shape[:2]
    r,g,b = rgb.transpose(2,0,1)
    paper = (r>235) & (g>218) & (b>182)
    for rows,cols in ndimage.find_objects(ndimage.label(paper)[0]):
        height, width = rows.stop-rows.start, cols.stop-cols.start
        if (width < w*.25 or not 1.91 < width/height < 2.09 or
                abs(cols.start+cols.stop-w) > .06*w or
                abs(rows.start+rows.stop-1.16*h) > .14*h):
            continue
        dialog = np.asarray(Image.fromarray(rgb[rows,cols]).resize((780,390)))
        ink = dialog.max(axis=2)<133
        if (not _stall_word(ink[280:347,95:343], 'Cancel')
                or not _stall_word(ink[280:347,467:599], 'Sell batch')):
            continue
        fill = dialog[278:342,460:671].astype(np.int16)
        if (np.abs(fill-[176,218,204]).max(axis=2)<32).mean() < .58:
            continue
        if not _terms_match(terms, _sale_terms(ink[74:142],question=True)):
            continue
        # Hover scales and translates the whole prompt. Recheck the terms
        # and require the pending click to remain well inside the Sell button.
        if target is not None:
            x = (target[0]-cols.start)*780/width
            y = (target[1]-rows.start)*390/height
            return target if 465 <= x <= 688 and 280 <= y <= 344 else None
        return (cols.start + round(652*width/780), rows.start + round(312*height/390))
    return None


def _sell_offer(panel, header):
    """Return bounds and terms for a mint Sell button matching the staged tray."""
    expected = _sale_terms(header, header=True)
    if not expected:
        return None
    # Find the actual filled button. Its size can change on hover.
    left, top = 792, 636
    region = panel[top:768, left:1592]
    r, g, b = region.astype(np.int16).transpose(2, 0, 1)
    mint = ((abs(r-176) < 38) & (abs(g-218) < 35) & (abs(b-204) < 35)
            & (g > r+19) & (g > b))
    for rows, cols in ndimage.find_objects(ndimage.label(mint)[0]):
        height, width = rows.stop-rows.start, cols.stop-cols.start
        if (width < 640 or not 60 <= height <= 122 or mint[rows, cols].mean() < .65
                or abs(cols.start + cols.stop - 800) > 60):
            continue
        button = region[rows, cols]
        # Read through the end of the price. The coin's outline and the
        # mouse cursor farther right must not become extra words.
        gold = (button[:, :, 0] > 201) & (button[:, :, 1] > 128) & (button[:, :, 2] < 142)
        coins = [(ys, xs) for ys, xs in ndimage.find_objects(ndimage.label(gold)[0])
                 if 16 <= ys.stop-ys.start <= 60 and 16 <= xs.stop-xs.start <= 60
                 and .56*width < xs.start < .81*width and gold[ys, xs].sum() > 60]
        if len(coins) != 1:
            continue
        _, coin = coins[0]
        text = button[4:-4, width//10:coin.start-8].max(axis=2)
        # Scaling can add a light fringe to a narrow digit on mint. Retry
        # using only the darker strokes, with the same full terms check.
        for threshold in (133, 122):
            terms = _sale_terms(text < threshold)
            if _terms_match(expected, terms):
                return (left+cols.start, top+rows.start, left+cols.stop, top+rows.stop), terms
    return None


def stall_ui(rgb):
    if not _shop_frame(rgb):
        return None
    h, w = rgb.shape[:2]
    r, g, b = rgb.transpose(2, 0, 1)
    light = (r > 235) & (g > 218) & (b > 182)
    for rows, cols in ndimage.find_objects(ndimage.label(light)[0]):
        width, height = cols.stop - cols.start, rows.stop - rows.start
        if width < w * .40 or height < h * .40 or abs(cols.start + cols.stop - w) > .12 * w:
            continue
        # Use panel-relative positions so desktop scaling and window moves
        # cannot move a click away from the verifying label.
        panel = np.asarray(Image.fromarray(rgb[rows, cols]).resize((1604, 786)))
        ink = panel.max(axis=2) < 135
        sell_tab = _sell_tab_center(ink)
        if sell_tab is None or not _stall_word(ink[32:82, 1522:1572], 'Close'):
            continue

        def point(x, y):
            return (cols.start + round(x * width / 1604), rows.start + round(y * height / 786))

        selected = (_stall_word(ink[116:169, 21:154], 'YOURS') and
                    _stall_word(ink[115:168, 806:972], 'SELLING'))
        # Locate Select all or Add all by its own text. An adjacent filter or an additional
        # inventory button can move the label inside the left column.
        add_all = None
        add_label = 'Add all'
        if selected:
            band = ink[120:163]
            letters = ndimage.binary_closing(band.any(axis=0), np.ones(12, bool))
            for span, in ndimage.find_objects(ndimage.label(letters)[0]):
                length = span.stop-span.start
                if not 340 <= span.start < 560 or not 51 <= length <= 101:
                    continue
                label = 'Select all' if length >= 78 else 'Add all'
                if not _stall_word(band[:,span], label):
                    continue
                center = (span.start+span.stop)//2
                # Select all is wider than Add all. Check both button edges
                # and keep the pointer off the letters, inside the right rim.
                rim = band[16:27].sum(axis=0) >= 5
                radius = 87 if label == 'Select all' else 71
                if (rim[center-radius-9:center-radius+7].any() and
                        band[:, center+radius-10:center+radius+12].sum() >= 12 and
                        not rim[center+radius-32:center+radius-24].any()):
                    add_all = point(center, 141)
                    add_label = label
                    break
        # Protected cards can remain in YOURS when the selection control
        # is disabled. Require the actual gray label, not just a missing one.
        disabled = False
        if selected and not add_all:
            letters = panel[120:163, 411:533].max(axis=2)
            disabled = ((letters < 120).sum() < 8 and
                        any(_stall_word(letters < 194, word) for word in ('Select all','Add all')))
        stock = selected and not disabled and ink[200:344, 48:255].mean() > .01
        cards = selected and ink[200:344, 833:1040].mean() > .01
        # Keep checking the tray even while its cards redraw. The cursor
        # can hide the last word of the Take all back control.
        take_back = selected and (_stall_word(ink[120:163, 1370:1550], 'Take all back') or
                                  _stall_word(ink[120:163, 1370:1450], 'Take'))
        # The rendered count and price in the tray header stay outside the
        # hover effects. Also include the first row of fish names, not moving art.
        tray_id = None
        header = ink[119:164, 975:1320]
        summary = selected and header.sum() >= 25
        batch = cards or take_back or summary
        if cards and summary:
            names = ink[260:296, 840:1550]
            # Preserve the ink and mark antialiased edges separately. Hover
            # can change a gray edge pixel without changing the text.
            def edges(area):
                levels = area.max(axis=2)
                return int.from_bytes(np.packbits((levels >= 120) & (levels < 150)), 'big')

            tray_id = (np.packbits(header).tobytes(), int.from_bytes(np.packbits(names), 'big'),
                       edges(panel[119:164, 975:1320]), edges(panel[260:296, 840:1550]))
        offer = _sell_offer(panel, header) if take_back and tray_id else None
        terms = sell = sell_bounds = None
        if offer:
            (x0, y0, x1, y1), terms = offer
            sell = point(x0+.87*(x1-x0), (y0+y1)/2)
            sell_bounds = (point(x0, y0), point(x1, y1))
        return {'terms': terms, 'tray_id': tray_id, 'x': point(1547, 56), 'tab': point(sell_tab, 57), 'scale': width / 1604,
                'add': add_all, 'add_label': add_label,
                'sell': sell, 'sell_bounds': sell_bounds,
                'take_back': point(1460, 141) if take_back else None,
                'selected': selected, 'ready': bool(offer),
                'stock': bool(stock), 'batch': bool(batch), 'disabled': bool(disabled)}
    return None


# Map Detector
import numpy as np
from scipy import ndimage


def travel_ui(rgb):
    """Read Travel rows from their paired plate/icon colors and visible Go buttons."""
    palettes = {
        'Your house': ((214, 160, 112), (150, 90, 45)),
        'Town': ((232, 194, 122), (192, 86, 47)),
        'Creek woods': ((127, 176, 105), (62, 125, 70)),
        'The marsh': ((143, 163, 122), (107, 127, 58)),
        'The beach': ((230, 211, 163), (42, 127, 154)),
        'Crystal cave': ((127, 214, 232), (122, 90, 194)),
        'Ice lake': ((191, 227, 242), (79, 134, 184)),
    }
    red, green, blue = rgb.transpose(2, 0, 1)
    cream = (red >= 238) & (green >= 226) & (blue >= 205) & (blue <= 229)
    gold = (red >= 238) & (green >= 205) & (green <= 222) & (blue >= 141) & (blue <= 160)
    lucky = (red >= 238) & (green >= 210) & (green <= 230) & (blue >= 110) & (blue <= 132)
    rows = {}
    labels, _ = ndimage.label(cream | gold | lucky)
    for ys, xs in ndimage.find_objects(labels):
        h, w = ys.stop - ys.start, xs.stop - xs.start
        if h < 24 or not 3.4 < w / h < 11 or xs.start < h * 1.3:
            continue
        plate = rgb[ys, xs.start - round(1.3 * h):xs.start].astype(np.int16)
        for name, (background, icon) in palettes.items():
            if w <= 4.5 * h and name != 'Town':
                continue
            if (np.abs(plate - background).max(axis=2) <= 16).mean() < .42:
                continue
            if (np.abs(plate - icon).max(axis=2) <= 18).mean() > .025:
                rows[name] = (ys, xs)
                break
    if len(rows) < 3:
        return None

    height = round(float(np.median([ys.stop - ys.start for ys, _ in rows.values()])))
    right = max(xs.stop for _, xs in rows.values())
    top = min(ys.start for ys, _ in rows.values())
    # Town shares a short card row with Your house. A pinned quest (e.g.
    # The beach) can appear above that row. Identify the neighboring card
    # by its house icon, independently of the row's position.
    split_town = False
    if 'Town' in rows:
        town_y, town_x = rows['Town']
        if right-town_x.stop > height*1.9:
            adjacent = rgb[town_y, town_x.stop:right].astype(np.int16)
            house, home_icon = palettes['Your house']
            split_town = ((np.abs(adjacent-house).max(axis=2) <= 16).mean() > .5 and
                          (np.abs(adjacent-home_icon).max(axis=2) <= 18).mean() > .012)
    if (not split_town and 'Your house' not in rows and 'Town' in rows and rows['Town'][0].start == top
            and max(xs.start for _,xs in rows.values())-min(xs.start for _,xs in rows.values()) < .2*height):
        # The cursor or hover styling can split the house row in the
        # single-column full-screen menu. Infer its top from the row spacing.
        spacing = sorted(ys.start for ys,_ in rows.values())[1] - top
        if height <= spacing <= 1.25*height:
            top -= spacing
    # Find the small circular close control above the rightmost card.
    left, upper = max(0, right - height), max(0, top - round(height * 1.3))
    head = rgb[upper:top, left:right + height // 2]
    r, g, b = head.transpose(2, 0, 1)
    dark = (r < 106) & (g < 128) & (b < 180)
    if height < 57:
        # At small scales the thin close ring blends into the pale header.
        # Include its antialiased edge, retaining the shape and position checks.
        dark |= (r < 166) & (g < 162) & (b < 176)
    labels, _ = ndimage.label(dark, np.ones((3, 3), dtype=bool))
    close = None
    for ys, xs in ndimage.find_objects(labels):
        h, w = ys.stop - ys.start, xs.stop - xs.start
        if not (.53 * height < h < .8 * height and .88 < w / h < 1.12):
            continue
        cx, cy = left + (xs.start + xs.stop) // 2, upper + (ys.start + ys.stop) // 2
        if abs(cx - right) < height * .4 and .45 * height < top - cy < .85 * height:
            close = (cx, cy)
            break
    if close is None:
        return None

    current, places = None, {}
    for name, (ys, xs) in rows.items():
        h = ys.stop - ys.start
        highlighted = gold[ys, xs].mean() > .65
        if name == 'Your house':
            continue
        # A hover halo can break the cream strip at the button's edge. Read
        # the full column width from the aligned plates before locating teal.
        edge = (xs.stop if name == 'Town' and split_town else
                max(col.stop for _, col in rows.values() if abs(col.start - xs.start) < h * .2))
        left = edge - 2 * h
        button_area = rgb[ys, left:edge]
        r, g, b = button_area.transpose(2, 0, 1)
        teal = (r < 85) & (g > 105) & (g < 166) & (b >= 104) & (b < 193)
        # The quest destination uses a gold Go button, including the
        # compact Town card. Neither a gold card nor a lock is clickable.
        quest = (r > 190) & (g > 128) & (g < 202) & (b < 87)
        button = teal | quest
        # Lucky Waters uses a yellow card for both the current and a remote
        # destination. A visited one has the small "you are here" caption.
        if lucky[ys, xs].mean() > .65 and button.mean() < .03:
            caption = (r < 180) & (g < 158) & (b < 163)
            middle = caption[h // 3:2 * h // 3, h // 2:-h // 5]
            highlighted = middle.any(axis=0).mean() > .4
        labels, _ = ndimage.label(button)
        for by, bx in ndimage.find_objects(labels):
            bh, bw = by.stop - by.start, bx.stop - bx.start
            if not (.57 * h < bh < .82 * h and 1.45 < bw / bh < 1.85):
                continue
            cx, cy = (bx.start + bx.stop) // 2, (by.start + by.stop) // 2
            if abs(cy - h / 2) > h * .1 or button[by, bx].mean() < .62:
                continue
            # Require pale Go lettering inside the button fill.
            lettering = button_area[cy - bh // 4:cy + bh // 4, cx - bw // 4:cx + bw // 4]
            if (lettering.min(axis=2) >= 170).mean() < .12:
                continue
            places[name] = (left + cx, ys.start + cy)
            break
        # A highlighted quest with Go is a destination, not "you are here".
        if highlighted and name not in places:
            if current is not None or button.mean() >= .03:
                return None
            current = name
    return {'x': close, 'current': current, 'places': places}


# Compass
import numpy as np
from PIL import Image
from scipy import ndimage


def compass_signature(rgb):
    """Terrain colors, local contrast and oriented edges around a Travel spawn."""
    height, width = rgb.shape[:2]
    size = (round(width * 240 / height), 240)
    small = Image.fromarray(rgb).resize(size, Image.Resampling.BOX)
    pixels = np.asarray(small, dtype=np.float32)
    h, w = pixels.shape[:2]
    red, green, blue = ndimage.gaussian_filter(pixels, (2.5, 2.5, 0)).transpose(2, 0, 1)
    light = .30 * red + .55 * green + .15 * blue
    # With the overhead camera, the terrain under the avatar rotates around a
    # point slightly below the center of the window.
    radius = h * np.geomspace(.108, .55, 20)[:, None]
    angles = np.arange(180) * (2 * np.pi / 180)
    x = (w - 1) / 2 + radius * np.cos(angles)
    y = (h - 1) / 2 + .015 * h + radius * np.sin(angles)
    middle = np.abs(x - w / 2) < .32 * h
    small_hud = height < 750
    valid = ((x > (.13 if small_hud else .065) * w) & (x < .93 * w) &
             (y > h * np.where(middle, .17, .11)) & (y < h * np.where(middle, .805, .905)))
    # Limit bright areas and near-black shadows to preserve terrain boundaries
    # between day, sunset and night.
    relief = light - ndimage.gaussian_filter(light, 9)
    gy, gx = np.gradient(light)
    magnitude = np.sqrt(gx * gx + gy * gy + 3.)
    coordinate = (y[valid], x[valid])
    def sample(channel):
        return ndimage.map_coordinates(channel, coordinate, order=1)

    signature = np.full((*valid.shape, 6), -128, dtype=np.int8)
    for i, (channel, floor) in enumerate(zip((light, red - green, blue - green, relief),
                                             (12, 10, 10, 4))):
        values = sample(channel)
        values -= np.median(values)
        values /= max(floor, values.std())
        signature[valid, i] = np.rint(38 * np.clip(values, -2., 2.))
    # Project edges onto the local radial and tangential axes. A camera turn
    # then shifts every channel by the same amount along the angle dimension.
    nx = np.broadcast_to(np.cos(angles), valid.shape)[valid]
    ny = np.broadcast_to(np.sin(angles), valid.shape)[valid]
    dx, dy = sample(gx / magnitude), sample(gy / magnitude)
    signature[valid, 4] = np.rint(58 * (dx * nx + dy * ny))
    signature[valid, 5] = np.rint(58 * (dy * nx - dx * ny))
    return signature


def heading(ref, rgb):
    """Clockwise correction to the reference heading, with match quality."""
    def spectra(descriptor):
        mask = descriptor[:, :, 0] != -128
        values = np.where(mask[:, :, None], descriptor, 0).astype(np.float32)
        # Give structural detail more weight across lighting changes. Limit
        # the influence of individual high-contrast objects such as players.
        values *= np.array([1, .4, .4, 1.5, 1.5, 1.5], dtype=np.float32)
        values /= np.sqrt(np.sum(values * values, axis=2, keepdims=True) + 45 ** 2)
        power = (values * values).sum(axis=2)
        return tuple(np.fft.rfft(v, axis=1) for v in (values, mask, power))

    current = compass_signature(rgb)
    a, mask_a, power_a = spectra(ref)
    b, mask_b, power_b = spectra(current)
    length = ref.shape[1]
    scores = []
    for offset in range(-2, 3):
        i = slice(max(0, offset), len(ref) + min(0, offset))
        j = slice(max(0, -offset), len(ref) - max(0, offset))
        dot = np.fft.irfft((a[i] * b[j].conj()).sum(axis=(0, 2)), n=length)
        left = np.fft.irfft((power_a[i] * mask_b[j].conj()).sum(axis=0), n=length)
        right = np.fft.irfft((mask_a[i] * power_b[j].conj()).sum(axis=0), n=length)
        scores.append(dot / np.sqrt(np.maximum(left * right, 1.)))
    curve = np.max(scores, axis=0)
    peak = int(curve.argmax())
    before, best, after = curve[peak - 1], curve[peak], curve[(peak + 1) % length]
    fraction = .5 * (after - before) / max(1e-6, 2 * best - before - after)
    correction = ((peak + fraction) * 360 / length + 180) % 360 - 180
    distance = np.abs((np.arange(length) - peak + length // 2) % length - length // 2)
    background = curve[distance > length / 15]
    margin = best - background.max()
    quality = np.clip(best * 1.25, 0, 1) * np.clip(margin / .32, 0, 1)
    return float(correction), float(quality)


# Bank
import numpy as np
from PIL import Image
from scipy import ndimage


def bank_signature(rgb):
    """Compact terrain map in screen-height units, masking the HUD and avatar."""
    height, width = rgb.shape[:2]
    pixels = round(40 * width / height)
    mini = Image.fromarray(rgb).resize((pixels, 40), Image.Resampling.BOX)
    y, x = np.ogrid[:40, :72]
    col = x + (pixels - 72) // 2
    middle = np.abs(x - 35.5) < 13
    mask = ((col > .08 * pixels) & (col < .95 * pixels) &
            (y > np.where(middle, 5, 2)) & (y < np.where(middle, 32, 37)) &
            ((x - 35.5) ** 2 + (y - 19.5) ** 2 > 15))
    if height < 750:
        mask &= (col > .135 * pixels) & (y > np.where(middle, 6, 3))
    image = np.asarray(mini, dtype=np.float32)[:, np.clip(col[0], 0, pixels - 1)]
    r, g, b = ndimage.gaussian_filter(image, (.65, .65, 0)).transpose(2, 0, 1)
    light = .3 * r + .55 * g + .15 * b
    relief = light - ndimage.gaussian_filter(light, 3)
    channels = (light, r - g, b - g, relief)
    descriptor = np.full((40, 72, len(channels)), -128, dtype=np.int8)
    for i, (channel, floor) in enumerate(zip(channels, (12, 8, 8, 5))):
        value = channel[mask]
        value -= np.median(value)
        descriptor[mask, i] = np.rint(40 * np.clip(value / max(floor, value.std()), -2.5, 2.5))
    return descriptor


def _bank_align(reference, current):
    shape = (48, 80)
    h, w = current.shape[:2]
    y, x = np.ogrid[:h, :w]
    cy, cx = (h - 1) / 2, (w - 1) / 2
    dy, dx = np.ogrid[-6:7, -6:7]

    def spectrum(signature):
        valid = signature[:, :, 0] != -128
        data = np.where(valid[:, :, None], signature, 0).astype(np.float32)
        return np.fft.rfft2(np.dstack((data, (data * data).sum(axis=2), valid)), s=shape, axes=(0, 1))

    ref = spectrum(reference)

    def score(angle):
        radians = np.deg2rad(angle)
        c, s = np.cos(radians), np.sin(radians)
        yi = np.rint(cy + c * (y - cy) - s * (x - cx)).astype(int)
        xi = np.rint(cx + s * (y - cy) + c * (x - cx)).astype(int)
        valid = (yi >= 0) & (yi < h) & (xi >= 0) & (xi < w)
        rotated = np.full_like(current, -128)
        rotated[valid] = current[yi[valid], xi[valid]]
        cur = spectrum(rotated).conj()
        pairs = np.dstack(((ref[:, :, :4] * cur[:, :, :4]).sum(axis=2),
                           ref[:, :, 4] * cur[:, :, 5], ref[:, :, 5] * cur[:, :, 4]))
        cross, a, b = np.fft.irfft2(pairs, s=shape, axes=(0, 1))[dy, dx].transpose(2, 0, 1)
        scores = cross / np.sqrt(np.maximum(a * b, 1.))
        # A short step should not look like a different shore, but a nearly
        # identical view centered on the cat is stronger than a distant match.
        return float((scores - .003 * (dx * dx + dy * dy)).max())

    search = [(score(a), a) for a in range(-180, 180, 12)]
    _, center = max(search)
    peak, angle = max(search + [(score(center + i), center + i) for i in (-6, -3, 3, 6)])
    return (angle + 180) % 360 - 180, float(np.clip(peak, 0, 1))


def match_bank(reference_descriptor, rgb):
    """Return the clockwise correction in degrees and terrain match score."""
    return _bank_align(reference_descriptor, bank_signature(rgb))


# Endpoint
import numpy as np
from PIL import Image
from scipy import ndimage


def endpoint_signature(rgb):
    """Small terrain descriptor in screen-height units, excluding player and HUD."""
    h, w = rgb.shape[:2]
    width = round(40 * w / h)
    small = Image.fromarray(rgb).resize((width, 40), Image.Resampling.BOX)
    y, x = np.ogrid[:40, :80]
    offset = (width - 80) // 2
    centered = np.asarray(small, dtype=np.float32)[:, np.clip(x[0] + offset, 0, width - 1)]
    middle = np.abs(x - 39.5) < 13
    mask = ((x + offset > width * .06) & (x + offset < width * .94) &
            (y > np.where(middle, 5, 2)) & (y < np.where(middle, 32, 37)) &
            ((x - 39.5) ** 2 + (y - 19.5) ** 2 > 22))
    r, g, b = ndimage.gaussian_filter(centered, (.65, .65, 0)).transpose(2, 0, 1)
    light = .3 * r + .55 * g + .15 * b
    contrast = light - ndimage.gaussian_filter(light, 2.6)
    signature = np.full((40, 80, 4), -128, dtype=np.int8)
    for i, (feature, floor) in enumerate(zip((light, r - g, b - g, contrast), (9, 10, 10, 4))):
        values = feature[mask]
        values -= np.median(values)
        values /= max(floor, values.std())
        signature[mask, i] = np.rint(40 * np.clip(values, -2.5, 2.5))
    return signature


def endpoint_score(reference_array, current_frame_rgb):
    """Best masked normalized correlation near a shoreline after a short walk."""
    return endpoint_offset(reference_array, current_frame_rgb)[0]


def endpoint_offset(reference_array, current_frame_rgb):
    """Match a path landmark and estimate excess motion in height/40 units."""
    current = endpoint_signature(current_frame_rgb)
    shape = (50, 90)

    def spectra(values):
        valid = values[:, :, 0] > -127
        features = np.where(valid[:, :, None], values, 0).astype(np.float32)
        power = (features * features).sum(axis=2)
        channels = np.dstack((features, power, valid))
        return np.fft.rfft2(channels, s=shape, axes=(0, 1))

    ref = spectra(reference_array)
    dy, dx = np.ogrid[-9:10, -9:10]
    best = (0., 0, 0)
    for angle in (0, -6, 6):
        rotated = current if not angle else ndimage.rotate(
            current, angle, axes=(0, 1), reshape=False, order=0, cval=-128)
        cur = spectra(rotated).conj()
        common = np.dstack(((ref[:, :, :4] * cur[:, :, :4]).sum(axis=2),
                            ref[:, :, 4] * cur[:, :, 5], ref[:, :, 5] * cur[:, :, 4]))
        cross, a, b = np.fft.irfft2(common, s=shape, axes=(0, 1))[dy, dx].transpose(2, 0, 1)
        scores = cross / np.sqrt(np.maximum(a * b, 1.))
        y,x = np.unravel_index(scores.argmax(), scores.shape)
        if scores[y,x] > best[0]:
            best = (min(1., float(scores[y,x])), int(x)-9, int(y)-9)
    return best


# Line Check
import numpy as np
from scipy import ndimage


def offset_line(rgb, marker):
    """Look for a long, narrow fishing line displaced sideways by the cast camera."""
    h, w = rgb.shape[:2]
    x, y = round(marker[0]*w), round(marker[1]*h)
    if not .06 < marker[1] < .43:
        return False
    # Trace the line for one fifth of the screen. A wide highlight or the
    # edge of the pond has at most one dark side and doesn't count.
    dy = np.linspace(.028*h, .227*h, 56).round().astype(int)
    dx = max(2, round(.0035*h))
    left, right = max(x-round(.27*h), 0), min(x+round(.27*h), w)
    red = rgb[y+dy, left:right, 0].astype(np.int16)
    core = red[:, dx:-dx]
    edges = np.maximum(red[:, :-2*dx], red[:, 2*dx:])
    thin = ndimage.maximum_filter1d((core > 119) & (core - edges > 15), 3, axis=1)
    if np.count_nonzero(thin.any(axis=1)) < 43:
        return False
    # Retain only rays that intersect the local rod region near the avatar.
    slopes = np.arange(-1., 1.001, .012)
    slopes = slopes[np.abs(x + (.64*h-y)*slopes - .50*w) < .068*w + .035*h]
    if not slopes.size:
        return False
    offset = np.arange(-round(.035*h), round(.035*h)+1, 2)
    cols = (x-left-dx) + np.rint(slopes[:,None]*dy).astype(int)[:,None,:] + offset[None,:,None]
    hits = thin[np.arange(len(dy)),cols.clip(0,thin.shape[1]-1)]
    local = np.abs(x+offset[None,:]+(.64*h-y)*slopes[:,None] - .50*w) < .068*w
    local &= (x+offset[None,:]-.50*w)*slopes[:,None] < 0
    return bool(np.any(local & (hits.sum(axis=2) >= 44) & (hits[:,:,:16].sum(axis=2) >= 10)
                       & (hits[:,:,-16:].sum(axis=2) >= 10)))


# Merchant
class Merchant:
    """Run one shop action at a time and confirm the result before advancing."""
    LIMIT = 3
    LABEL = {'tab': 'Sell tab', 'add': 'Add all', 'sell': 'Sell batch',
             'take_back': 'Take all back', 'x': 'Close shop'}

    def __init__(self, trip):
        self.trip = trip
        self.run = trip.run
        self.staged = False
        self.tray_id = None
        self.failure = None
        self.batches = 0

    def _park(self):
        # SetCursorPos alone need not move Roblox's rendered cursor. Keep
        # hover effects off Close, the tray and the confirmation text.
        if not self.trip.active():
            return
        if not getattr(self.run, 'sale_recording', None):
            self.run.center_pointer()
            return
        left, top, right, bottom = self.trip.box
        self.run.move((left+right)//2, top + round((bottom-top)*.11))
        if self.trip.active():
            mouse(1,1,0,0,0)
            self.run.stop.wait(.12)

    def _note(self, message, point=None):
        recorder = getattr(self.run, 'sale_recording', None)
        if recorder:
            recorder.note(message, point)

    def _fail(self, message):
        self.failure = message
        self.run.report('Fish stall · ' + message)
        return False

    def _panel(self, predicate, timeout=3):
        def inspect(rgb):
            panel = stall_ui(rgb)
            if panel and panel['selected'] and predicate(panel):
                return panel
            return None
        return self.trip.wait(inspect, timeout)

    @staticmethod
    def _matching_trays(first, second):
        if not first or not second or len(first) != len(second):
            return False
        header, names, *edges = first
        current_header, current_names, *fresh = second
        changed = names ^ current_names
        if edges:
            # Only ignore threshold crossings on pixels that were gray
            # in BOTH frames. Any solid change to a total blocks the click.
            delta = int.from_bytes(header, 'big') ^ int.from_bytes(current_header, 'big')
            if delta & ~(edges[0] & fresh[0]):
                return False
            changed &= ~(edges[1] & fresh[1])
        elif header != current_header:
            return False
        return changed.bit_count() <= 6

    def _same_tray(self, panel):
        return self._matching_trays(self.tray_id, panel.get('tray_id'))

    def _click(self, panel, control):
        point = panel.get(control)
        if not point or not self.trip.active():
            return False
        # Keep the cursor beyond the label used for the post-hover check.
        scale = panel['scale']
        offsets = {'tab': 68, 'add': 61, 'take_back': 74, 'sell': 0, 'x': 30}
        if panel.get('add_label') == 'Select all':
            offsets['add'] = 73
        target = point[0] + round(offsets[control] * scale), point[1]

        def still_valid(rgb):
            current = stall_ui(rgb)
            if not current or not current.get(control):
                return False
            tolerance = max(3, round(8 * scale)) if control == 'add' else 3
            if control == 'sell' and current.get('sell_bounds'):
                (left, top), (right, bottom) = current['sell_bounds']
                # A hover can expand the button. The intended click must
                # still be in the clear area beyond the verified offer.
                if not (left + .81*(right-left) < target[0] < right - .05*(right-left)
                        and top + .2*(bottom-top) < target[1] < bottom - .2*(bottom-top)):
                    return False
            elif max(abs(a - b) for a, b in zip(current[control], point)) > tolerance:
                return False
            if control == 'sell':
                return (current['selected'] and current['batch'] and current['ready']
                        and self._same_tray(current)
                        and _terms_match(panel.get('terms'), current.get('terms')))
            if control == 'add':
                return (current['selected'] and current['stock'] and self._clear(current)
                        and panel.get('add_label') == current.get('add_label'))
            if control == 'take_back':
                return current['selected'] and current['batch'] and (
                    self.tray_id is None or self._same_tray(current))
            if control == 'x':
                return self._clear(current)
            return not current['selected']

        sent = self.trip.click_point(target, still_valid)
        label = panel.get('add_label', 'Add all') if control == 'add' else self.LABEL[control]
        self._note(('Clicked ' if sent else 'Skipped ') + label, target)
        if self.trip.active():
            self._park()
        return sent

    @staticmethod
    def _clear(panel):
        return not panel['batch'] and not panel['ready'] and not panel['take_back']

    def _open(self):
        for attempt in range(1, self.LIMIT+1):
            if not self.trip.active():
                break
            frame = self.run.capture()
            panel = stall_ui(frame)
            if panel:
                return panel
            point = shop_prompt_point(frame)
            if not point:
                return self.trip.wait(stall_ui, 3)
            self.run.report(f'Fish stall · Opening shop ({attempt}/{self.LIMIT})')

            def same_prompt(rgb):
                fresh = shop_prompt_point(rgb)
                return fresh and max(abs(a-b) for a, b in zip(fresh, point)) <= 3

            if self.trip.click_point(point, same_prompt):
                self._note('Clicked Shop / Sell prompt', point)
                panel = self.trip.wait(stall_ui, 1.35)
                if panel:
                    return panel
            # A late opening panel, vanished prompt, or lost focus must
            # never send E to another control.
            if not self.trip.active():
                break
            frame = self.run.capture()
            panel = stall_ui(frame)
            if panel:
                return panel
            if not same_prompt(frame):
                return self.trip.wait(stall_ui, 2.5)
            self.trip.step('e', .11, False)
            self._note('Pressed E fallback')
            panel = self.trip.wait(stall_ui, 2.5)
            if panel:
                return panel
        return None

    def _select(self, panel):
        for attempt in range(1, self.LIMIT+1):
            if not panel or panel['selected'] or not self.trip.active():
                break
            self.run.report(f'Fish stall · Sell tab ({attempt}/3)')
            self._click(panel, 'tab')
            if self._panel(lambda ui: True, 1.6):
                break
            panel = self.trip.wait(stall_ui, 1)
        # Do not take over a tray left behind by a person or a previous session.
        return self._panel(self._clear, 2.5)

    def _stage(self, panel):
        for attempt in range(1, self.LIMIT+1):
            if not panel or not self.trip.active():
                return None
            if not panel['batch']:
                if not panel['stock']:
                    return None
                label = panel.get('add_label', 'Add all')
                self.run.report(f'Fish stall · {label} ({attempt}/3)')
                self.run.stop.wait(.18)
                if self._click(panel, 'add'):
                    self.staged = True
            staged = self._panel(lambda ui: ui['batch'], 1.65 if attempt < self.LIMIT else 4)
            if staged:
                if not self.staged:
                    return None
                self.run.report('Fish stall · Comparing tray and Sell button totals')
                # Cards can arrive before the selling price and button.
                self.tray_id = staged.get('tray_id') if staged['ready'] else None
                ready = self._panel(lambda ui: ui['batch'] and ui['ready']
                                    and ui.get('terms') and ui.get('tray_id'), 4)
                if ready and self.tray_id and not self._same_tray(ready):
                    return None
                return ready
            panel = self._panel(lambda ui: True, 1)
        return None

    def _confirm(self, terms, point):
        """Wait for the tray to clear. Never go back to Sell batch after this dialog."""
        confirmed = False
        for attempt in range(1, self.LIMIT+1):
            if not self.trip.active():
                return None
            self.run.report(f'Fish stall · Confirm sale ({attempt}/3)')
            sent = self.trip.click_point(point, lambda rgb: sale_confirmation(rgb, terms, point) == point)
            confirmed = confirmed or sent
            self._note('Clicked confirmation' if sent else 'Skipped confirmation', point)
            if self.trip.active():
                self._park()
            clear = self._panel(self._clear, 2 if attempt < self.LIMIT else 5)
            if clear:
                if not confirmed:
                    return None
                self.run.stop.wait(.3)
                return self._panel(self._clear, 1.5)
            if not self.trip.active() or not self.trip.wait(
                    lambda rgb: sale_confirmation(rgb, terms, point), .8):
                break
        return None

    def _sell(self, panel):
        self.tray_id = panel.get('tray_id')
        terms = panel.get('terms')
        if not self.tray_id or not terms:
            return None
        sent = False
        for attempt in range(1, self.LIMIT+1):
            if not self.trip.active():
                return None
            # Sample again after the price and the button have had time to settle.
            self.run.stop.wait(.25)
            current = self._panel(lambda ui: True, 1.4)
            if not current:
                return None
            if self._clear(current):
                if not sent:
                    return None
                self.run.stop.wait(.2)
                return self._panel(self._clear, 1)
            if (not current['ready'] or not self._same_tray(current)
                    or not _terms_match(terms, current.get('terms'))):
                self._note('Tray changed or disabled. No further Sell clicks.')
                return None
            self.run.report(f'Fish stall · Sell batch ({attempt}/3)')
            sent = self._click(panel, 'sell') or sent
            # A disabled or replaced tray is never permission to click again.
            # Verify the same tray and price again after each response window.
            changed = False

            def observe(ui):
                nonlocal changed
                if self._clear(ui):
                    return True
                if (not self._same_tray(ui) or not ui['ready']
                        or not _terms_match(terms, ui.get('terms'))):
                    changed = True
                return False

            clear = self._panel(observe, 1.65 if attempt < self.LIMIT else 5)
            if not clear and sent and self.trip.active():
                confirm = sale_confirmation(self.run.capture(), terms)
                if confirm:
                    return self._confirm(terms, confirm)
            if changed and not clear:
                clear = self._panel(self._clear, 3)
            if clear:
                if not sent:
                    return None
                self.run.stop.wait(.22)
                return self._panel(self._clear, 1.5)
            if changed:
                return None
        return None

    def _restore(self):
        for _ in range(self.LIMIT):
            if not self.trip.active():
                break
            self._park()
            panel = self._panel(lambda ui: ui['take_back'] or self._clear(ui), 1.2)
            if not panel:
                continue
            if self._clear(panel):
                return True
            if self.tray_id is not None and not self._same_tray(panel):
                return False
            if self._click(panel, 'take_back') and self._panel(self._clear, 2):
                self.run.report('Fish stall · Returned unsold tray')
                return True
        return False

    def _close(self):
        def closed(rgb):
            return has_shop_prompt(rgb) and not stall_ui(rgb)

        for _ in range(self.LIMIT):
            if not self.trip.active():
                return False
            self._park()
            frame = self.run.capture()
            if closed(frame):
                return True
            panel = stall_ui(frame)
            if panel and self._clear(panel):
                self._click(panel, 'x')
            if self.trip.wait(closed, 1.5):
                return True
        # The Sold toast can cover Shop / Sell for several seconds. Give
        # it time to fade, without sending another click or accepting the
        # hotbar alone as proof that the shop closed.
        if self.batches and self.trip.active():
            return bool(self.trip.wait(closed, 3))
        return False

    def _batches(self, dry_run):
        self._park()
        panel = self._open()
        if not panel:
            return self._fail('Could not recognize the open shop')
        self.run.report('Fish stall · Shop verified')
        panel = self._select(panel)
        self.batches = 0
        previous = None
        while panel and self.trip.active():
            if not panel['stock']:
                # A redraw between batches can briefly hide all item cards.
                self.run.stop.wait(.7)
                panel = self._panel(self._clear, 2)
                if not panel:
                    break
                if not panel['stock']:
                    if panel.get('add'):
                        return self._fail('Could not verify empty inventory')
                    self.run.report('Fish stall · No eligible fish left to sell')
                    return True
            self.tray_id = None
            panel = self._stage(panel)
            if not panel:
                return self._fail('Could not verify selection and Sell button totals')
            if self._matching_trays(previous, panel['tray_id']):
                self.tray_id = previous
                return self._fail('Same batch reappeared · Check the inventory')
            previous = panel['tray_id']
            if dry_run:
                self.run.report('Fish stall · Returning preview fish')
                return True
            panel = self._sell(panel)
            if not panel:
                return self._fail('Sale not confirmed · Check the tray')
            self.staged = False
            self.tray_id = None
            self.batches += 1
            self.run.report(f'Fish stall · Batch {self.batches} cleared')
        return self._fail('Sell tab or empty tray not confirmed')

    def trade(self, dry_run=True):
        """Only an explicit False enables selling. Verify return to gameplay."""
        if not self.trip.active() or not has_shop_prompt(self.run.capture()):
            return self._fail('Shop prompt disappeared')
        completed = False
        try:
            completed = self._batches(dry_run is not False)
        except (OSError, RuntimeError):
            self._fail('Lost the shop view')
        finally:
            try:
                restored = not self.staged or self._restore()
            except (OSError, RuntimeError):
                restored = False
            try:
                closed = restored and self._close()
            except (OSError, RuntimeError):
                closed = False
            if restored:
                self.staged = False
        if not restored:
            return self._fail('Check unsold tray before restarting')
        if not closed and not self.failure:
            return self._fail('Could not confirm the shop closed')
        return completed and restored and closed


# Travel
"""Vision-based trips to a nearby fish stall. Never changes the game client."""
import time
import numpy as np
from PIL import Image
from scipy import ndimage


class Trip:
    # The game uses camera-relative WASD and left/right arrow camera turns.
    KEYS = {'w': (0x57, 0x11), 'a': (0x41, 0x1e), 's': (0x53, 0x1f),
            'd': (0x44, 0x20), 'e': (0x45, 0x12), 't': (0x54, 0x14),
            'left': (0x25, 0x4b), 'right': (0x27, 0x4d)}
    REVERSE = {'w':'s', 's':'w', 'a':'d', 'd':'a', 'left':'right', 'right':'left'}

    def __init__(self, run):
        self.run = run
        self.actions = []
        self.traveled = False
        self.box = bounds(run.hwnd)

    def active(self):
        return self.run.active() and self.box == bounds(self.run.hwnd)

    def click_point(self, point, verify):
        if not point or not self.active():
            return False
        x,y = self.box[0]+point[0], self.box[1]+point[1]
        if not (self.box[0] <= x < self.box[2] and self.box[1] <= y < self.box[3]):
            return False
        recording = getattr(self.run, 'sale_recording', None)
        self.run.move(x,y)
        if self.active():
            mouse(1,1,0,0,0)
            self.run.stop.wait(.26 if recording else .12)
        if not self.active():
            return False
        hovered = self.run.capture()
        valid = verify(hovered)
        # Let hover animation settle without sending an unverified click.
        if not valid and self.active() and not self.run.stop.wait(.19) and self.active():
            hovered = self.run.capture()
            valid = verify(hovered)
        if not self.active():
            return False
        if recording and recording.in_shop:
            recording.observe(hovered, force=True)
        if not valid or not self.active():
            return False
        pos = wt.POINT()
        if not get_cursor(ct.byref(pos)) or max(abs(pos.x-x),abs(pos.y-y)) > 5:
            return False
        if recording and recording.in_shop:
            recording.note('Mouse down', point)
        self.run.click(.074)
        self.run.stop.wait(.34)
        return True

    def wait(self, detector, timeout=3):
        end = time.monotonic()+timeout
        while self.active() and time.monotonic()<end:
            result = detector(self.run.capture())
            if result:
                return result
            self.run.stop.wait(.085)
        return None

    def open_map(self):
        if not self.active():
            return None
        # The middle of the two-column layout is on the Marsh icon. The
        # cursor highlight there can obscure the current location.
        l, t, right, bottom = self.box
        self.run.move((l + right)//2, t + round((bottom-t)*.125))
        if not self.active():
            return None
        mouse(1, 1, 0, 0, 0)
        self.run.stop.wait(.15)
        if not self.active():
            return None
        frame = self.run.capture()
        menu = travel_ui(frame)
        if not menu and rod_slot(frame) is not None:
            self.step('t',.08,False)
            self.run.stop.wait(.42)
        return self.stable_map()

    def stable_map(self, place=None):
        # The menu scales up, overshoots, then settles. A recognizable row
        # can move by a full button height before the pointer reaches it.
        previous = None
        since = 0
        def settled(frame):
            nonlocal previous, since
            ui = travel_ui(frame)
            if not ui or (place and place not in ui['places']):
                previous = None
                return None
            now = time.monotonic()
            if previous != ui:
                previous, since = ui, now
            return ui if now-since >= .16 else None
        return self.wait(settled, 3)

    def go(self, place, menu=None):
        menu = menu or self.open_map()
        if not menu or place not in menu['places'] or menu['current'] == place:
            return False
        source = menu['current']

        def verified(rgb):
            ui = travel_ui(rgb)
            p = ui and ui['places'].get(place)
            return (p and ui['current'] == source
                    and max(abs(x-y) for x,y in zip(p, menu['places'][place])) <= 3)
        self.run.report('Travel · Go to ' + place.title())
        if not self.click_point(menu['places'][place],verified):
            # No input was sent. Move clear and reacquire once.
            if not self.active():
                return False
            self.run.center_pointer()
            menu = self.stable_map(place)
            if (not menu or menu['current'] != source
                    or not self.click_point(menu['places'][place], verified)):
                return False
        self.traveled = True
        self.run.stop.wait(1.9)
        if not self.wait(lambda rgb: rod_slot(rgb) is not None,5):
            return False
        self.run.center_pointer()
        return True

    def step(self, key, seconds, record=True):
        if not self.active():
            return
        if key in ('pan','tilt'):
            self.run.center_pointer()
            if not self.active():
                return
            mouse(1,1,0,0,0)
            self.run.stop.wait(.1)
            if not self.active():return
            mouse(8,0,0,0,0)
            moved=0
            try:
                self.run.stop.wait(.16)
                for i in range(abs(int(seconds))):
                    if not self.active():
                        break
                    dx=16 if seconds > 0 else -16
                    mouse(1,dx if key=='pan' else 0,dx if key=='tilt' else 0,0,0)
                    moved += 1 if seconds > 0 else -1
                    self.run.stop.wait(.021)
            finally:
                mouse(16,0,0,0,0)
            if record:
                self.actions.append((key,-moved))
        elif key == 'zoom':
            self.run.center_pointer()
            for _ in range(abs(int(seconds))):
                if not self.active():
                    return
                mouse(0x800, 0, 0, 120 if seconds>0 else -120, 0)
                if record:
                    self.actions.append((key, -1 if seconds>0 else 1))
                self.run.stop.wait(.05)
        elif len(key) == 2 and all(ch in 'wasd' for ch in key):
            vk, code = self.KEYS[key[0]]
            keyboard(vk,code,0,0)
            try:
                self.run.key(*self.KEYS[key[1]], seconds)
            finally:
                keyboard(vk,code,2,0)
            if record:
                self.actions.append((''.join(self.REVERSE[ch] for ch in key),seconds))
        else:
            self.run.key(*self.KEYS[key], seconds)
            if key in self.REVERSE and record:
                self.actions.append((self.REVERSE[key], seconds))
        self.run.stop.wait(.33 if key in ('zoom', 'tilt','pan', 'left', 'right') else .18)

    def back_to_game(self):
        if not self.active():
            return False
        self.run.center_pointer()
        frame = self.run.capture()
        if travel_ui(frame):
            self.step('t', .085, False)
        return bool(self.wait(lambda rgb: rod_slot(rgb) is not None and not travel_ui(rgb), 2.2))

    def reset_route(self):
        """Read each landing from Travel. Never start walking on a stale Go click."""
        run = self.run
        menu = self.open_map()
        if not menu or not self.active():
            return False
        if run.biome == 'Current spot':
            if (menu['current'], False) not in ROUTES:
                return False
            run.select_shore(menu['current'], run.ocean_side)
        place = run.biome
        via = 'The marsh' if place == 'Town' else 'Town'
        # Focus may have changed immediately after sending the return click.
        if not (run.returning and menu['current'] == place):
            if menu['current'] != via:
                if menu['current'] != place and place not in menu['places']:
                    run.report('Travel unavailable · ' + place)
                    return False
                if via not in menu['places'] or not self.go(via, menu) or not self.active():
                    return False
                run.report('Checking ' + via + ' · Waiting for Travel')
                if run.stop.wait(4) or not self.active():
                    return False
                menu = self.open_map()
            if not menu or menu['current'] != via or not self.active():
                return False
            if place not in menu['places']:
                menu = self.stable_map(place)
            if not menu or menu['current'] != via or not self.active():
                return False
            run.returning = True
            if not self.go(place, menu) or not self.active() or run.stop.wait(.75):
                return False
            menu = self.open_map()
        if not menu or menu['current'] != place or not self.active():
            return False
        run.report('Return verified · ' + place.title() + (' bay' if run.ocean_side or run.bay else ''))
        return self.back_to_game()

    def jump(self, place, menu=None):
        """One trip. If Go is disabled here, a single detour resets the spawn."""
        menu = menu or self.open_map()
        if not menu:
            return False
        if menu['current'] == place:
            via = next((p for p in ('Town','The marsh','Creek woods','The beach','Crystal cave','Ice lake')
                        if p != place and p in menu['places']), None)
            if not via or not self.go(via, menu):
                return False
            self.run.report('Waiting for Travel cooldown')
            if self.run.stop.wait(4) or not self.active():
                return False
            menu = self.open_map()
            if not menu or menu['current'] != via:
                return False
        if menu and menu['current'] != place and place not in menu['places']:
            # Read a temporarily disabled Go button again without leaving
            # the map or selecting another destination.
            source = menu['current']
            menu = self.stable_map(place)
            if not menu or menu['current'] != source:
                return False
        if not menu or place not in menu['places'] or not self.go(place,menu):
            return False
        if self.run.stop.wait(.72) or not self.active():
            return False
        landed = self.open_map()
        return bool(landed and landed['current'] == place and self.back_to_game())

    @staticmethod
    def spawn_heading(place, frame):
        data = shore_data()
        angle, score = heading(data['heading_'+place], frame)
        if score < .75:
            other, quality = heading(data['second_'+place], frame)
            if quality > score:
                return other, quality
        return angle, score

    def locate(self, place, label=None, *, seeking_seller=False, after_jump=False, ocean=False):
        """Identify a spawn or the chosen bank, correcting camera yaw in place."""
        data = shore_data()
        self.run.report('Checking landmarks · ' + place)
        self.verified_landmark = False
        if ocean and self.active():
            # A return trip may have just aligned this landing. Recheck it
            # before repeating the zoom and tilt sequence.
            frame = self._shore_view()
            if frame is not None:
                angle, score = self.spawn_heading(place, frame)
                if score >= .60 and abs(angle-OCEAN_HEADINGS[place]) <= 1.65:
                    self.verified_landmark = True
                    return 'spawn'
        if label and self.active():
            # Check the actual casting view before changing pitch or zoom.
            frame = self.run.capture()
            score, dx, dy = endpoint_offset(data['ready_'+label],frame)
            threshold = .67 if label == 'creeklocal' else .79
            if (score >= threshold and max(abs(dx),abs(dy)) <= 3 and rod_slot(frame) is not None
                    and (label != 'marshlocal2' or score >= endpoint_score(data[label], frame))):
                return 'ready'
        if seeking_seller and after_jump and place in ('Creek woods', 'The marsh'):
            # Hazel and Tansy can be seen from directly above spawn. Set
            # pitch before zooming out so trees don't push the camera in.
            self.run.report(f'Looking straight down for {SELLERS[place]}')
            self.step('tilt', 44, False)
            if not self.active():
                return None
            self.step('zoom', -26, False)
        else:
            self.step('zoom', -14, False)
            self.step('tilt', 22, False)
            # A portal or tree may push the camera against the avatar until
            # the view is overhead. Restore its distance after changing pitch.
            self.step('zoom', -12, False)
        rate, previous, scans = self.run.pan_rate, None, 0
        best_turn, stalled = 181, 0
        town_search = seeking_seller and place == 'Town'
        checked_town_view = after_jump
        # A verified approach in this run can supply one camera correction
        # on a later landing. Never reuse a marker or a movement command.
        remembered = (self.run.stall_views.get(place)
                      if seeking_seller and after_jump and not town_search else None)
        for _ in range(10):
            if not self.active():
                return None
            frame = self.run.capture()
            # At a Town landing a distant name must not bypass the walk
            # out of the square. A real interaction banner always wins.
            if seeking_seller:
                sighting = seller_sighting(place, frame)
                if sighting == 'prompt' or (sighting and not (town_search and after_jump)):
                    return 'seller'
            if rod_slot(frame) is None:
                return None
            if remembered is not None:
                turn, confidence = heading(remembered, frame)
                remembered = None
                if confidence >= .75 and 6 < abs(turn) <= 90:
                    self.run.report('Checking the last approach to ' + SELLERS[place])
                    self.step('pan', max(-32, min(32, round(-turn/rate))), False)
                    continue
            angle, score = self.spawn_heading(place, frame)
            if ocean:
                # Turn straight toward the first leg instead of rotating
                # to the local pond heading and undoing that turn.
                angle = (angle - OCEAN_HEADINGS[place] + 180) % 360 - 180
            # Downsampling the Town pavement at different resolutions can
            # change the landmark score. Accept a second reading only at
            # the usual confidence and with the same camera direction.
            if town_search and .55 <= score < .60 and abs(angle) < 3 and frame.shape[0] < 1080:
                height, width = frame.shape[:2]
                view = Image.fromarray(frame).resize((round(width*1080/height), 1080),
                                                     Image.Resampling.BILINEAR)
                turn, quality = self.spawn_heading(place, np.asarray(view))
                if quality >= .60 and abs(turn-angle) <= 1:
                    angle, score = turn, quality
            kind = 'spawn'
            if label and score < .60:
                if label == 'beachbay':
                    # At the bay, use the camera facing the open water as
                    # the reference. Several beach edges look alike sideways.
                    turn, confidence = heading(data['bay_heading'],frame)
                    if confidence < .60:
                        turn, confidence = match_bank(data['bay_facing'],frame)
                        if confidence < .72:
                            confidence = 0.
                else:
                    turn, confidence = match_bank(data['bank_'+label], frame)
                if confidence >= .60:
                    kind, angle, score = 'bank', turn, confidence
                elif self.run.route_phase and self.run.route_phase[0] == label:
                    # A focus interruption between legs can leave the cat at
                    # a waypoint. Only resume if that landmark is still here.
                    index = self.run.route_phase[1]
                    marks = CHECKPOINTS.get(label, ())
                    if 0 < index <= len(marks) and marks[index-1]:
                        landmark = marks[index-1]
                        rating, dx, dy = endpoint_offset(data[landmark],frame)
                        if rating >= .73 and max(abs(dx),abs(dy)) <= 4:
                            self.adjust_walk(landmark,frame)
                            return 'checkpoint'
            if score >= .60:
                self.verified_landmark = True
                # The fountain view in Town already faces along the square.
                # A small yaw difference is corrected by tracking the stall.
                if town_search and abs(angle) <= 9:
                    return 'spawn'
            if town_search and not checked_town_view and .55 <= score < .60 and abs(angle) < 3:
                # Only try a lower angle when we are already in Town and
                # cannot confirm spawn. Restore and recheck before walking.
                checked_town_view = True
                self.run.report('Town · Checking for Biscuit below the coin sign')
                for _ in range(2):
                    self.step('tilt', -18, False)
                    if not self.active():
                        return None
                    view = self.run.capture()
                    if seller_sighting(place, view):
                        return 'seller'
                    if rod_slot(view) is None:
                        return None
                self.step('tilt', 36, False)
                previous = None
                continue
            if score < .55 or (score < .60 and abs(angle) < 3):
                if scans >= 3:
                    return None
                if town_search and checked_town_view and score >= .55:
                    # Already facing forward. Let the view settle instead
                    # of turning away while a player crosses the square.
                    self.run.stop.wait(.18)
                else:
                    if scans == 2:
                        self.step('pan', 25, False)
                    else:
                        self.step('tilt', 22, False)
                    self.step('zoom', -10, False)
                scans += 1
                previous = None
                continue
            if seeking_seller:
                # Do not keep spinning on a static or oscillating heading.
                stalled = stalled + 1 if abs(angle) >= best_turn else 0
                if stalled >= 2:
                    return None
                best_turn = min(best_turn, abs(angle))
            if previous:
                old, count = previous
                delta = ((angle-old+180)%360-180) / count
                if abs(count) >= 8 and .5 < delta < 5:
                    rate = delta
                    if score >= .70 and .75 <= delta <= 3:
                        self.run.pan_rate = delta
            self.pan_rate = rate
            if abs(angle) <= (6 if kind == 'bank' else 1.65) and score >= .60:
                return kind
            count = max(-32,min(32,round(-angle/rate)))
            if not count:
                return kind if score >= .60 and abs(angle) <= 2.5 else None
            previous = (angle, count)
            self.step('pan', count, False)
        return None

    def spawn(self, place, *, ranked=False):
        """Verify a fresh landing, or the local spawn if no detour is open."""
        menu = self.open_map()
        if not menu or not menu['current'] or not self.active():
            return False
        if ranked:
            if menu['current'] != seller_area(place):
                return False
            place = best_return(menu)
            if not place:
                return False
            shore = RANKED_SHORES[place]
            self.run.report('Best unlocked spot · ' + place.title() + ' ' + shore)
        if menu['current'] == place and not menu['places']:
            if not self.back_to_game():
                return False
        elif not self.jump(place, menu):
            return False
        if not self.active():
            return False
        use_bay = RANKED_SHORES[place] == 'bay' if ranked else self.run.ocean_side
        ocean = place in OCEAN_HEADINGS and use_bay
        here = self.locate(place, ocean=True) if ocean else self.locate(place)
        if here != 'spawn' or not self.active():
            return False
        if ranked:
            self.run.select_shore(place, use_bay)
        return True

    def adjust_walk(self, landmark, frame):
        """Trim drift between legs, using a measured displacement only."""
        score, dx, dy = endpoint_offset(shore_data()[landmark], frame)
        if landmark == 'fix22':
            # The railing can stop a horizontal approach just outside the
            # ramp. Move off the post before starting the diagonal crossing.
            entry, ex, ey = endpoint_offset(shore_data()['creek_entrance'], frame)
            if entry >= .62 and abs(ex) <= 3 and abs(ey) <= 2 and dx >= 3:
                self.run.report('Clearing the Creek bridge railing')
                self.step('s', .14, False)
                self.step('a', .70, False)
            elif score >= .48 and 3 <= dx <= 8 and abs(dy) <= 2:
                self.run.report('Lining up on the Creek bridge')
                self.step('a', min(.64, dx / 11), False)
            return
        if score < .67 or max(abs(dx),abs(dy)) > 7:
            return
        for offset, minus, plus in ((dx,'a','d'),(dy,'w','s')):
            if abs(offset) >= 3:
                self.step(minus if offset > 0 else plus, min(.35,abs(offset)/12), False)

    def follow_path(self, place, bay, steps, label, start=0):
        self.run.report('Walking to ' + ('the bay' if bay else POOLS[place]))
        checkpoints = CHECKPOINTS.get(label, ())
        for index,(key,length) in enumerate(steps[start:], start):
            if not self.active() or rod_slot(self.run.capture()) is None:
                return False
            self.step(key, length, False)
            if not self.active():
                return False
            self.run.route_phase = (label,index+1)
            if index < len(checkpoints) and checkpoints[index]:
                self.adjust_walk(checkpoints[index], self.run.capture())
        self.run.stop.wait(.48)
        if not self.active():
            return False
        frame = self.run.capture()
        if rod_slot(frame) is None:
            return False
        data = shore_data()
        score, dx, dy = endpoint_offset(data[label], frame)
        turn, quality = match_bank(data['bank_'+label], frame)
        if label == 'beachlocal':
            # The cliff casts a large shadow across the beach in the evening.
            # Require both a nearby landmark and the correct facing.
            shadow, sx, sy = endpoint_offset(data['beach_shadow'], frame)
            if (shadow >= .59 and max(abs(sx),abs(sy)) <= 3
                    and quality >= .48 and abs(turn) <= 9):
                return True
        if score >= .70 and max(abs(dx),abs(dy)) <= 5:
            return True
        if quality >= .60 and abs(turn) <= 9:
            return True
        if score >= .67 and max(abs(dx),abs(dy)) <= 7:
            self.adjust_walk(label,frame)
            if self.active() and endpoint_score(data[label], self.run.capture()) >= .70:
                return True
        self.run.report('Checking the shoreline · Position uncertain')
        return False

    def _shore_view(self):
        if self.active():
            frame = self.run.capture()
            if self.active() and rod_slot(frame) is not None:
                return frame
        return None

    def _shore_step(self, key, duration):
        if self.active():
            self.step(key, duration, False)
        return self._shore_view()

    def _line_up(self, frame, measure, *, along=False):
        """Correct measured drift and require a new reading before moving on."""
        previous = None
        for attempt in range(3):
            offset = measure(frame) if frame is not None else None
            if offset is None:
                return None
            if abs(offset) <= 9:
                return frame
            if attempt == 2 or (previous is not None and abs(offset) >= previous):
                return None
            previous = abs(offset)
            if along:
                key = 'w' if offset < 0 else 's'
            else:
                key = 'd' if offset > 0 else 'a'
            frame = self._shore_step(key, abs(offset)/76)
        return None

    def _town_path(self):
        self.run.report('Town · Crossing the square to the hedges')
        frame = self._line_up(self._shore_step('w', 3.15), town_path_offset)
        if frame is None:
            return None
        self.run.report('Town · Following the path to the ocean dock')
        frame = self._shore_step('w', 2.2)
        if frame is None:
            return None
        entry, edge = town_dock(frame)
        if entry is None and edge is None:
            # A slower walk may still be between the hedges.
            offset = town_path_offset(frame)
            if offset is None or abs(offset) > 10:
                return None
            frame = self._shore_step('w', .5)
            if frame is None:
                return None
            entry, edge = town_dock(frame)
        if edge is not None:
            return frame
        if entry is None:
            return None
        # Approach partway across the deck before measuring its outer edge.
        return self._shore_step('w', min(2., (200-entry)/76))

    def _fork_path(self, place):
        """Follow the main road, turn right at the branch, then check the pier."""
        marsh = place == 'The marsh'
        self.run.report(place.title() + ' · Looking for the right turn')
        frame = self._shore_step('w', 3.55 if marsh else 5.25)
        frame = self._line_up(frame, lambda f: ocean_trail(f, place, junction=True), along=True)
        if frame is None:
            return None

        self.run.report(place.title() + ' · Lining up with the dock path')
        before = compass_signature(frame)
        # Creek's branch bends slightly away from a square turn.
        desired = 90 if marsh else 86
        remaining = desired
        for _ in range(3):
            count = round(remaining / self.pan_rate)
            frame = self._shore_step('pan', max(-60, min(60, count)))
            if frame is None:
                return None
            turn, score = heading(before, frame)
            if score < .60 or not 20 <= turn <= 150:
                return None
            remaining = desired - turn
            if abs(remaining) <= 5:
                break
        else:
            return None
        frame = self._line_up(frame, lambda f: ocean_trail(f, place))
        if frame is None:
            return None

        self.run.report(place.title() + ' · Checking the approach to the pier')
        frame = self._shore_step('w', 2.45 if marsh else 2.2)
        frame = self._line_up(frame, lambda f: ocean_trail(f, place, bridge=True))
        if frame is None:
            return None
        return self._shore_step('w', 1.42 if marsh else 1.22)

    def _ocean_route(self, place, here):
        frame = self._shore_view()
        if here == 'spawn':
            self.run.report(place.title() + ' · Lining up with the ocean path')
            # Align to the heading measured at the start of each overhead walk.
            self.pan_rate = getattr(self, 'pan_rate', self.run.pan_rate)
            for _ in range(4):
                if frame is None:
                    return None
                angle, score = self.spawn_heading(place, frame)
                if score < .60 or abs(angle) > 65:
                    return None
                error = OCEAN_HEADINGS[place] - angle
                if abs(error) <= 1.8:
                    break
                count = max(-32, min(32, round(error / self.pan_rate)))
                frame = self._shore_step('pan', count)
            else:
                return None
            frame = self._town_path() if place == 'Town' else self._fork_path(place)
        elif here != 'bank':
            return None

        previous = 0
        for attempt in range(3):
            if frame is None:
                return None
            edge = ocean_edge(frame, place)
            if edge is None or edge <= previous:
                return None
            if edge >= 103:
                target = water_target(frame, ocean=True, heat=place == 'The marsh')
                if (target and .38 <= target[0] <= .62 and .16 <= target[1] <= .31
                        and self.active()):
                    self.run.center_pointer()
                    self.run.report(place.title() + ' · Ocean dock verified · Ready to cast')
                    return target
                return None
            if attempt == 2:
                return None
            previous = edge
            frame = self._shore_step('w', (111-edge)/76)
        return None

    def navigate(self, place, bay):
        run = self.run
        ocean = place in OCEAN_HEADINGS and run.ocean_side
        bay = bool(bay and place == 'The beach')
        if not ocean:
            steps, label, aim = ROUTES[(place, bay)]

        def locate_shore():
            if not ocean:
                return self.locate(place, label)
            if self.active():
                frame = run.capture()
                if rod_slot(frame) is not None and ocean_edge(frame, place) is not None:
                    return 'bank'
            return self.locate(place, ocean=True)

        here = None
        if not run.travel_started:
            menu = self.open_map()
            if not menu:
                self.back_to_game()
                return None
            if menu['current'] == place:
                if not self.back_to_game():
                    return None
                here = locate_shore()
                if not here and getattr(self,'verified_landmark',False):
                    run.travel_started = True
                    return None
                menu = None
            if not here and not self.jump(place, menu):
                self.back_to_game()
                return None
            run.travel_started = True
        elif not self.back_to_game():
            return None
        if not here:
            here = locate_shore()
        if not here:
            return None
        if ocean:
            target = self._ocean_route(place, here)
            if target is None and self.active():
                run.report(place.title() + ' · Could not verify the ocean route')
            return target
        if here not in ('bank','ready'):
            start = run.route_phase[1] if here == 'checkpoint' else 0
            if not self.follow_path(place,bay,steps,label,start):
                return None
        if not self.active():
            return None
        run.route_phase = (label,len(steps))
        run.report('Found ' + ('the bay' if bay else POOLS[place]))
        frame = run.capture()
        if ((label == 'creeklocal' and here != 'ready') or
                (label == 'beachbay' and here not in ('bank','ready'))):
            degrees = -100 if label == 'creeklocal' else 134
            remaining = round(degrees / getattr(self, 'pan_rate', 1.615))
            while remaining and self.active():
                chunk = max(-32, min(32, remaining))
                self.step('pan', chunk, False)
                remaining -= chunk
        if here != 'ready' and label in ('creeklocal','beachlocal','marshlocal2','beachbay'):
            self.step('tilt', -17, False)
        if not self.active():
            return None
        if label == 'creeklocal' and here != 'ready':
            score, dx, dy = endpoint_offset(shore_data()['ready_'+label], run.capture())
            if score < .48 or max(abs(dx), abs(dy)) > 6:
                run.report('Checking Creek · Casting view uncertain')
                return None
        return self._shore_aim(frame, aim)

    def _shore_aim(self, frame, aim):
        self.run.center_pointer()
        h, w = frame.shape[:2]
        x, y = aim
        # Preserve the cast direction when the viewport aspect ratio changes.
        dx = (x-.5)*1920/1009*h/w
        scale = min(1, .365/max(.001, abs(dx)))
        return (.5+dx*scale, .5+(y-.5)*scale)


    def _walk_to_quartz(self):
        """From the pond-aligned spawn, the long stall path goes right."""
        self.run.report('Crystal Cave · Walking to Quartz · Watching for Shop / Sell')
        fork_time = ROUTES['Crystal cave', False][0][0][1]
        fork = previous = None
        passed = 0.
        started = moved = time.monotonic()
        if not self.active():
            return False
        keyboard(*self.KEYS['d'], 0, 0)
        try:
            while self.active() and not self.run.stop.wait(.055):
                frame = self._shore_view()
                if frame is None:
                    return False
                elapsed = time.monotonic() - started
                if has_shop_prompt(frame):
                    if fork is not None and elapsed > passed + .5:
                        self.cave_walk = fork, elapsed-passed
                    return True
                if elapsed >= 8:
                    break
                # Save the junction on this pass only. A slow capture must
                # not turn a late frame into a different return landmark.
                floor = cave_floor(frame)
                if fork is None and fork_time <= elapsed < fork_time+.25:
                    fork, passed = floor, elapsed
                if previous is None or cave_offset(previous, floor) not in (-1, 0, 1):
                    previous, moved = floor, time.monotonic()
                elif time.monotonic()-moved > .9:
                    break
        finally:
            keyboard(*self.KEYS['d'], 2, 0)
        if self.active() and self.wait(has_shop_prompt, .45):
            return True
        self.search_exhausted = self.active()
        return False

    def cave_pond(self):
        """Retrace the observed approach, then check the stairs and glowing pond."""
        reference, duration = self.cave_walk
        self.cave_walk = None
        self.run.report('Quartz · Returning to the pond path')
        frame = self._shore_view()
        if frame is None or not has_shop_prompt(frame):
            return None
        frame = self._shore_step('a', duration)
        frame = self._line_up(frame, lambda view: cave_offset(reference, cave_floor(view)))
        if frame is None:
            return None
        self.run.report('Crystal Cave · Checking the stairs beside Clover')
        frame = self._shore_step('w', 2.3)
        # Overhanging crystals can briefly obscure the top of the flight.
        for _ in range(3):
            if frame is None or cave_stairs(frame) is not None:
                break
            frame = self._shore_step('w', .38)
        if self._line_up(frame, cave_stairs) is None:
            return None
        self.run.report('Crystal Cave · Looking for the glowing pond')
        _, label, aim = ROUTES['Crystal cave', False]
        data = shore_data()

        def at_water(view):
            # Check the actual cast direction as well as the mapped bank.
            patch = _cave_view(view)[50:60, 164:174]
            if (patch[:, :, 2] > 224).mean() < .75 or patch[:, :, 1].mean() < 110:
                return False
            score, dx, dy = endpoint_offset(data[label], view)
            turn, quality = match_bank(data['bank_'+label], view)
            return (score >= .65 and max(abs(dx), abs(dy)) <= 6
                    and quality >= .58 and abs(turn) <= 12)

        end = time.monotonic() + 4.5
        if not self.active():
            return None
        keyboard(*self.KEYS['w'], 0, 0)
        try:
            while self.active() and not self.run.stop.wait(.06):
                frame = self._shore_view()
                if frame is None or time.monotonic() >= end:
                    return None
                if at_water(frame):
                    break
        finally:
            keyboard(*self.KEYS['w'], 2, 0)
        if self.run.stop.wait(.25):
            return None
        frame = self._shore_view()
        if frame is not None and at_water(frame):
            return self._shore_aim(frame, aim)
        return None

    def _approach_stall(self, place, point):
        """Hold movement through successive captures. Only a banner means arrival."""
        # A missing starting point is allowed only on the verified Town path.
        forward = point is None and place == 'Town'
        if point is None and not forward:
            return False
        seller = SELLERS[place]
        if forward:
            self.run.report('Town · Walking straight forward for 2 seconds')
        else:
            self.run.report(f'Approaching {seller} · Watching for Shop / Sell')
        held = set()

        def steer(keys):
            # Keep W down through W -> WD, and D down through WD -> D.
            for key in held.difference(keys):
                keyboard(*self.KEYS[key], 2, 0)
                held.remove(key)
            for key in keys:
                if key not in held and self.active():
                    keyboard(*self.KEYS[key], 0, 0)
                    held.add(key)

        recording = getattr(self.run, 'sale_recording', None)
        best = None
        started = time.monotonic()
        try:
            if forward:
                steer('w')
            while self.active():
                if self.run.stop.wait(.04) or not self.active():
                    return False
                frame = self.run.capture()
                if not self.active():
                    return False
                if has_shop_prompt(frame):
                    return True
                if rod_slot(frame) is None:
                    self.seller_failure = 'Seller route paused · Fishing controls missing'
                    return False
                if forward:
                    if time.monotonic() - started < 2:
                        continue
                    steer('')
                    forward = False
                    self.run.report('Town · Looking for Biscuit beside the square')
                    started = time.monotonic()
                    # This frame was captured with W still down. Compare
                    # two new views after release, once the camera settles.
                    continue
                target = stall_walk_target(place, frame)
                if not target:
                    # Never coast on a stale marker while waiting for a
                    # player or the quest banner to uncover the stall.
                    steer('')
                    target = self.wait(lambda view: seller_sighting(place, view)
                                       if rod_slot(view) is not None else None, .8)
                    if target == 'prompt':
                        return True
                    if not target or not self.active():
                        break
                h, w = frame.shape[:2]
                if point is None:
                    # Confirm the first post-walk sighting before steering.
                    point = target
                    continue
                limit = .04 if best is None else .16
                if np.hypot(target[0]-point[0], target[1]-point[1]) > limit*h:
                    break
                dx, dy = target[0]-w/2, target[1]-h/2
                distance = np.hypot(dx, dy) / h
                now = time.monotonic()
                if distance < .065 or now-started >= 4:
                    break
                # Consecutive captures can show the same game tick. Check
                # progress over time, not on each individual frame.
                if best is None or distance < best-.008:
                    best, progressed = distance, now
                elif now-progressed >= .8 or distance > best+.09:
                    break
                # Different thresholds for adding and releasing an axis
                # prevent rapid changes of direction along a diagonal.
                vertical = 'w' if dy < 0 else 's'
                side = 'a' if dx < 0 else 'd'
                keys = ''
                if abs(dy) > (.32 if vertical in held else .42)*abs(dx):
                    keys += vertical
                if abs(dx) > (.32 if side in held else .42)*abs(dy):
                    keys += side
                if set(keys) != held:
                    if recording:
                        recording.note('Walking to ' + seller + ' · ' + keys.upper(), target)
                    steer(keys)
                point = target
        finally:
            steer('')
        if not self.active():
            return False
        # The banner can replace the marker just as we reach the counter.
        if self.wait(has_shop_prompt, 1.1):
            return True
        if self.active() and rod_slot(self.run.capture()) is not None:
            self.run.report(f'{seller} · No Shop / Sell prompt after approach')
            self.search_exhausted = True
        return False

    def find_stall(self):
        """Resolve the area before trusting even an already visible prompt."""
        self.search_exhausted = False
        self.seller_failure = self.stall_view = self.cave_walk = None

        def fail(message):
            self.seller_failure = message
            self.run.report(message)
            return False

        if not self.active():
            return False
        shore = self.run.biome
        if not supports_selling(shore):
            return fail('No seller route from ' + shore.title())
        self.run.report('Checking seller area on Travel')
        menu = self.open_map()
        if not menu or not self.active():
            return fail('Could not read Travel')
        current = menu.get('current')
        if not current or (current, False) not in ROUTES:
            self.back_to_game()
            return fail('Could not confirm the current area')
        if shore == 'Current spot':
            shore = current
        place = seller_area(shore)
        seller = SELLERS.get(place)
        if not seller or (place, False) not in ROUTES or (shore, self.run.bay) not in ROUTES:
            self.back_to_game()
            return fail('No seller route from ' + shore.title())
        self.run.report(f'Looking for {seller} · {place.title()}')
        # Check both legs before leaving, including a named shore different
        # from our current location on a restarted run. Never click a row
        # in lieu of a detected Go button, even after a cooldown.
        for target in (shore, place):
            if target == current or target in menu['places']:
                continue
            menu = self.stable_map(target)
            if not menu or menu['current'] != current or target not in menu['places']:
                self.back_to_game()
                return fail('Travel · No verified Go button for ' + target.title())
        if current != place:
            if not self.jump(place, menu):
                return fail('Could not verify Travel to ' + place)
        elif not self.back_to_game():
            return fail('Could not close Travel')
        if self.run.biome == 'Current spot':
            self.run.select_shore(shore, self.run.ocean_side)

        def look(frame):
            return seller_sighting(place, frame)

        def approach(sighting, landing=None):
            if not self.active():
                return False
            if sighting != 'prompt' and not self._approach_stall(place, sighting):
                return False
            if landing is not None:
                self.stall_view = (place, compass_signature(landing))
            self.run.report('Found ' + seller + ' · Shop / Sell prompt verified')
            return True

        if not self.active():
            return False
        landed = current != place
        sighting = look(self.run.capture())
        if sighting == 'prompt' or (sighting and not landed):
            return approach(sighting)
        # A verified teleport needs the destination's own camera setup.
        if landed:
            here = self.locate(place, seeking_seller=True, after_jump=True)
        else:
            here = self.locate(place, seeking_seller=True)
        if here is None:
            if (landed or not menu['places'] or not self.active()
                    or rod_slot(self.run.capture()) is None or not self.jump(place)):
                return fail('Seller route paused · Could not verify ' + place + ' spawn')
            landed = True
            here = self.locate(place, seeking_seller=True, after_jump=True)
        if not self.active():
            return False
        frame = self.run.capture()
        sighting = look(frame)
        landing = (frame if landed and place != 'Town' and sighting and sighting != 'prompt'
                   else None)
        if here == 'seller' and not sighting:
            sighting = self.wait(look, .8)
        if sighting == 'prompt' or (sighting and not (place == 'Town' and here == 'spawn')):
            return approach(sighting, landing)
        if here != 'spawn':
            return fail('Seller route paused · Could not verify ' + place + ' spawn')
        if rod_slot(frame) is None:
            return fail('Seller route paused · Fishing controls missing')
        recording = getattr(self.run, 'sale_recording', None)
        if recording:
            recording.in_shop = True
            recording.note('Searching locally for ' + seller)
        try:
            if place == 'Town':
                return approach(None)
            if place == 'Crystal cave':
                if self._walk_to_quartz():
                    return approach('prompt')
                return fail('Quartz · Could not verify Shop / Sell')

            # Short, reversible probes; only the real Shop / Sell prompt counts.
            probes = (('w', .42), ('d', .42), ('s', .42), ('a', .42),
                      ('w', .78), ('d', .78), ('s', .78), ('a', .78),
                      ('wa', .55), ('wd', .55), ('sa', .55), ('sd', .55))
            for key, duration in probes:
                reverse = ''.join(self.REVERSE[ch] for ch in key)
                for direction, timeout in ((key, .55), (reverse, .2)):
                    if not self.active():
                        return False
                    frame = self.run.capture()
                    sighting = look(frame)
                    if sighting:
                        return approach(sighting)
                    if rod_slot(frame) is None:
                        return fail('Seller route paused · Fishing controls missing')
                    self.step(direction, duration, False)
                    sighting = self.wait(look, timeout)
                    if sighting:
                        return approach(sighting)
                # Let the view settle and check both spawn references. A late
                # prompt or visible stall can interrupt this check too.
                for attempt in range(3):
                    if (attempt and self.run.stop.wait(.12)) or not self.active():
                        return False
                    frame = self.run.capture()
                    sighting = look(frame)
                    if sighting:
                        return approach(sighting)
                    if rod_slot(frame) is None:
                        return fail('Seller route paused · Fishing controls missing')
                    angle, quality = self.spawn_heading(place, frame)
                    if quality >= .58 and abs(angle) <= 22:
                        break
                else:
                    return fail('Seller search stopped · Spawn alignment lost')
            self.search_exhausted = True
            self.run.report('Seller not found · ' + seller + ' · Safe search ended')
            return False
        finally:
            if recording:
                recording.in_shop = False


from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=1)
def shore_data():
    # Only low-resolution terrain descriptors, no captured screenshots.
    with np.load(Path(__file__).with_name('shorelines.npz'),allow_pickle=False) as records:
        return {k:records[k] for k in records}

ROUTES = {
    ('Town', False): ([('d', 2.15)], 'pondtown', (.655, .44)),
    ('Creek woods', False): ([('s', .57),('a',2.98),('wa',3.75),('a',1.13)], 'creeklocal', (.49,.31)),
    ('The marsh', False): ([('w', .35),('a',3.52)], 'marshlocal2', (.484,.265)),
    ('The beach', False): ([('w',.55),('a',.77)], 'beachlocal', (.468,.276)),
    ('The beach', True): ([('w',.52),('d',4.61),('s',1.08)], 'beachbay', (.506,.288)),
    ('Crystal cave', False): ([('d',.77),('w',4.73),('d',1.01)], 'ctest1', (.65,.38)),
    ('Ice lake', False): ([('d',2.05),('s',2.1)], 'ice3', (.7,.69)),
}

CHECKPOINTS = {
    'creeklocal': ('fix21','fix22','fix23'),
    'beachlocal': ('fix41',),
    'beachbay': ('fix41','fix42'),
    'ctest1': ('fix51','fix52'),
    'ice3': ('fix61',),
}


# Cat Art
"""Small, transparent fishing-cat illustration for the macro sidebar."""


def cat_art(scale=3):
    from PIL import Image, ImageDraw

    s = max(4, round(scale * 2))
    image = Image.new('RGBA', (188 * s, 144 * s))
    pen = ImageDraw.Draw(image)
    ink, fur, wine, red = '#170E18', '#36121F', '#62192D', '#BB2845'
    coral, light, pale, muted = '#FF425E', '#FF8190', '#FFE1D9', '#772135'

    def xy(x, y):
        return round(x*s), round(y*s)

    def path(start, *segments, fill=None, edge=coral, width=1.5):
        # Straight segments use two coordinates, cubic curves use six.
        x, y = start
        points = [xy(x, y)]
        for seg in segments:
            if len(seg) == 2:
                x, y = seg
                points.append(xy(x, y))
                continue
            a, b, c, d, e, f = seg
            for t in range(1, 25):
                u, v = t/24, 1-t/24
                points.append(xy(v**3*x + 3*v*v*u*a + 3*v*u*u*c + u**3*e,
                                 v**3*y + 3*v*v*u*b + 3*v*u*u*d + u**3*f))
            x, y = e, f
        if fill:
            pen.polygon(points, fill)
            points.append(points[0])
        if edge:
            pen.line(points, edge, round(width*s), joint='curve')

    def oval(x, y, rx, ry, fill, edge=None, width=1.35):
        pen.ellipse([xy(x-rx, y-ry), xy(x+rx, y+ry)], fill, edge, round(width*s))

    def shine(x, y, size, color):
        points = [(x+u*size, y+v*size) for u, v in
                  ((0,-1),(.2,-.2),(.75,0),(.2,.2),(0,1),(-.2,.2),(-.75,0),(-.2,-.2))]
        path(*points, fill=color, edge=None)

    # Flecks of light and wavelets at the waterline.
    for x, y, radius, color in [(21,47,5,red), (100,20,4,light), (127,55,4,muted),
                                 (176,34,5,red), (106,82,3,light), (72,133,2,muted)]:
        shine(x, y, radius, color)
    for x, y in [(18,37), (27,53), (109,13), (132,61), (172,44), (111,75)]:
        oval(x, y, 1, 1, muted)
    for x, y, end in [(5,117,47), (11,130,62), (64,124,110), (93,135,146),
                      (159,122,181), (163,105,176), (100,100,112)]:
        path((x,y), (end,y), edge=muted, width=1.15)
    for x in [27, 89]:
        path((x,111), (x+11,111), (x+10,126), (x+1,126), fill=ink, edge=muted)
        path((x+4,118), (x+4,123), edge=wine, width=1)
    path((12,109), (104,109), (104,116), (12,116), fill=fur, edge=muted)
    path((12,109), (24,101), (95,101), (104,109), fill=wine, edge=red)
    path((17,109), (98,109), edge=coral, width=1.15)
    for x in [32, 54, 77]:
        path((x,109), (x,116), edge=muted, width=1.2)

    # Tail curled around the back of the seated cat.
    path((50,95), (29,100,20,94,22,84), (25,75,13,73,11,82),
         (7,101,24,112,50,104), fill=fur, width=1.8)
    path((11,88), (13,90,18,90,21,88), edge=red, width=3)
    path((16,98), (22,99), (25,95), edge=wine, width=3)

    # Body, bib, bandanna and hind paws.
    path((45,75), (34,89,32,105,48,106), (84,106),
         (93,103,86,84,78,74), fill=fur, width=1.9)
    path((58,105), (56,83,75,74,78,91), (83,105), fill=wine, edge=None)
    path((37,98), (39,89,56,89,55,100), edge=red)
    path((45,102), (44,98,55,96,59,100), (63,106,57,107,52,107),
         (47,107,43,106,45,102), fill=fur)
    path((53,107), (53,104), edge=red, width=1)
    path((72,105), (71,98,79,96,84,100), (91,109,74,108,72,105), fill=fur)
    path((80,107), (80,104), edge=red, width=1)
    path((45,77), (34,75), (29,89), (37,85), (40,90), (49,81), fill=red)
    path((45,77), (67,91), (80,78), fill=red, edge=coral)

    # Large soft cheeks and the pair of ears sticking out of the hat.
    path((34,48), (30,34,31,15,35,16), (39,15,49,24,55,30),
         (76,29), (81,23,91,13,94,16), (98,21,97,37,94,49),
         (104,70,95,82,69,82), (39,84,20,75,34,48), fill=fur, width=2)
    path((36,23), (44,33), (36,40), fill=red, edge=None)
    path((92,22), (92,37), (83,31), fill=red, edge=None)
    path((33,53), (43,55), (31,59), fill=wine, edge=None)
    path((32,61), (41,64), (32,65), fill=wine, edge=None)
    path((47,76), (52,72,57,75,61,70), (67,62,78,61,82,70),
         (84,73,94,72,91,75), (84,83,58,83,47,76), fill=wine, edge=None)
    for x in (57, 83):
        oval(x, 58, 3.1, 4.8, pale)
        oval(x-.65, 60.2, 1.3, 1.6, light)
    for x in (47, 87):
        oval(x, 66, 5.5, 2.5, red)
        for i in (-2, 1):
            path((x+i,67), (x+i+1.2,65), edge=light, width=1)
    path((68,64), (70,63,73,63,74,64), (71,67), fill=light, edge=light, width=.95)
    path((64,68), (65,72,70,71,71,67), (72,71,77,71,78,68), edge=pale, width=1.45)
    for p,q in [((41,68),(24,65)), ((41,71),(25,74)), ((92,68),(101,66)), ((92,71),(100,73))]:
        path(p, q, edge=light, width=1.25)

    # Bucket hat, stitched brim and little fish pin.
    path((38,40), (44,21), (47,12,74,10,81,17), (92,38),
         (75,34,50,36,38,40), fill=wine, width=1.9)
    path((45,22), (47,18,69,13,77,17), edge=light, width=1.1)
    path((41,31), (54,26,74,24,87,29), (90,35), (40,39), fill=red, edge=None)
    path((28,44), (32,33,85,26,99,38), (103,45,68,42,45,48),
         (36,50,24,51,28,44), fill=wine, width=1.9)
    path((33,44), (44,38,74,34,92,38), edge=red, width=1.1)
    path((46,27), (51,29), (54,23,62,24,64,27), (61,32,55,34,51,31),
         (47,35), fill=light, edge=None)
    oval(60, 27.5, 1, 1, ink)

    # Curved, tapered pole with line, reel, and a striped float.
    path((78,99), (105,65,131,10,152,22), (159,25,164,33,165,43),
         (163,33,159,26,152,23), (132,12,106,67,80,100),
         fill=coral, edge=coral, width=1.1)
    path((74,104), (92,81), edge=ink, width=6)
    path((74,104), (92,81), edge=red, width=4)
    path((90,82), (93,85), edge=light, width=2)
    oval(92,92,6,6,ink,coral)
    oval(92,92,2.6,2.6,red)
    path((165,41), (165,66), edge=light, width=1.05)
    oval(165,42,1.8,1.8,light)
    path((165,64), (165,81), edge=coral, width=1.7)
    oval(165,72,5.4,6.3,coral,light,1)
    path((160,72), (170,72), edge=pale, width=2.7)
    path((165,81), (164,86,157,88,154,86), edge=muted, width=1)
    path((66,87), (69,91,73,88,78,85), (86,81,89,90,82,94),
         (73,101,65,98,63,93), fill=fur, width=1.7)
    path((83,93), (81,90), edge=red, width=1.15)

    # A leaping fish and two splashes.
    path((119,100), (127,103), (127,88,141,79,155,82),
         (154,96,143,105,130,106), (130,114), (122,109),
         (119,100), fill=wine, width=1.75)
    path((130,105), (141,102,149,92,154,84), (150,99,138,105,130,105),
         fill=red, edge=None)
    path((138,86), (137,92,141,98,146,98), edge=coral, width=1.3)
    oval(147,88,1.8,1.8,pale)
    path((127,95), (123,91), (132,89), edge=coral, width=1.6)
    path((112,116), (106,111), (113,111), (114,106), (119,113), edge=coral)
    path((137,112), (142,108), (141,112), (151,110), (145,115), edge=red)
    oval(113,103,1.25,1.25,light)
    oval(155,107,1.6,1.6,red)
    path((109,116), (95,121,160,121,148,116), edge=red, width=1.25)
    path((117,116), (125,117,130,117,139,116), edge=light, width=1.15)
    path((114,125), (125,128,143,127,150,124), edge=muted, width=1.25)
    return image.resize((round(188 * scale), round(144 * scale)), Image.Resampling.LANCZOS)


# Panel
"""Pillow-drawn desktop controls. The game worker never touches Tk."""
from functools import lru_cache
from pathlib import Path
import tkinter as tk

from PIL import Image, ImageDraw, ImageFont, ImageTk



W, H, SIDE, TOP, FOOT = 784, 548, 202, 76, 472
LEFT, RIGHT, SCALE = SIDE + 24, W - 24, 2
NAV = ('Fishing', 'Locations', 'Activity')
BIOMES = ('Current spot', 'Town', 'The marsh', 'Crystal cave',
          'Creek woods', 'The beach', 'Ice lake', 'Bay')
POOLS = dict(zip(BIOMES, ('Current spot', 'Pond', 'Marsh', 'Cave pool',
                         'Creek', 'Beach', 'Ice lake', 'Bay')))

def destination(selection):
    return ('The beach', True) if selection == 'Bay' else (selection, False)

BG, SIDEBAR, CARD = '#121216', '#0E0E12', '#1A1A20'
LINE, EDGE, HOT = '#2B2B32', '#313139', '#23232B'
ACCENT, PINK, CHERRY = '#FF3152', '#FF5870', '#EC2143'
WHITE, SOFT, MUTED, DIM = '#F8F7FB', '#D0CFD8', '#A4A4B2', '#777785'


@lru_cache(maxsize=32)
def _font(size, weight='medium'):
    if sys.platform == 'darwin':
        family = {'regular':'Arial', 'medium':'Arial', 'bold':'Arial Bold',
                  'mono':'Courier New', 'number':'Courier New Bold'}[weight]
        path = Path('/System/Library/Fonts/Supplemental', family + '.ttf')
        try:
            return ImageFont.truetype(str(path), round(size * SCALE))
        except OSError:
            return ImageFont.load_default(size=round(size * SCALE))
    filename = {'regular': 'segoeui', 'medium': 'seguisb', 'bold': 'segoeuib',
                'mono': 'consola', 'number': 'consolab'}[weight]
    path = Path('C:/Windows/Fonts', filename + '.ttf')
    try:
        return ImageFont.truetype(str(path), round(size * SCALE))
    except OSError:
        return ImageFont.truetype('arial.ttf', round(size * SCALE))


def _coords(box):
    return tuple(round(c * SCALE) for c in box)


def _contains(rect, x, y):
    l, t, r, b = rect
    return l <= x <= r and t <= y <= b


def _two_lines(text, size, width):
    """Wrap even a path or an unbroken error code within the allocated column."""
    font = _font(size)
    def fit(value, suffix=''):
        lo, hi = 0, len(value)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.getlength(value[:mid] + suffix) <= width:
                lo = mid
            else:
                hi = mid - 1
        return lo
    text = ' '.join(text.split())
    limit = fit(text)
    space = text.rfind(' ', 0, limit + 1)
    split = space if space >= limit // 2 else limit
    rest = text[split:].lstrip()
    if font.getlength(rest) > width:
        rest = rest[:fit(rest, '…')].rstrip() + '…'
    return text[:split], rest


class Panel:
    """A single redraw-on-change canvas, also renderable without a window."""
    width, height = W, H

    def __init__(self, root, app):
        self.root, self.app = root, app
        self.tab = NAV[0]
        self.hover = self.pressed = self.focus = self._pressed_action = None
        self.scroll = 0
        self.targets = {}
        self.art = cat_art(SCALE)
        self._stamp = None
        if root is None:
            return
        root.configure(bg=BG)
        root.resizable(False, False)
        root.geometry(f'{W}x{H}')
        c = self.canvas = tk.Canvas(root, width=W, height=H, highlightthickness=0,
                                    borderwidth=0, bg=BG, takefocus=True)
        c.pack(fill='both', expand=True)
        self._item = c.create_image(0, 0, anchor='nw')
        c.bind('<Motion>', self._motion)
        c.bind('<Leave>', self._leave)
        c.bind('<ButtonPress-1>', self._press)
        c.bind('<ButtonRelease-1>', self._release)
        c.bind('<MouseWheel>', self._wheel)
        root.bind('<KeyPress>', self._key, add='+')
        self.refresh()

    def _hit(self, x, y):
        return next((k for k, (rect, _) in self.targets.items() if _contains(rect, x, y)), None)

    def _motion(self, event):
        key = self._hit(event.x, event.y)
        if key != self.hover:
            self.hover = key
            self.canvas.configure(cursor='hand2' if key else '')
            self.refresh()

    def _leave(self, _):
        self.hover = None
        self.refresh()

    def _press(self, event):
        self.canvas.focus_set()
        self.focus = None
        self.pressed = self._hit(event.x, event.y)
        self._pressed_action = self.targets[self.pressed][1] if self.pressed else None
        self.refresh()

    def _release(self, event):
        key, self.pressed = self.pressed, None
        if key and key == self._hit(event.x, event.y):
            # A worker finishing during mouse-down must never turn Stop into Start.
            self._pressed_action()
        self._pressed_action = None
        self.refresh()

    def _wheel(self, event):
        if self.tab == 'Activity':
            self.scroll += 2 if event.delta > 0 else -2
            self.refresh()

    def _key(self, event):
        keys, key = list(self.targets), event.keysym
        if key in ('Tab', 'ISO_Left_Tab'):
            reverse = key == 'ISO_Left_Tab' or event.state & 1
            idx = keys.index(self.focus) if self.focus in keys else (0 if reverse else -1)
            self.focus = keys[(idx + (-1 if reverse else 1)) % len(keys)]
        elif self.focus in keys and key in ('Return', 'space'):
            self.targets[self.focus][1]()
        elif self.tab == 'Activity' and key in ('Prior', 'Next', 'Home', 'End'):
            self.scroll = {'Prior': self.scroll+7, 'Next': self.scroll-7,
                           'Home': len(self.app.activity), 'End': 0}[key]
        else:
            return
        self.refresh()
        return 'break'

    def _mode(self, advanced):
        if not self.app.running:
            self._switch_tab('Fishing')
            self.app.set('advanced',advanced)

    def _switch_tab(self, tab):
        self.tab, self.scroll = tab, 0

    def _sale_area(self):
        area = self.app.get('biome')
        if self.app.running and (area == 'Current spot' or self.app.run.best_spot):
            return self.app.run.biome
        return area

    def _toggle(self, name):
        if name == 'auto_sell' and not supports_selling(self._sale_area()):
            return
        if self.app.running and name in ('auto_sell', 'return_to_spot', 'fullscreen'):
            return
        self.app.set(name, not self.app.get(name))

    def _location(self, biome):
        if not self.app.running:
            self.app.set('biome', biome)

    def refresh(self):
        """Called by App on status changes and once per clock tick."""
        if self.root is None:
            return
        a = self.app
        names = ('advanced','open_crates','auto_sell','biome','ocean_side','best_spot')
        log = (len(a.activity), a.activity[-1] if a.activity else None) if self.tab == 'Activity' else None
        stamp = (self.tab, self.hover, self.pressed, self.focus, self.scroll, a.running,
                 a.paused, a.status.get(), a.caught, a.elapsed, a.christmas.is_set(),
                 tuple(a.get(key) for key in names), self._sale_area(), a.sale_progress,
                 a.run.ocean_side if a.running else None,
                 log, a.update_state)
        if self._stamp == stamp:
            return
        self._stamp = stamp
        if sys.platform == 'darwin':
            # Avoid passing Tk 9 interpreter pointers across Pillow's Tk 8 bridge.
            image = self.render().convert('RGB')
            header = f'P6 {image.width} {image.height} 255\n'.encode('ascii')
            self._photo = tk.PhotoImage(master=self.root, data=header+image.tobytes(), format='PPM')
        else:
            self._photo = ImageTk.PhotoImage(self.render(), master=self.root)
        self.canvas.itemconfigure(self._item, image=self._photo)

    # Drawing at double resolution keeps the icons, letterforms and curved edges crisp.
    def _rect(self, box, fill, radius=0, stroke=None, width=1):
        self.d.rounded_rectangle(_coords(box), round(radius*SCALE), fill=fill,
                                 outline=stroke, width=round(width*SCALE))

    def _line(self, points, color, width=1):
        self.d.line(_coords(points), color, round(width*SCALE), joint='curve')

    def _dot(self, x, y, r, fill, stroke=None, width=1):
        box = _coords((x-r, y-r, x+r, y+r))
        self.d.ellipse(box, fill=fill, outline=stroke, width=round(width*SCALE))

    def _text(self, x, y, text, size=15, color=WHITE, weight='medium', align='l'):
        self.d.text(_coords((x, y-.5)), str(text), font=_font(size, weight),
                    fill=color, anchor=align+'m')

    def _keycap(self, x, y, key, vivid=False):
        self._rect((x-14,y-10,x+14,y+10), '#AF112F' if vivid else '#24242B',
                   5, '#FF6D82' if vivid else '#3B3B45')
        self._text(x, y+.5, key, 12, WHITE if vivid else SOFT, 'bold', 'm')

    def _icon(self, name, x, y, size=20, color=MUTED):
        # Each symbol is centered in a 24 × 24 view box.
        k = size / 24.
        def box(*coords):
            return tuple((x if i % 2 == 0 else y) + (v-12)*k for i,v in enumerate(coords))
        def line(*coords):
            self._line(box(*coords), color, 1.65)
        def ring(a, b, r, solid=False):
            self._dot(*box(a,b), r*k, color if solid else None, color, 1.75)
        def arc(l,t,r,b,start,stop):
            self.d.arc(_coords(box(l,t,r,b)),start,stop,fill=color,width=round(1.65*SCALE))
        if name == 'Fishing':
            line(3,21,15,9,18,7,21,6,21,15)
            ring(8,17,2.8)
            arc(16,12,21,18,0,180)
            line(2,16,6,20)
        elif name == 'Locations':
            arc(4,2,20,18,148,392)
            line(5.5,14.1,12,22,18.5,14.1)
            ring(12,10,3)
        elif name in ('Inventory', 'bag'):
            self._rect(box(3.5,7,20.5,21),None,3*k,color,1.7)
            arc(8,2,16,11,177,363)
            line(4,12,10,14,14,14,20,12)
            line(12,12,12,16)
        elif name == 'Activity':
            line(1,12,6,12,10,3,14,21,18,12,23,12)
        elif name == 'fish':
            line(3,12,5,9,9,7,13,7,18,11,22,7,22,17,18,13,13,17,9,17,5,15,3,12)
            ring(8,11,1,True)
        elif name == 'clock':
            ring(12,12,9.5)
            line(12,6,12,12,16,14)
        elif name == 'delay':
            ring(12,13.5,8.3)
            line(9,2,15,2)
            line(12,2,12,5)
            line(12,13.5,16,10)
        elif name == 'target':
            ring(12,12,8.1)
            ring(12,12,2.3,True)
            for a,b,c,d in [(1,12,6,12),(18,12,23,12),(12,1,12,6),(12,18,12,23)]:
                line(a,b,c,d)
        elif name == 'hook':
            ring(16,5,2.7)
            line(16,8,16,15)
            arc(4,9,17,22,0,180)
            line(4.5,15,4.5,11,8.5,15)
        elif name == 'reel':
            ring(11,11,8.4)
            ring(11,11,4.4)
            line(11,11,19,19)
            ring(20,20,2,True)
        elif name == 'steps':
            ring(14,4,2)
            line(4,11,8,7,12,8,15,12,20,12)
            line(12,8,10,14,15,17,16,22)
            line(10,14,8,19,4,22)
        elif name == 'snow':
            line(12,1,12,23)
            line(8,4,12,7,16,4)
            line(8,20,12,17,16,20)
            line(2,6,22,18)
            line(2,18,22,6)
            line(3,11,7,9,7,4.5)
            line(17,19.5,17,15,21,13)
            line(3,13,7,15,7,19.5)
            line(17,4.5,17,9,21,11)
        elif name == 'crate':
            line(3,7,12,2,21,7,21,17,12,22,3,17,3,7,12,12,21,7)
            line(12,12,12,22)
            line(7,5,16,10)
        elif name == 'coins':
            ring(9,9,6.7)
            arc(8,8,22,22,274,536)
            line(9,6,9,12)
        elif name == 'return':
            line(8,4,3,9,8,14)
            line(3,9,16,9)
            arc(10,9,21,20,270,450)
            line(15,19.5,8,19.5)
        elif name == 'lock':
            arc(7,2,17,14,180,360)
            line(7,8,7,11,17,11,17,8)
            self._rect(box(4,10,20,21),None,2,color,1.5)
            line(12,14,12,18)
        elif name == 'Town':
            line(2,11,12,3,22,11)
            line(5,9,5,21,10,21,10,15,14,15,14,21,19,21,19,9)
        elif name == 'Creek woods':
            line(12,2,6,10,9,10,4,17,20,17,15,10,18,10,12,2)
            line(12,17,12,22)
        elif name == 'The marsh':
            line(3,19,21,19)
            line(7,19,6,9)
            line(13,19,13,4)
            line(16,19,18,12,22,9)
            line(3,12,7,15)
            self._rect(box(4,4,8,10),color,1.6)
            self._rect(box(11,1,15,8),color,1.6)
        elif name == 'The beach':
            arc(7,5,17,15,180,360)
            line(2,10,22,10)
            line(12,1,12,3)
            line(4,3,6,5)
            line(18,5,20,3)
            for row in [14,19]:
                line(2,row,7,row+1.5,12,row,17,row+1.5,22,row)
        elif name == 'Crystal cave':
            line(3,8,7,3,17,3,21,8,12,21,3,8,21,8)
            line(9,3,8,8,12,20,16,8,15,3)
        elif name == 'Ice lake':
            line(2,20,10,4,19,20,2,20)
            line(6,12,9,13,12,11,15,13)
            line(14,10,17,7,23,20,19,20)
        elif name == 'Bay':
            for row in (6,12,18):
                line(2,row,5,row-2,9,row-2,14,row+1,18,row+1,22,row-1)
        elif name == 'fullscreen':
            line(3,9,3,4,9,4)
            line(15,4,21,4,21,9)
            line(3,15,3,20,9,20)
            line(15,20,21,20,21,15)
        elif name == 'info':
            ring(12,12,9.5)
            line(12,11,12,17)
            ring(12,7.5,1,True)

    def _switch(self, y, on, key, enabled=True):
        x = RIGHT - 39
        hover = self.hover == key
        fill = (PINK if hover else CHERRY) if on else ('#53535F' if hover else '#40404B')
        if not enabled:
            fill = '#85334A' if on else '#303037'
        self._rect((x-20,y-11,x+20,y+11), fill, 11)
        self._dot(x+(9 if on else -9),y,8,WHITE if enabled else '#B4B1BE')

    def _brand(self):
        a = self.app
        state = a.update_state
        text, color = {
            'ready': ('Check for updates', SOFT),
            'checking': ('Checking GitHub…', SOFT),
            'current': ('Fork · Up to date', '#40D79C'),
            'available': ('Update fork', '#FF526B'),
            'offline': ('Check failed · Retry', '#FFB45E'),
            'installing': ('Installing update…', '#7BC5FF'),
        }[state]
        rect = (10, 9, SIDE-10, 67)
        if state not in ('checking', 'installing'):
            self.targets['update'] = (rect, a.update_clicked)
            if self.hover == 'update':
                self._rect(rect, HOT, 9)
                if state == 'current':
                    text = 'Check again'
        x, y = 21, 24
        self.d.polygon([_coords((x+a,y+b)) for a,b in
                        ((0,15),(2,1),(9,6),(19,6),(26,1),(28,15))], color)
        self._rect((x,y+7,x+28,y+26), color, 10)
        for offset in (8,20):
            self._rect((x+offset-1.5,y+12,x+offset+1.5,y+17), SIDEBAR, 1.5)
        self._line([x+11,y+18,x+14,y+20,x+17,y+18], SIDEBAR,1.7)
        self._text(59,27,'MEOWFISHING',16,color,'bold')
        if state == 'available':
            text = 'Stop to update' if a.running else 'Install ' + a.offer.tag
        self._text(59,49,text,12,color,'regular')

    def _sidebar(self):
        self._rect((0,0,SIDE-1,H), SIDEBAR)
        self._brand()
        advanced = self.app.get('advanced')
        for i, name in enumerate(('Simple','Advanced')):
            x = 14 + 88*i
            rect = (x,91,x+86,127)
            if not self.app.running:
                self.targets[name] = (rect, lambda v=bool(i): self._mode(v))
            active = advanced == bool(i)
            self._rect(rect, '#471926' if active else HOT if name == self.hover else CARD,
                       8, '#98253F' if active else EDGE)
            self._text(x+43,109,name,14,PINK if active else SOFT,'bold','m')
        for i, name in enumerate(NAV if advanced else ('Fishing','Activity')):
            y = 166 + 49*i
            rect = (14,y-21,SIDE-14,y+21)
            self.targets[name] = (rect, lambda n=name: self._switch_tab(n))
            active = self.tab == name
            if active:
                self._rect(rect,'#36151F' if self.hover != name else '#461724',8,'#581D2C')
                self._rect((14,y-11,17,y+11), ACCENT, 2)
            elif self.hover == name:
                self._rect(rect, HOT, 8)
            self._icon(name,39,y,21,PINK if active else MUTED)
            self._text(60,y,name,15,WHITE if active or self.hover == name else SOFT)
        self.image.paste(self.art, _coords((7,312)), self.art)
        a = self.app
        rect = (15,488,SIDE-15,532)
        self.targets['run'] = (rect, a.halt if a.running else a.start)
        hover, down = self.hover == 'run', self.pressed == 'run'
        if a.running:
            self._rect(rect, '#4A1522' if hover else '#30151F', 9, CHERRY if hover else '#762036')
            self._rect((32,504,44,516),PINK,2)
        else:
            fill = '#C61735' if down else ('#FF4362' if hover else '#EA1F42')
            self._rect(rect, fill, 9, '#FF5069')
            self.d.polygon([_coords(p) for p in [(33,503),(33,517),(45,510)]], WHITE)
        self._text(56,510,'Stop' if a.running else 'Start',16,WHITE,'bold')
        self._keycap(158,510,'F9' if a.running else 'F8', not a.running)

    def _summary(self):
        a = self.app
        state = ' '.join(a.status.get().split()) or 'Ready'
        if state.startswith(('Caught ', 'Christmas mode')) and '·' in state:
            state = state.split('·',1)[1].strip()
        if state.startswith('Caught ') and state[7:].strip().isdigit():
            state = 'Catch collected'
        if state == 'Ready':
            state = 'Ready to fish'
        color = '#FFA553' if a.paused else ('#40D79C' if a.running else PINK)
        self._dot(232,27,9,'#312622' if a.paused else ('#143329' if a.running else '#391722'))
        self._dot(232,27,4.5,color)
        available = 284*SCALE
        for size in (17,16,15,14):
            if _font(size).getlength(state) <= available:
                self._text(250,26,state,size)
                break
        else:
            first, second = _two_lines(state,14,available)
            self._text(250,16,first,14)
            self._text(250,34,second,14)
        biome = self._sale_area() if a.get('advanced') else 'Current spot'
        ocean = a.run.ocean_side if a.running else a.get('ocean_side')
        spot = POOLS.get(biome,biome)
        if biome == 'Bay' or (biome in MAPPED_BAYS and ocean):
            place, _ = destination(biome)
            spot = place.title() + ' · Ocean bay'
        elif biome in ('Town', 'Crystal cave'):
            spot = f'{biome} · {spot}'
        self._icon('Locations',257,52,14,MUTED)
        self._text(270,52,spot,13,MUTED)
        for x, name, icon, value in [(568,'Catches','fish',str(a.caught)),
                                     (665,'Elapsed','clock',a.elapsed)]:
            self._line([x-18,19,x-18,57],EDGE)
            self._icon(icon,x+7,24,16,MUTED)
            self._text(x+21,24,name,12.5,MUTED)
            self._text(x,50,value,19,WHITE,'number')

    def _footer(self):
        self._rect((SIDE+1,FOOT+1,W-1,H-1),'#16161B')
        self._keycap(LEFT+19,510,'F8')
        self._text(LEFT+44,510,'Start',14,SOFT)
        self._keycap(LEFT+125,510,'F9')
        self._text(LEFT+150,510,'Stop',14,SOFT)
        self._text(RIGHT-4,510,'Switch away from Roblox to pause',13,MUTED,'regular','r')

    def _heading(self, help_text='', locked=False):
        self._text(LEFT,104,self.tab,24,WHITE,'bold')
        if help_text:
            self._text(RIGHT-1,106,help_text,13,MUTED,'regular','r')
            if locked:
                self._icon('lock',RIGHT-15-_font(13,'regular').getlength(help_text)/SCALE,106,14)

    def _row(self, y, name, label, icon, enabled=True, note=None, available=True):
        rect = (LEFT+2,y-21,RIGHT-2,y+21)
        if enabled:
            self.targets[name] = (rect, lambda: self._toggle(name))
            if self.hover == name:
                self._rect(rect, HOT, 8)
        self._icon(icon,LEFT+27,y,19,SOFT if enabled else DIM)
        self._text(LEFT+51,y-(10 if note else 0),label,15,WHITE if available else MUTED)
        if note:
            self._text(LEFT+51,y+11,note,12.5,MUTED,'regular')
        value = self.app.get(name)
        if name == 'ocean_side' and self.app.running:
            value = self.app.run.ocean_side
        self._switch(y,bool(value) and available,name,enabled)

    def _fishing(self):
        a = self.app
        self._heading('Stop to change mode or auto sell' if a.running and a.get('advanced')
                      else 'Stop to switch modes' if a.running else '')
        if not a.get('advanced'):
            self._rect((LEFT,132,RIGHT,323),CARD,12,EDGE)
            self._icon('target',LEFT+32,166,24,PINK)
            self._text(LEFT+57,166,'Fish in place',19,WHITE,'bold')
            self._text(LEFT+23,205,'Stand by the water and point at your casting spot.',15,SOFT)
            self._text(LEFT+23,231,'Press F8 in Roblox to keep casting there.',15,SOFT)
            self._line([LEFT+23,259,RIGHT-23,259],LINE)
            self._text(LEFT+23,290,'Hook, reel and collect automatically.',15,PINK)
            self._text(LEFT+5,353,'You control movement and the camera. Press F9 to change spots.',14,SOFT)
            self._christmas_row()
            return
        self._rect((LEFT,132,RIGHT,258),CARD,11,EDGE)
        self._row(164,'open_crates','Open crates','crate')
        self._line([LEFT+17,191,RIGHT-17,191],LINE)
        area = self._sale_area()
        available = supports_selling(area)
        destination = seller_area(area)
        if area == 'Current spot':
            note = 'The Beach sells in Town.'
        elif available:
            seller = SELLERS[destination]
            name = 'Beach bay' if area == 'Bay' else area.title()
            note = f'{name} · {seller}'
            if destination != area:
                note += ' in ' + destination.title()
        else:
            note = 'Unavailable here. Choose a supported area in Locations.'
        if available and a.get('auto_sell'):
            note = f'{a.sale_progress}/{SALE_AT} fish · ' + note
        self._row(224,'auto_sell',f'Auto sell every {SALE_AT} fish','coins',
                  available and not a.running, note, available)
        self._rect((LEFT,272,RIGHT,370),'#301921',10,'#532330')
        self._icon('info',LEFT+27,294,18,PINK)
        self._text(LEFT+47,294,'Sells all eligible fish, including those already in your bag.',14,PINK,'bold')
        column = (RIGHT-LEFT) / len(SELLERS)
        for index, (place, seller) in enumerate(SELLERS.items()):
            edge = LEFT + index * column
            x = edge + column / 2
            if index:
                self._line([edge,317,edge,356],'#532330')
            selected = place == destination
            self._text(x,325,place.title(),13,SOFT if selected else MUTED,'regular','m')
            self._text(x,347,seller,15,PINK if selected else WHITE,'bold','m')
        self._christmas_row()

    def _christmas_row(self):
        self._rect((LEFT,384,RIGHT,454),CARD,10,EDGE)
        self._row(419,'christmas','Christmas mode','snow',True,
                  'Fish the first 10 minutes each hour, then cast every 5 minutes.')

    def _locations(self):
        running = self.app.running
        self._heading('Stop to change locations' if running else 'Choose where to fish', running)
        biome = self._sale_area()
        icons = ('target',) + BIOMES[1:]
        for i, name in enumerate(BIOMES):
            x, y = LEFT + (i//4)*272, 152 + (i%4)*48
            right = x+262
            rect = (x,y-20,right,y+20)
            if not running:
                self.targets[name] = (rect,lambda b=name: self._location(b))
            selected = biome == name
            bg = '#31151F' if selected else (HOT if self.hover == name and not running else CARD)
            self._rect(rect,bg,8,'#A5243E' if selected else EDGE)
            self._icon(icons[i],x+23,y,18,PINK if selected else MUTED)
            label = 'Beach bay' if name == 'Bay' else name.title() if name in MAPPED_BAYS else name
            self._text(x+44,y,label,14.5,WHITE if selected else SOFT)
            if name in SELLERS:
                self._text(right-43,y,SELLERS[name],13,PINK if selected else MUTED,'regular','r')
            elif name == 'The beach':
                self._text(right-43,y,'Sell in Town',13,PINK if selected else MUTED,'regular','r')
            elif name == 'Bay':
                self._text(right-43,y,'Shortcut',13,PINK if selected else MUTED,'regular','r')
            self._dot(right-22,y,7,bg,ACCENT if selected else '#63636F',1.5)
            if selected:
                self._dot(right-22,y,3.5,ACCENT)
        self._rect((LEFT,330,RIGHT,454),CARD,10,EDGE)
        destination = seller_area(biome)
        seller = SELLERS.get(destination)
        if seller:
            info = f'Auto sell · {seller} in {destination.title()}'
            if destination != biome and not self.app.get('best_spot'):
                info += ' · Return to ' + ('Beach bay' if biome == 'Bay' else biome.title())
        elif biome == 'Current spot':
            info = 'Auto sell checks the current area in Travel.'
        else:
            info = 'Auto sell is unavailable at this location.'
        self._text(LEFT+19,349,info,15,PINK,'bold')
        if supports_selling(biome):
            self._row(388, 'best_spot', 'Best unlocked spot after selling', 'Locations', not running,
                      'Ponds first in Cave and Beach, then Marsh, Creek and Town bays')
        else:
            self._text(LEFT+19,389,'Using a 16:9 view. Failed shore routes retry up to twice.',14,SOFT)
        if biome == 'Bay':
            self._text(LEFT+19,433,'Shortcut to the ocean side of The Beach.',14,MUTED)
        elif biome in (*MAPPED_BAYS, 'Current spot'):
            label = ('Use the local bay where mapped' if biome == 'Current spot'
                     else 'Fish the ocean bay in ' + biome.title())
            self._row(431, 'ocean_side', label, 'Bay', not running)
        else:
            self._row(431, 'ocean_side', 'Ocean bay in ' + biome.title(), 'Bay', False,
                      'Bay walk not mapped yet. Uses the local fishing spot.', False)

    def _replays(self):
        import os
        import subprocess
        try:
            directory = replay_root()
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if sys.platform == 'darwin':
                subprocess.Popen(['/usr/bin/open', str(directory)])
            else:
                os.startfile(str(directory))
        except OSError:
            self.app.record('Could not open the sale replay folder')
            self.refresh()

    def _activity(self):
        events = list(self.app.activity)
        self.scroll = min(max(0,self.scroll),max(0,len(events)-7))
        self._heading()
        key = 'replays'
        rect = (RIGHT-152,87,RIGHT,120)
        self.targets[key] = (rect, self._replays)
        self._rect(rect, HOT if self.hover == key else CARD,8,EDGE)
        self._text(RIGHT-76,104,'Sale replays',14,PINK,'bold','m')
        self._rect((LEFT,132,RIGHT,454),CARD,11,EDGE)
        if not events:
            cx = (LEFT+RIGHT)/2
            self._dot(cx,257,24,'#371922')
            self._icon('Activity',cx,257,28,PINK)
            self._text(cx,305,'No activity yet',17,WHITE,'medium','m')
            self._text(cx,331,'Start fishing to see your session log.',14,MUTED,'regular','m')
            return
        end = len(events)-self.scroll
        for i,(timestamp,message) in enumerate(events[max(0,end-7):end]):
            message = ' '.join(str(message).split())
            y = 155+46*i
            if i:
                self._line([LEFT+17,y-23,RIGHT-17,y-23],LINE)
            self._text(LEFT+17,y,timestamp,13,MUTED,'mono')
            x = LEFT+102
            if _font(14).getlength(message) <= (RIGHT-20-x)*SCALE:
                self._text(x,y,message,14,WHITE)
            else:
                first, second = _two_lines(message,13,(RIGHT-20-x)*SCALE)
                self._text(x,y-8,first,13,WHITE)
                self._text(x,y+8,second,13,WHITE)
        if len(events)>7:
            h = max(20,302*7/len(events))
            y = 444-h-(302-h)*self.scroll/(len(events)-7)
            self._rect((RIGHT-8,y,RIGHT-5,y+h),'#62626E',2)

    def render(self):
        self.targets.clear()
        self.image = Image.new('RGB',(W*SCALE,H*SCALE),BG)
        self.d = ImageDraw.Draw(self.image)
        self._sidebar()
        self._summary()
        {'Fishing':self._fishing, 'Locations':self._locations,
         'Activity':self._activity}[self.tab]()
        self._footer()
        for y in (TOP,FOOT):
            self._line([0,y,W,y],LINE)
        self._line([SIDE,0,SIDE,H],LINE)
        self._rect((0,0,W-.5,H-.5),None,0,'#46202B')
        if self.focus in self.targets:
            self._rect(self.targets[self.focus][0],None,8,'#FF98A7',1.25)
        return self.image.resize((W,H), Image.Resampling.LANCZOS)


# Controller
class App:
    """Own the Tk state. Only the worker reads Roblox and sends game input."""

    def __init__(self, root, diagnostics):
        self.root = root
        self.diagnostics = diagnostics
        self.christmas = threading.Event()
        self.update_state = 'ready'
        self.offer = None
        self.events = queue.SimpleQueue()
        self.hotkeys = queue.SimpleQueue()
        self.worker = None
        self.run = None
        self.stop = threading.Event()
        self.quit_hotkeys = threading.Event()
        self.status = tk.StringVar(root, value='Ready')
        self.options = dict(advanced=False, open_crates=True, auto_sell=False,
                            biome='Current spot', best_spot=False)
        self.bay_choices = set()
        self.paused = False
        self.caught = 0
        self.elapsed = '00:00:00'
        self.activity = []
        self.sale_progress = 0
        self.active_time = 0.
        self.last_tick = time.monotonic()
        root.title('Meowfishing Macro')
        if sys.platform == 'darwin':
            mac_backend.set_dock_icon()
        else:
            icon = Path(__file__).resolve().with_name('Meowfishing.ico')
            if icon.is_file():
                root.iconbitmap(default=str(icon))
        self.panel = Panel(root, self)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after_idle(self.dark_title)
        threading.Thread(target=self.listen_hotkeys, daemon=True).start()
        self.poll()

    @property
    def running(self):
        return self.worker is not None

    def dark_title(self):
        if sys.platform == 'darwin':
            return
        try:
            hwnd = int(self.root.wm_frame(), 0)
            dark = wt.BOOL(True)
            set_attribute = api(ct.WinDLL('dwmapi'), 'DwmSetWindowAttribute', ct.c_long,
                                wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD)
            if set_attribute(hwnd, 20, ct.byref(dark), ct.sizeof(dark)):
                set_attribute(hwnd, 19, ct.byref(dark), ct.sizeof(dark))
        except (OSError, AttributeError, ValueError, tk.TclError):
            pass

    def get(self, name):
        if name == 'christmas':
            return self.christmas.is_set()
        if name == 'ocean_side':
            return self.options['biome'] == 'Bay' or self.options['biome'] in self.bay_choices
        return self.options[name]

    def set(self, name, value):
        if name == 'christmas':
            if bool(value) != self.christmas.is_set():
                self.toggle_christmas()
            return
        if self.running and name != 'open_crates':
            return
        if name == 'ocean_side':
            area = self.options['biome']
            if area not in (*MAPPED_BAYS, 'Current spot'):
                return
            if value:
                self.bay_choices.add(area)
            else:
                self.bay_choices.discard(area)
        else:
            self.options[name] = value
        if name == 'auto_sell' and not value:
            self.sale_progress = 0
        if self.running:
            self.run.open_crates = value
        self.panel.refresh()

    def listen_hotkeys(self):
        if sys.platform == 'darwin':
            return mac_backend.listen_hotkeys(self)
        message = wt.MSG()
        hotkey_message = 0x0312
        keys = [key for key in (F8, F9) if register_hotkey(None, key, 0x4000, key)]
        if len(keys) < 2:
            self.events.put('A hotkey is in use. The GUI buttons are available.')
        try:
            while not self.quit_hotkeys.is_set():
                while peek_message(ct.byref(message), None, hotkey_message, hotkey_message, 1):
                    self.hotkeys.put(message.wParam)
                self.quit_hotkeys.wait(.012)
        finally:
            for key in keys:
                unregister_hotkey(None, key)

    def toggle_christmas(self):
        if self.christmas.is_set():
            self.christmas.clear()
        else:
            self.christmas.set()
        self.panel.refresh()

    def check_updates(self):
        if self.update_state not in ('checking', 'installing'):
            self._update_task()

    def update_clicked(self):
        if self.update_state != 'available':
            self.check_updates()
            return
        if self.running:
            messagebox.showinfo('Update Meowfishing',
                                'Press F9 to stop fishing before installing the update.', parent=self.root)
            return
        offer = self.offer
        if not messagebox.askyesno('Update Meowfishing',
                f'Install build {offer.tag} from GitHub?\n\n{update_check.SOURCE}\n\n'
                'This will replace the installed app and restart it with fishing stopped.',
                parent=self.root):
            return
        # A hotkey or another background check can arrive during the dialog.
        if not self.running and self.update_state == 'available' and self.offer == offer:
            self._update_task(offer)

    def _update_task(self, offer=None):
        # Only the Tk thread reads or changes controls. Network and setup
        # work never run on the capture loop or block the window.
        self.update_state = 'installing' if offer else 'checking'
        self.panel.refresh()
        results = self.events

        def work():
            try:
                value = update_check.install_update(offer) if offer else update_check.check_fork()
            except update_check.UpdateError as exc:
                results.put(('error', str(exc)))
            except Exception:
                results.put(('error', 'Could not complete the update. Please try again.'))
            else:
                results.put(('installed' if offer else 'checked', value))

        threading.Thread(target=work, daemon=True).start()

    def _finish_update(self, kind, value):
        installing = self.update_state == 'installing'
        if kind == 'installed':
            command, directory = value
            try:
                subprocess.Popen(command, cwd=directory)
            except OSError:
                messagebox.showerror('Update installed',
                    'Open the updated app from your Start menu or Applications folder.',
                    parent=self.root)
            self.update_state = 'current'
            self.close()
            return True
        self.offer = value if kind == 'checked' else None
        if kind == 'error':
            self.update_state = 'offline'
            if installing:
                messagebox.showerror('Update failed', value, parent=self.root)
        else:
            self.update_state = 'available' if self.offer else 'current'
        self.panel.refresh()
        # Keep one timer, including after a manual retry.
        if getattr(self, 'update_timer', None):
            self.root.after_cancel(self.update_timer)
        delay = 30 * 60 if kind == 'error' else 6 * 60 * 60
        self.update_timer = self.root.after(delay * 1000, self.check_updates)
        return False

    def start(self):
        if self.running or self.update_state == 'installing':
            return
        if sys.platform == 'darwin':
            message = mac_backend.check_permissions()
            if message:
                self.record(message)
                self.panel.refresh()
                return
        hwnd = roblox_window()
        if not hwnd:
            self.record('Open one Roblox game window first.')
            self.panel.refresh()
            return
        advanced = self.get('advanced')
        aim = (.5,.32)
        if foreground() != hwnd:
            focus(hwnd)
        elif not advanced:
            point = wt.POINT()
            try:
                l,t,right,bottom = bounds(hwnd)
            except RuntimeError as exc:
                self.record(str(exc))
                self.panel.refresh()
                return
            if get_cursor(ct.byref(point)):
                x,y = (point.x-l)/(right-l), (point.y-t)/(bottom-t)
                if .12 <= x <= .88 and .15 <= y <= .79:
                    aim = x,y
        self.stop.clear()
        run = FishingRun(hwnd, aim, self.stop, self.events.put, self.diagnostics, self.christmas)
        run.simple = not advanced
        run.fullscreen = run.approach = run.auto_aim = advanced
        if advanced:
            run.auto_sell = self.get('auto_sell')
            run.best_spot = self.get('best_spot') and run.auto_sell and supports_selling(self.get('biome'))
            run.open_crates = self.get('open_crates')
            run.select_shore(self.get('biome'), self.get('ocean_side'))
            run.sale_progress = self.sale_progress
        self.caught = 0
        self.active_time = 0.
        self.elapsed = '00:00:00'
        self.last_tick = time.monotonic()
        self.paused = False
        self.run = run
        self.worker = threading.Thread(target=run.run, daemon=True)
        self.record('Starting')
        self.worker.start()
        self.panel.refresh()

    def halt(self):
        if self.worker:
            self.stop.set()

    def close(self):
        if self.update_state == 'installing':
            messagebox.showinfo('Installing update',
                                'Meowfishing will restart when setup finishes.', parent=self.root)
            return
        self.halt()
        self.quit_hotkeys.set()
        if self.worker:
            self.worker.join()
        self.root.destroy()

    def record(self, message):
        if self.diagnostics:
            with (self.diagnostics / 'status.txt').open('a', encoding='utf-8') as log:
                log.write(message + '\n')
        count, separator, detail = message.partition('·')
        if count.startswith('Caught ') and count[7:].strip().isdigit():
            if separator:
                message = detail.strip()
            else:
                total = int(count[7:])
                self.caught = total
        self.paused = message.startswith('Paused')
        if self.status.get() == message:
            return False
        self.status.set(message)
        if message.startswith('Christmas mode · Waiting for') and self.activity:
            if self.activity[-1][1].startswith('Christmas mode · Waiting for'):
                self.activity.pop()
        self.activity.append((time.strftime('%H:%M:%S'), message))
        del self.activity[:-150]
        return True

    def tick(self):
        now = time.monotonic()
        if not self.paused:
            self.active_time += now - self.last_tick
        self.last_tick = now
        hours, seconds = divmod(int(self.active_time), 3600)
        minutes, seconds = divmod(seconds, 60)
        value = f'{hours:02d}:{minutes:02d}:{seconds:02d}'
        if value == self.elapsed:
            return False
        self.elapsed = value
        return True

    def poll(self):
        while not self.hotkeys.empty():
            key = self.hotkeys.get()
            if key == F9:
                self.halt()
            elif key == F8 and (current := foreground()) and current == roblox_window():
                self.start()
        refresh = self.running and not self.stop.is_set() and self.tick()
        finished = self.running and not self.worker.is_alive()
        while not self.events.empty():
            event = self.events.get()
            if isinstance(event, tuple):
                if self._finish_update(*event):
                    return
            elif self.record(event):
                refresh = True
        if self.running and self.run.auto_sell and self.sale_progress != self.run.sale_progress:
            self.sale_progress = self.run.sale_progress
            refresh = True
        if finished:
            self.worker = None
            self.run = None
            self.paused = False
            if self.stop.is_set() and not self.status.get().startswith('Stopped'):
                self.record('Stopped')
            refresh = True
        if refresh:
            self.panel.refresh()
        self.root.after(24, self.poll)


if __name__ == '__main__':
    diagnostics = (Path(sys.argv[1]) if len(sys.argv) > 1
                   and not sys.argv[1].startswith('-psn_') else None)
    if diagnostics:
        diagnostics.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        # Separate the macro from unrelated Python windows on the taskbar.
        ct.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Meowfishing.Macro')
    root = tk.Tk()
    app = App(root, diagnostics)
    if not diagnostics:
        app.update_timer = root.after(750, app.check_updates)
    root.mainloop()
