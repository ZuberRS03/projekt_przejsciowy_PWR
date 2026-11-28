"""Issue #21 — trenażer: demonstracyjne GUI na Windows (Tkinter + Pillow).

Start: python laptop/desktop_gui.py
Tryb bez urządzeń: python laptop/desktop_gui.py --demo

NIE uruchamiaj równolegle integrated_receiver.py: oba korzystają z UDP 5000
oraz tej samej kolejki ZeroMQ PULL. GUI jest pełnoprawnym odbiornikiem.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageTk, ImageEnhance

from gui_backend import GuiBackend, GalleryEvent
from video_stream import FramePixels

BG = '#0b1321'
PANEL = '#111d30'
PANEL2 = '#182841'
BORDER = '#273953'
FG = '#e8eef8'
MUTED = '#9cacc6'
TEAL = '#45d5c6'
ORANGE = '#f3bd76'
RED = '#f07879'
FONT = 'Segoe UI'


class TelemetryWindow:
    """Opcjonalny terminal. Dane tekstowe trafiaja do UI tylko przy otwartym oknie.

    Nie wyswietlamy binarnych pikseli: VIDEO pokazuje metadane kazdej klatki,
    IMU surowe 6x int16 i timestamp. Pelny zapis sesji pozostaje w CSV #23.
    """

    CATEGORIES = ('IMU', 'SHOT', 'SYNC', 'STATUS', 'VIDEO', 'UDP', 'MATCH', 'EVENT')
    COLORS = {'IMU': '#d7e6ff', 'SHOT': '#f3bd76', 'SYNC': '#45d5c6',
              'STATUS': '#b3e1a3', 'VIDEO': '#a5b6d7', 'UDP': '#768cae',
              'MATCH': '#f6c7e9', 'EVENT': '#f0d7b4'}

    def __init__(self, parent: tk.Tk, backend: GuiBackend, on_close):
        self.backend = backend
        self.on_close = on_close
        self.window = tk.Toplevel(parent, bg=BG)
        self.window.title('Trenażer — terminal danych na żywo [F6]')
        self.window.geometry('1120x650')
        self.window.minsize(720, 400)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.paused = tk.BooleanVar(value=False)
        self.follow = tk.BooleanVar(value=True)
        self.categories = {}
        self._dropped_seen = backend.trace_dropped

        toolbar = tk.Frame(self.window, bg=PANEL)
        toolbar.pack(fill='x', padx=9, pady=(9, 0))
        tk.Label(toolbar, text='Terminal surowych danych', bg=PANEL, fg=FG,
                 font=(FONT, 12, 'bold')).pack(side='left', padx=8, pady=9)
        tk.Checkbutton(toolbar, text='Pauza podglądu', variable=self.paused,
                       bg=PANEL, fg=FG, selectcolor=PANEL2,
                       activebackground=PANEL).pack(side='left', padx=14)
        tk.Checkbutton(toolbar, text='Przewijaj automatycznie', variable=self.follow,
                       bg=PANEL, fg=FG, selectcolor=PANEL2,
                       activebackground=PANEL).pack(side='left')
        tk.Button(toolbar, text='Wyczyść terminal', command=self.clear,
                  bg=PANEL2, fg=FG, relief='flat').pack(side='right', padx=8)

        filters = tk.Frame(self.window, bg=PANEL)
        filters.pack(fill='x', padx=9, pady=(2, 8))
        tk.Label(filters, text='Filtry:', fg=MUTED, bg=PANEL).pack(side='left', padx=8)
        for category in self.CATEGORIES:
            var = tk.BooleanVar(value=category in backend.trace_types)
            self.categories[category] = var
            tk.Checkbutton(filters, text=category, variable=var,
                           command=self._update_filters, bg=PANEL, fg=self.COLORS[category],
                           selectcolor=PANEL2, activebackground=PANEL,
                           font=('Consolas', 9)).pack(side='left', padx=5)

        area = tk.Frame(self.window, bg=BG)
        area.pack(fill='both', expand=True, padx=9, pady=(0, 7))
        self.text = tk.Text(area, bg='#070d18', fg=FG, insertbackground=FG,
                            font=('Consolas', 9), relief='flat', wrap='none', state='disabled')
        scroll_y = tk.Scrollbar(area, orient='vertical', command=self.text.yview)
        scroll_x = tk.Scrollbar(area, orient='horizontal', command=self.text.xview)
        self.text.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        self.text.grid(row=0, column=0, sticky='nsew')
        scroll_y.grid(row=0, column=1, sticky='ns')
        scroll_x.grid(row=1, column=0, sticky='ew')
        area.grid_rowconfigure(0, weight=1)
        area.grid_columnconfigure(0, weight=1)
        for category, color in self.COLORS.items():
            self.text.tag_configure(category, foreground=color)
        self.info = tk.Label(self.window, bg=BG, fg=MUTED,
                             text='LIVE • IMU: surowe int16 • VIDEO: metadane (bez binarnych pikseli)',
                             font=(FONT, 9), anchor='w')
        self.info.pack(fill='x', padx=12, pady=(0, 8))
        backend.trace_lines.clear()
        backend.trace_dropped = 0
        backend.trace_enabled = True
        self.window.after(100, self._tick)

    def _update_filters(self):
        self.backend.trace_types = {category for category, var in self.categories.items() if var.get()}

    def _append(self, category: str, line: str) -> None:
        self.text.insert('end', line + '\n', category if category in self.COLORS else ())

    def clear(self):
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.configure(state='disabled')
        self.backend.trace_lines.clear()
        self.backend.trace_dropped = 0
        self._dropped_seen = 0

    def _tick(self):
        if not self.window.winfo_exists():
            return
        if not self.paused.get():
            lines = []
            for _ in range(500):  # limit jednej aktualizacji; nie blokuj GUI
                if not self.backend.trace_lines:
                    break
                lines.append(self.backend.trace_lines.popleft())
            dropped = self.backend.trace_dropped - self._dropped_seen
            self._dropped_seen = self.backend.trace_dropped
            if dropped or lines:
                self.text.configure(state='normal')
                if dropped:
                    self._append('EVENT', f'[TERMINAL] Bufor przepełniony; pominięto {dropped} linii podglądu')
                for category, line in lines:
                    self._append(category, line)
                n = int(self.text.index('end-1c').split('.')[0])
                if n > 7000:
                    self.text.delete('1.0', f'{n - 5500}.0')
                if self.follow.get():
                    self.text.see('end')
                self.text.configure(state='disabled')
        self.info.configure(text=('PAUZA' if self.paused.get() else 'LIVE') +
                            ' • IMU: surowe int16 • VIDEO: każda klatka (metadane)' +
                            f' • w buforze: {len(self.backend.trace_lines)}')
        self.window.after(100, self._tick)

    def close(self):
        self.backend.trace_enabled = False
        self.backend.trace_lines.clear()
        self.window.destroy()
        self.on_close()


class DashboardApp:
    def __init__(self, root: tk.Tk, backend: GuiBackend):
        self.root, self.backend = root, backend
        self.root.title('Trenażer strzelecki — GUI demonstracyjne (#21)')
        self.root.geometry('1380x820')
        self.root.minsize(1000, 650)
        self.root.configure(bg=BG)
        self.closing = False
        self.displayed: FramePixels | None = None
        self.last_display_seq: int | None = None
        self.last_gallery_keys: tuple = ()
        self._last_frame_image = None
        self._gallery_images = [None, None]
        self._tick_count = 0
        self.terminal_window: TelemetryWindow | None = None
        self._preview_dirty = False
        self.brightness_var = tk.DoubleVar(value=1.0)
        self.contrast_var = tk.DoubleVar(value=1.0)
        self.brightness_var.trace_add('write', self._preview_setting_changed)
        self.contrast_var.trace_add('write', self._preview_setting_changed)
        self.name_var = tk.StringVar(value='test_gui')
        self.recording_var = tk.StringVar(value='NIE NAGRYWAM')
        self._build_ui()
        self.root.protocol('WM_DELETE_WINDOW', self._close)
        self.root.bind('<F9>', lambda _: self._mark_frame())
        self.root.bind('<F5>', lambda _: self._diagnose())
        self.root.bind('<F6>', lambda _: self._open_terminal())
        self.root.after(30, self._tick)

    def _label(self, parent, text='', *, size=10, bold=False, color=FG,
               background=None, **kw):
        return tk.Label(parent, text=text, fg=color, bg=background or parent['bg'],
                        font=(FONT, size, 'bold' if bold else 'normal'), **kw)

    def _button(self, parent, text, command, *, accent=False, disabled=False):
        btn = tk.Button(parent, text=text, command=command, relief='flat',
                        bg=TEAL if accent else PANEL2,
                        fg=BG if accent else FG, activebackground='#4ee8d7' if accent else BORDER,
                        activeforeground=BG if accent else FG,
                        font=(FONT, 10, 'bold'), padx=13, pady=10, bd=0,
                        cursor='hand2', anchor='w')
        btn.pack(fill='x', pady=(0, 9))
        if disabled:
            btn.configure(state='disabled')
        return btn

    def _build_ui(self):
        top = tk.Frame(self.root, bg=BG, height=72)
        top.pack(fill='x')
        top.pack_propagate(False)
        self._label(top, 'TRENAŻER STRZELECKI', size=18, bold=True).pack(side='left', padx=22, pady=18)
        self._label(top, 'Panel demonstracyjny • ESP32 + Raspberry Pi',
                    size=10, color=MUTED).pack(side='left', pady=24)
        self.record_badge = self._label(top, self.recording_var.get(), size=10,
                                        bold=True, color=ORANGE)
        self.record_badge.pack(side='right', padx=22)
        self.recording_var.trace_add('write', self._update_record_badge)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill='both', expand=True, padx=14, pady=(0, 14))
        body.grid_columnconfigure(0, minsize=196)
        body.grid_columnconfigure(1, weight=1)
        body.grid_columnconfigure(2, minsize=276)
        body.grid_rowconfigure(0, weight=3)
        body.grid_rowconfigure(1, weight=1)

        # LEFT: local controls, never hidden remote restarts.
        left = tk.Frame(body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        left.grid(row=0, column=0, rowspan=2, sticky='nsew', padx=(0, 12))
        self._label(left, 'NARZĘDZIA', size=12, bold=True).pack(anchor='w', padx=14, pady=(18, 12))
        self._label(left, 'Nazwa sesji', size=9, color=MUTED).pack(anchor='w', padx=14)
        entry = tk.Entry(left, textvariable=self.name_var, bg=PANEL2, fg=FG,
                         insertbackground=FG, relief='flat', font=(FONT, 10))
        entry.pack(fill='x', padx=13, pady=(5, 14), ipady=7)
        toolbar = tk.Frame(left, bg=PANEL)
        toolbar.pack(fill='x', padx=12)
        self.session_btn = self._button(toolbar, '●  Rozpocznij sesję', self._toggle_session, accent=True)
        self._button(toolbar, '◎  Symulowany strzał  [F9]', self._mark_frame)
        self._button(toolbar, '↺  Reset synchronizacji', self._reset_sync)
        self._button(toolbar, '✓  Diagnostyka  [F5]', self._diagnose)
        self._button(toolbar, '>_  Terminal danych  [F6]', self._open_terminal)
        self._button(toolbar, '▣  Eksport ostatniej sesji', self._export)
        self._button(toolbar, '×  Wyczyść widok', self._clear_view)
        sep = tk.Frame(left, height=1, bg=BORDER)
        sep.pack(fill='x', padx=13, pady=15)
        self._label(left, 'Zasady działania', size=10, bold=True).pack(anchor='w', padx=14)
        instructions = ('• Reset dotyczy tylko laptopa.\n'
                        '• F9: znacznik klatki bez spustu.\n'
                        '• F6: pełne dane liczbowe i metadane.\n'
                        '• Kliknięcie i RPi mają różne zegary.')
        self._label(left, instructions, size=9, color=MUTED, justify='left',
                    wraplength=176).pack(anchor='w', padx=14, pady=12)

        # CENTER: live camera image and stream description.
        center = tk.Frame(body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        center.grid(row=0, column=1, sticky='nsew', padx=(0, 12))
        hdr = tk.Frame(center, bg=PANEL)
        hdr.pack(fill='x', padx=13, pady=10)
        self._label(hdr, 'KAMERA — PODGLĄD NA ŻYWO', size=11, bold=True).pack(side='left')
        self.frame_num = self._label(hdr, 'czekam na klatki', size=9, color=MUTED)
        self.frame_num.pack(side='right')
        self.camera_view = tk.Label(center, text='Oczekiwanie na strumień wideo…',
                                    font=(FONT, 13), fg=MUTED, bg='#070d18')
        self.camera_view.pack(fill='both', expand=True, padx=13, pady=(0, 4))
        self.camera_view.bind('<Button-1>', lambda _: self._mark_frame())
        photo_controls = tk.Frame(center, bg=PANEL)
        photo_controls.pack(fill='x', padx=13, pady=(0, 10))
        self._label(photo_controls, 'Jasność podglądu', size=9, color=MUTED).pack(side='left')
        self.bright_slider = tk.Scale(photo_controls, from_=1.0, to=5.0, resolution=0.25,
                                      orient='horizontal', variable=self.brightness_var,
                                      showvalue=True, length=175, bg=PANEL, fg=FG,
                                      troughcolor=PANEL2, highlightthickness=0,
                                      activebackground=TEAL)
        self.bright_slider.pack(side='left', padx=(6, 20))
        self._label(photo_controls, 'Kontrast', size=9, color=MUTED).pack(side='left')
        self.contrast_slider = tk.Scale(photo_controls, from_=0.5, to=3.0, resolution=0.25,
                                        orient='horizontal', variable=self.contrast_var,
                                        showvalue=True, length=150, bg=PANEL, fg=FG,
                                        troughcolor=PANEL2, highlightthickness=0,
                                        activebackground=TEAL)
        self.contrast_slider.pack(side='left', padx=6)
        self._label(photo_controls, 'Tylko obraz w GUI', size=8, color=MUTED).pack(side='right')

        # RIGHT: last two captured shots/markers, plus status.
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=2, sticky='nsew')
        right.grid_rowconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        self.shot_views = []
        for idx in range(2):
            card = tk.Frame(right, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=idx, column=0, sticky='nsew', pady=(0, 10))
            name = self._label(card, f'{"OSTATNI" if idx==0 else "POPRZEDNI"} STRZAŁ / MARKER',
                               size=10, bold=True)
            name.pack(anchor='w', padx=10, pady=(9, 5))
            img = tk.Label(card, text='Brak zdarzeń', fg=MUTED, bg='#070d18')
            img.pack(fill='both', expand=True, padx=10)
            meta = self._label(card, '—', color=MUTED, size=9, anchor='w')
            meta.pack(fill='x', padx=10, pady=8)
            self.shot_views.append((img, meta))

        # BOTTOM: event feed + diagnostics.
        feed = tk.Frame(body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        feed.grid(row=1, column=1, sticky='nsew', padx=(0, 12), pady=(2, 0))
        self._label(feed, 'STRUMIEŃ ZDARZEŃ', size=11, bold=True).pack(anchor='w', padx=13, pady=(9, 4))
        self.log_box = tk.Text(feed, bg='#0d192a', fg=FG, insertbackground=FG,
                               font=('Consolas', 9), relief='flat', wrap='word',
                               state='disabled', height=7, borderwidth=0)
        self.log_box.pack(fill='both', expand=True, padx=12, pady=(0, 12))
        status = tk.Frame(body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        status.grid(row=1, column=2, sticky='nsew', pady=(2, 0))
        self._label(status, 'STATUS SYSTEMU', size=11, bold=True).pack(anchor='w', padx=13, pady=(9, 8))
        self.status_fields = {}
        for key, title in [('esp','ESP32'), ('rpi','Raspberry Pi'), ('sync','Synchronizacja'),
                           ('fps','Kamera FPS'), ('rssi','Wi-Fi RSSI'), ('overruns','IMU overruns')]:
            line = tk.Frame(status, bg=PANEL)
            line.pack(fill='x', padx=13, pady=2)
            self._label(line, title, size=9, color=MUTED).pack(side='left')
            value = self._label(line, '—', size=9, bold=True)
            value.pack(side='right')
            self.status_fields[key] = value

    def _preview_setting_changed(self, *_):
        self._preview_dirty = True

    def _open_terminal(self):
        if self.terminal_window and self.terminal_window.window.winfo_exists():
            self.terminal_window.window.lift()
            self.terminal_window.window.focus_set()
            return
        self.terminal_window = TelemetryWindow(self.root, self.backend,
                                                 lambda: setattr(self, 'terminal_window', None))

    def _update_record_badge(self, *_):
        self.record_badge.configure(text=self.recording_var.get(),
                                    fg=TEAL if self.backend.recorder else ORANGE)

    def _log(self, line: str):
        self.log_box.configure(state='normal')
        self.log_box.insert('end', line + '\n')
        line_count = int(self.log_box.index('end-1c').split('.')[0])
        if line_count > 240:
            self.log_box.delete('1.0', '50.0')
        self.log_box.see('end')
        self.log_box.configure(state='disabled')

    def _toggle_session(self):
        try:
            if self.backend.recorder:
                path = self.backend.stop_recording()
                self.recording_var.set('NIE NAGRYWAM')
                self.session_btn.configure(text='●  Rozpocznij sesję')
                messagebox.showinfo('Sesja zapisana', f'Zapis zakończony:\n{path}')
            else:
                path = self.backend.start_recording(self.name_var.get().strip())
                self.recording_var.set('● NAGRYWANIE')
                self.session_btn.configure(text='■  Zakończ sesję')
        except Exception as exc:
            messagebox.showerror('Błąd sesji', str(exc))

    def _mark_frame(self):
        self.backend.mark_frame(self.displayed)
        self._refresh_gallery(force=True)

    def _reset_sync(self):
        if not self.backend.demo and not messagebox.askyesno(
                'Reset synchronizacji', 'Wyzerować lokalny model zegara na laptopie?\n'
                'ESP32 i kamera będą działać dalej. READY wróci po zebraniu nowych raportów.'):
            return
        self.backend.reset_sync()

    def _diagnose(self):
        d = self.backend.diagnostics()
        self.backend._log('DIAGNOSTYKA: ESP=' + d['esp'] + ', RPi=' + d['rpi']
                          + ', SYNC=' + d['sync'] + ', FPS=' + d['fps']
                          + ', SHOT=' + d['shots'] + ', klatki=' + d['frames'])

    def _export(self):
        try:
            path = self.backend.export_last()
            messagebox.showinfo('Eksport gotowy', f'Zapisano archiwum:\n{path}')
        except Exception as exc:
            messagebox.showwarning('Eksport sesji', str(exc))

    def _clear_view(self):
        self.backend.gallery.clear()
        self.last_gallery_keys = ()
        for img, meta in self.shot_views:
            img.configure(image='', text='Brak zdarzeń')
            meta.configure(text='—')
        self._gallery_images = [None, None]
        self.log_box.configure(state='normal')
        self.log_box.delete('1.0', 'end')
        self.log_box.configure(state='disabled')
        self.backend._log('Wyczyszczono widok (bez resetowania odbioru ani licznikow)')

    @staticmethod
    def _prepare_image(frame: FramePixels, target_w: int, target_h: int,
                       brightness: float = 1.0, contrast: float = 1.0) -> ImageTk.PhotoImage:
        image = Image.frombytes('L', (frame.frame.width, frame.frame.height), frame.pixels)
        # Wyłącznie wygląd obrazu w GUI: oryginalne piksele i timestampy zostają bez zmian.
        if abs(brightness - 1.0) > 0.001:
            image = ImageEnhance.Brightness(image).enhance(brightness)
        if abs(contrast - 1.0) > 0.001:
            image = ImageEnhance.Contrast(image).enhance(contrast)
        image = image.convert('RGB')
        factor = min(max(2, target_w) / image.width, max(2, target_h) / image.height)
        resized = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
        image = image.resize(resized, Image.Resampling.BILINEAR)
        canvas = Image.new('RGB', (max(2, target_w), max(2, target_h)), '#070d18')
        pos = ((canvas.width - image.width)//2, (canvas.height - image.height)//2)
        canvas.paste(image, pos)
        return ImageTk.PhotoImage(canvas)

    def _refresh_camera(self):
        snapshot = self.backend.latest_image()
        if snapshot is None or (snapshot.frame.frame_seq == self.last_display_seq and not self._preview_dirty):
            return
        w = max(100, self.camera_view.winfo_width() - 8)
        h = max(100, self.camera_view.winfo_height() - 8)
        try:
            photo = self._prepare_image(snapshot, w, h, self.brightness_var.get(), self.contrast_var.get())
        except ValueError as exc:
            self.backend._log(f'Blad obrazu: {exc}')
            return
        self.camera_view.configure(image=photo, text='')
        self._last_frame_image = photo
        self.displayed = snapshot
        self.last_display_seq = snapshot.frame.frame_seq
        self.frame_num.configure(text=f'#{snapshot.frame.frame_seq} • '
                                  f'{snapshot.frame.width}×{snapshot.frame.height} • '
                                  f't_RPi={snapshot.frame.t_center_ns(self.backend.calibration_ns)} ns')

    def _refresh_gallery(self, force: bool = False):
        items = list(self.backend.gallery)[:2]
        keys = tuple((item.kind, item.title, item.frame.frame_seq if item.frame else -1)
                     for item in items)
        if keys == self.last_gallery_keys and not force:
            return
        self.last_gallery_keys = keys
        for i, (view, info) in enumerate(self.shot_views):
            if i >= len(items):
                view.configure(image='', text='Brak zdarzeń')
                self._gallery_images[i] = None
                info.configure(text='—')
                continue
            item = items[i]
            info.configure(text=f'{item.title}  |  {item.info}', wraplength=245)
            if item.picture is None:
                view.configure(image='', text='Brak obrazu dla tej klatki')
                self._gallery_images[i] = None
                continue
            photo = self._prepare_image(item.picture, max(120, view.winfo_width()-8),
                                        max(90, view.winfo_height()-8),
                                        self.brightness_var.get(), self.contrast_var.get())
            self._gallery_images[i] = photo
            view.configure(image=photo, text='')

    def _refresh_status(self):
        d = self.backend.diagnostics()
        for key, widget in self.status_fields.items():
            value = d.get(key, '—')
            color = (TEAL if value in ('ONLINE', 'READY') else
                     ORANGE if value in ('WAITING', 'DEMO') else
                     RED if value in ('BRAK DANYCH', 'BRAK WIDEO') else FG)
            widget.configure(text=value, fg=color)

    def _tick(self):
        if self.closing:
            return
        try:
            self.backend.poll()
            while self.backend.messages:
                self._log(self.backend.messages.popleft())
            self._tick_count += 1
            if self._tick_count % 2 == 0:
                self._refresh_camera()
                self._refresh_gallery(force=self._preview_dirty)
                self._preview_dirty = False
            if self._tick_count % 12 == 0:
                self._refresh_status()
        except Exception as exc:
            self._log('BLAD GUI: ' + str(exc))
        self.root.after(30, self._tick)

    def _close(self):
        if self.closing:
            return
        self.closing = True
        if self.terminal_window is not None:
            self.terminal_window.close()
        try:
            self.backend.close()
        except Exception as exc:
            messagebox.showerror('Błąd zamykania', str(exc))
        self.root.destroy()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='0.0.0.0')
    p.add_argument('--port', type=int, default=5000)
    p.add_argument('--video', default='tcp://192.168.50.10:5555')
    p.add_argument('--sessions-dir', default='laptop/sessions')
    p.add_argument('--calibration-ns', type=int, default=0)
    p.add_argument('--demo', action='store_true', help='Sztuczny obraz, brak polaczenia z RPi/ESP32')
    args = p.parse_args()
    backend = GuiBackend(host=args.host, port=args.port, video_endpoint=args.video,
                         sessions_dir=args.sessions_dir,
                         calibration_ns=args.calibration_ns, demo=args.demo)
    try:
        backend.start()
    except (OSError, ImportError) as exc:
        raise SystemExit(f'Nie mozna uruchomic GUI: {exc}\n'
                         'Sprawdz UDP 5000, urzadzenia i pyzmq.') from exc
    root = tk.Tk()
    DashboardApp(root, backend)
    root.mainloop()


if __name__ == '__main__':
    main()
