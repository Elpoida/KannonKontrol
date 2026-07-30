#!/usr/bin/env python3
import subprocess
import os
import threading
import json
import logging
import signal
import glob
from pathlib import Path

import re

import customtkinter

CONFIG_DIR = Path.home() / ".config" / "kannonkontrol"
CACHE_DIR = Path.home() / ".cache" / "kannonkontrol"
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CACHE_DIR / "kannonkontrol.log"

CACHE_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("kannonkontrol")
log.info("=== KannonKontrol started ===")


class CameraControl:
    def __init__(self, root):
        self.root = root
        self.root.title("KannonKontrol")
        self.root.geometry("440x400")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.ffmpeg_proc = None
        self.gphoto2_proc = None
        self.is_stopping = False
        self.modprobe_loaded = False
        self.camera_polling = False

        self.config = self.load_config()
        self.setup_ui()
        self._default_label_color = tuple(
            customtkinter.ThemeManager.theme["CTkLabel"]["text_color"]
        )

        theme = self.config.get("theme", "dark")
        customtkinter.set_appearance_mode(theme)
        self.theme_switch.select() if theme == "dark" else self.theme_switch.deselect()

        self.root.after(100, self.refresh_devices)
        self.root.after(500, self.detect_camera)
        self.root.after(3000, self._start_hotplug_polling)

    def setup_ui(self):
        top_frame = customtkinter.CTkFrame(self.root, fg_color="transparent")
        top_frame.pack(fill="x", padx=15, pady=(10, 0))
        self.theme_switch = customtkinter.CTkSwitch(
            top_frame, text="Dark Mode", command=self.toggle_theme,
        )
        self.theme_switch.pack(side="right")

        customtkinter.CTkLabel(
            self.root, text="KannonKontrol",
            font=customtkinter.CTkFont(size=28, weight="bold"),
        ).pack(pady=(20, 0))

        customtkinter.CTkLabel(
            self.root, text="Use your camera as a webcam",
            font=customtkinter.CTkFont(size=13),
        ).pack(pady=(0, 25))

        dev_frame = customtkinter.CTkFrame(self.root)
        dev_frame.pack(fill="x", padx=25, pady=6)

        customtkinter.CTkLabel(
            dev_frame, text="Video Device:",
            font=customtkinter.CTkFont(size=13),
        ).pack(side="left", padx=(12, 8))

        self.device_var = customtkinter.StringVar(value="video2")
        self.device_menu = customtkinter.CTkOptionMenu(
            dev_frame, variable=self.device_var, values=["scanning..."],
            width=160, dynamic_resizing=False,
            command=self._on_device_changed,
        )
        self.device_menu.pack(side="left", fill="x", expand=True)

        refresh_btn = customtkinter.CTkButton(
            dev_frame, text="↻", width=34, height=28,
            command=self.refresh_devices,
            fg_color="#ff0000", hover_color="#cc0000",
            font=customtkinter.CTkFont(size=16),
        )
        refresh_btn.pack(side="right", padx=(6, 10))

        self.device_info_label = customtkinter.CTkLabel(
            self.root, text="", font=customtkinter.CTkFont(size=11),
            text_color="gray", anchor="w",
        )
        self.device_info_label.pack(fill="x", padx=37, pady=(0, 2))

        cam_frame = customtkinter.CTkFrame(self.root)
        cam_frame.pack(fill="x", padx=25, pady=6)

        customtkinter.CTkLabel(
            cam_frame, text="Camera:",
            font=customtkinter.CTkFont(size=13),
        ).pack(side="left", padx=(12, 8))

        self.camera_label = customtkinter.CTkLabel(
            cam_frame, text="Scanning...",
            font=customtkinter.CTkFont(size=13),
        )
        self.camera_label.pack(side="left", fill="x", expand=True)

        btn_frame = customtkinter.CTkFrame(self.root, fg_color="transparent")
        btn_frame.pack(pady=28)

        self.start_btn = customtkinter.CTkButton(
            btn_frame, text="\u25b6  Start Camera", command=self.start_camera,
            fg_color="#217844", hover_color="#1a6034",
            height=44, width=180,
            font=customtkinter.CTkFont(size=14, weight="bold"),
        )
        self.start_btn.pack(side="left", padx=8)

        self.stop_btn = customtkinter.CTkButton(
            btn_frame, text="\u25a0  Stop Camera", command=self.stop_camera,
            fg_color="#ff7f2a", hover_color="#d46a20",
            height=44, width=180,
            font=customtkinter.CTkFont(size=14, weight="bold"),
            state="disabled",
        )
        self.stop_btn.pack(side="left", padx=8)

        self.status_label = customtkinter.CTkLabel(
            self.root, text="Ready",
            font=customtkinter.CTkFont(size=13),
        )
        self.status_label.pack(pady=5)

        customtkinter.CTkLabel(
            self.root, text="Requires gphoto2, ffmpeg, v4l2loopback",
            font=customtkinter.CTkFont(size=10),
            text_color="gray",
        ).pack(side="bottom", pady=10)

    def toggle_theme(self):
        mode = "dark" if self.theme_switch.get() == 1 else "light"
        customtkinter.set_appearance_mode(mode)
        self.config["theme"] = mode
        self.save_config()

    def refresh_devices(self):
        try:
            paths = glob.glob("/dev/video*")
            nums = []
            for p in paths:
                name = os.path.basename(p)
                suffix = name[5:]
                if suffix.isdigit():
                    nums.append((int(suffix), name))
            devices = [name for _, name in sorted(nums)]
            if not devices:
                devices = ["video0", "video1", "video2", "video3"]
        except Exception:
            log.warning("Device scan failed, using defaults")
            devices = ["video0", "video1", "video2", "video3"]

        self.device_menu.configure(values=devices)
        saved = self.config.get("device")
        if saved and saved in devices:
            self.device_var.set(saved)
        elif self.device_var.get() not in devices:
            self.device_var.set(devices[0])
        self.root.update_idletasks()
        self.update_device_info()

    # ── Camera detection (manual) ──

    def detect_camera(self):
        def _run():
            try:
                result = subprocess.run(
                    ["gphoto2", "--auto-detect"],
                    capture_output=True, text=True, timeout=10,
                )
                model = self._parse_auto_detect(result.stdout)
                if model:
                    self._set_camera_text(model, None)
                else:
                    self._set_camera_text("No camera detected", "#e74c3c")
            except FileNotFoundError:
                self._set_camera_text("gphoto2 not found", "#e74c3c")
            except subprocess.TimeoutExpired:
                self._set_camera_text("Detection timed out", "#f39c12")
            except Exception as e:
                log.error(f"Camera detection error: {e}")
                self._set_camera_text("Detection failed", "#e74c3c")

        threading.Thread(target=_run, daemon=True).start()

    def _parse_auto_detect(self, output):
        output = output.strip()
        if not output:
            return None
        lines = [l.strip() for l in output.split("\n") if l.strip()]
        camera_lines = [
            l for l in lines
            if not any(kw in l for kw in ("Model", "Port", "---"))
        ]
        if camera_lines:
            return re.split(r"\s{2,}", camera_lines[0].strip())[0]
        return None

    def _set_camera_text(self, text, color):
        self.root.after(0, lambda: self.camera_label.configure(
            text=text, text_color=color or self._default_label_color,
        ))

    # ── USB hotplug polling ──

    def _start_hotplug_polling(self):
        self.camera_polling = True
        threading.Thread(target=self._poll_camera, daemon=True).start()

    def _poll_camera(self):
        last_model = None
        while self.camera_polling:
            try:
                result = subprocess.run(
                    ["gphoto2", "--auto-detect"],
                    capture_output=True, text=True, timeout=8,
                )
                model = self._parse_auto_detect(result.stdout)
                if model != last_model:
                    last_model = model
                    if model:
                        self._set_camera_text(model, None)
                    else:
                        self._set_camera_text("No camera detected", "#e74c3c")
            except FileNotFoundError:
                self._set_camera_text("gphoto2 not installed", "#e74c3c")
            except Exception:
                pass
            time.sleep(3)

    def _stop_hotplug_polling(self):
        self.camera_polling = False

    # ── Device info ──

    def get_device_info(self, dev):
        try:
            path = f"/sys/class/video4linux/{dev}/name"
            return Path(path).read_text().strip()
        except Exception:
            return ""

    def _on_device_changed(self, choice):
        self.update_device_info()

    def update_device_info(self):
        dev = self.device_var.get()
        info = self.get_device_info(dev)
        self.device_info_label.configure(text=info)

    def start_camera(self):
        self.is_stopping = False
        device = self.device_var.get()
        device_path = f"/dev/{device}"
        log.info(f"Starting camera on {device_path}")

        self.set_status("Connecting...", "#f39c12")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")

        try:
            lsmod = subprocess.run(["lsmod"], capture_output=True, text=True)
            if "v4l2loopback" not in lsmod.stdout:
                subprocess.run(
                    ["sudo", "-n", "modprobe", "v4l2loopback",
                     "exclusive_caps=1", "card_label=KannonKontrol"],
                    check=True, timeout=15,
                )
                self.modprobe_loaded = True
                log.info("v4l2loopback module loaded")
            else:
                self.modprobe_loaded = False

            subprocess.run(["pkill", "-f", "gphoto2"],
                           stderr=subprocess.DEVNULL)

            self.gphoto2_proc = subprocess.Popen(
                ["gphoto2", "--stdout", "--capture-movie"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self.ffmpeg_proc = subprocess.Popen(
                ["ffmpeg", "-i", "-", "-vcodec", "rawvideo",
                 "-pix_fmt", "yuv420p", "-threads", "0",
                 "-f", "v4l2", device_path],
                stdin=self.gphoto2_proc.stdout,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                bufsize=1, start_new_session=True,
            )
            self.gphoto2_proc.stdout.close()

            self.config["device"] = device
            self.save_config()

            threading.Thread(target=self._monitor,
                             args=(self.ffmpeg_proc,),
                             daemon=True).start()

        except subprocess.CalledProcessError:
            self.set_status("v4l2loopback error: check sudoers", "#e74c3c")
            self._stop_cleanup()
            log.error("modprobe failed \u2014 sudo may need NOPASSWD config")
        except FileNotFoundError as e:
            self.set_status(f"{e.filename or 'Tool'} not found", "#e74c3c")
            self._stop_cleanup()
        except Exception as e:
            self.set_status(f"Error: {e}", "#e74c3c")
            self._stop_cleanup()
            log.exception("Start error")

    def stop_camera(self):
        self.is_stopping = True
        self.set_status("Stopping...", "#f39c12")
        self.stop_btn.configure(state="disabled")
        self._kill_processes()
        self._cleanup_module()
        self.reset_ui("Stopped", "gray")

    def _kill_processes(self):
        ffmpeg, gphoto2 = self.ffmpeg_proc, self.gphoto2_proc
        self.ffmpeg_proc = None
        self.gphoto2_proc = None
        for proc in (ffmpeg, gphoto2):
            if proc and proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError, AttributeError):
                    pass

    def _stop_cleanup(self):
        self.gphoto2_proc = None
        self.ffmpeg_proc = None
        self.modprobe_loaded = False
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def _cleanup_module(self):
        if self.modprobe_loaded:
            try:
                subprocess.run(
                    ["sudo", "-n", "modprobe", "-r", "v4l2loopback"],
                    timeout=15, stderr=subprocess.DEVNULL,
                )
                log.info("v4l2loopback module unloaded")
            except Exception as e:
                log.warning(f"Failed to unload v4l2loopback: {e}")
            self.modprobe_loaded = False

    def reset_ui(self, status_text="Ready", status_color="gray"):
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.set_status(status_text, status_color)

    def _monitor(self, proc):
        found_success = False
        try:
            for raw in iter(proc.stderr.readline, b""):
                if self.is_stopping:
                    return
                line = raw.decode(errors="replace").lower()
                if ("conversion failed" in line or
                    "could not write header" in line or
                    "device or resource busy" in line):
                    self.root.after(0, self.handle_failure)
                    return
                if not found_success and ("output #0" in line or "frame=" in line):
                    found_success = True
                    self.root.after(0, self._on_success)
        except ValueError:
            pass
        if not self.is_stopping:
            ret = proc.poll()
            if ret is not None and ret != 0:
                self.root.after(0, self.handle_failure)

    def handle_failure(self):
        if not self.is_stopping:
            device = self.device_var.get()
            self.set_status(f"Error: could not start on {device}", "#e74c3c")
            self.is_stopping = True
            self._kill_processes()
            self._cleanup_module()
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            log.error(f"Pipeline failed on {device}")

    def _on_success(self):
        device = self.device_var.get()
        self.set_status(f"Running on {device} \u2713", "#2ecc71")
        log.info(f"Pipeline running on {device}")

    def set_status(self, text, color=None):
        kwargs = {"text": text}
        if color:
            kwargs["text_color"] = color
        self.status_label.configure(**kwargs)

    def load_config(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if CONFIG_FILE.exists():
            try:
                return json.loads(CONFIG_FILE.read_text())
            except Exception as e:
                log.warning(f"Failed to load config: {e}")
        return {}

    def save_config(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            CONFIG_FILE.write_text(json.dumps(self.config, indent=2))
        except Exception as e:
            log.warning(f"Failed to save config: {e}")

    def on_closing(self):
        self._stop_hotplug_polling()
        if self.ffmpeg_proc or self.gphoto2_proc:
            self.is_stopping = True
            ffmpeg, gphoto2 = self.ffmpeg_proc, self.gphoto2_proc
            self.ffmpeg_proc = None
            self.gphoto2_proc = None
            for proc in (ffmpeg, gphoto2):
                if proc and proc.poll() is None:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    except (ProcessLookupError, PermissionError, AttributeError):
                        pass
        self.root.destroy()
        log.info("=== KannonKontrol stopped ===")


if __name__ == "__main__":
    customtkinter.set_default_color_theme(os.path.join(os.path.dirname(__file__), "theme_orange.json"))
    app = customtkinter.CTk()
    CameraControl(app)
    app.mainloop()
