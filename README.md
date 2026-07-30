# KannonKontrol

Use your Canon (or other gphoto2-compatible) camera as a webcam on Linux.

![KannonKontrol](app.png)

## Dependencies

- **gphoto2** — captures live view from the camera
- **ffmpeg** — converts and streams video to a V4L2 loopback device
- **v4l2loopback-dkms** — creates a virtual webcam device
- **customtkinter** — modern GUI toolkit for Python

## Install

```sh
# Install everything automatically
./install.sh
```

Or manually:

```sh
# Install system packages (Arch)
sudo pacman -S gphoto2 ffmpeg v4l2loopback-dkms

# Install system packages (Debian/Ubuntu)
sudo apt install gphoto2 ffmpeg v4l2loopback-dkms

# Python dependency
pip install --user customtkinter

# Install the app
./install.sh
```

> **Note:** `v4l2loopback` requires `sudo modprobe` to load the kernel module.
> Add this to your sudoers for one-click start:
> ```
> youruser ALL=(ALL) NOPASSWD: /sbin/modprobe
> ```

## Usage

1. Connect your camera via USB and turn it on
2. Launch **KannonKontrol** from your application menu
3. Select a video device (e.g. `video2`)
4. Click **▶ Start Camera**
5. Open any app (Zoom, OBS, Discord, browser) and select the device

The camera label updates automatically when you plug/unplug.

## Project structure

```
KannonKontrol.py          # the app
theme_orange.json         # custom orange accent theme
kannonkontrol-2.svg       # app icon
KannonKontrol.desktop.in  # .desktop template (processed by install.sh)
install.sh                # installs dependencies + app
app.png                   # screenshot
```

## License

MIT
