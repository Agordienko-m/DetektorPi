import cv2
import time
import json
import os
import sys
import datetime
import threading
import winreg
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
import pygame
import winsound
import requests
import pystray
from PIL import Image, ImageDraw

APP_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
SCREENSHOTS_DIR = os.path.join(APP_DIR, "screenshots")
WINDOW_NAME = "Object Detector"

pygame.mixer.init()

roi = None
drawing = False
ix, iy = -1, -1
sound_path = ""
min_area = 3000
cooldown = 2
save_screenshots = False
camera_index = 0
available_cameras = []
switch_camera_flag = False
last_beep = 0

tg_enabled = False
tg_token = ""
tg_chat_id = ""

window_hidden = False
app_running = True
tray_icon = None

BTN_SOUND = (10, 10, 115, 42)
BTN_RESET = (122, 10, 224, 42)
BTN_SAVE  = (231, 10, 331, 42)
BTN_CAM   = (338, 10, 433, 42)
BTN_TG    = (440, 10, 525, 42)
BTN_AUTO  = (532, 10, 625, 42)

def is_autostart_enabled():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, "ObjectDetectorApp")
        winreg.CloseKey(key)
        return True
    except Exception:
        return False

def toggle_autostart():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        if is_autostart_enabled():
            winreg.DeleteValue(key, "ObjectDetectorApp")
        else:
            exe_path = sys.executable if getattr(sys, 'frozen', False) else f'"{sys.executable}" "{os.path.abspath(__file__)}"'
            winreg.SetValueEx(key, "ObjectDetectorApp", 0, winreg.REG_SZ, f'"{exe_path}"' if getattr(sys, 'frozen', False) else exe_path)
        winreg.CloseKey(key)
    except Exception as e:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Error", f"Autostart error: {e}")
        root.destroy()

def get_available_cameras(max_tested=5):
    cams = []
    for i in range(max_tested):
        cap = cv2.VideoCapture(i)
        if cap.isOpened():
            ret, _ = cap.read()
            if ret:
                cams.append(i)
            cap.release()
    return cams
def load_config():
    global roi, sound_path, min_area, cooldown, save_screenshots, camera_index, tg_enabled, tg_token, tg_chat_id
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                roi = tuple(data["roi"]) if data.get("roi") else None
                sound_path = data.get("sound_path", "")
                min_area = int(data.get("min_area", 3000))
                cooldown = int(data.get("cooldown", 2))
                save_screenshots = bool(data.get("save_screenshots", False))
                camera_index = int(data.get("camera_index", 0))
                tg_enabled = bool(data.get("tg_enabled", False))
                tg_token = data.get("tg_token", "")
                tg_chat_id = str(data.get("tg_chat_id", ""))
        except Exception:
            pass

def save_config():
    data = {
        "roi": list(roi) if roi else None,
        "sound_path": sound_path,
        "min_area": min_area,
        "cooldown": cooldown,
        "save_screenshots": save_screenshots,
        "camera_index": camera_index,
        "tg_enabled": tg_enabled,
        "tg_token": tg_token,
        "tg_chat_id": tg_chat_id
    }
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def setup_telegram():
    global tg_enabled, tg_token, tg_chat_id
    if tg_enabled:
        tg_enabled = False
        save_config()
        return
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    token = simpledialog.askstring("Telegram Bot", "Введите Bot Token (от @BotFather):", initialvalue=tg_token, parent=root)
    if token:
        chat_id = simpledialog.askstring("Telegram Chat ID", "Введите ваш Chat ID (от @userinfobot):", initialvalue=tg_chat_id, parent=root)
        if chat_id:
            tg_token = token.strip()
            tg_chat_id = chat_id.strip()
            tg_enabled = True
            save_config()
    root.destroy()

def send_telegram_async(frame_copy, area_val):
    if not (tg_enabled and tg_token and tg_chat_id):
        return
    def _worker():
        try:
            _, img_encoded = cv2.imencode('.jpg', frame_copy)
            url = "https://api." + "telegram.org/bot" + str(tg_token) + "/sendPhoto"
            now_str = datetime.datetime.now().strftime("%H:%M:%S")
            caption = f"Обнаружен объект!\nВремя: {now_str}\nРазмер: {int(area_val)} px"
            files = {"photo": ("alert.jpg", img_encoded.tobytes(), "image/jpeg")}
            data = {"chat_id": tg_chat_id, "caption": caption}
            r = requests.post(url, data=data, files=files, timeout=10)
            if not r.ok:
                print("TG Error:", r.text)
        except Exception as e:
            print("TG Exception:", e)
    threading.Thread(target=_worker, daemon=True).start()

def select_sound():
    global sound_path
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    file_path = filedialog.askopenfilename(title="Select audio file", filetypes=[("Audio Files", "*.wav *.mp3"), ("All Files", "*.*")])
    root.destroy()
    if file_path:
        sound_path = file_path
        save_config()

def play_alert():
    if sound_path and os.path.exists(sound_path):
        try:
            pygame.mixer.music.load(sound_path)
            pygame.mixer.music.play()
            return
        except Exception:
            pass
    try:
        winsound.Beep(1000, 300)
    except Exception:
        pass

def capture_screenshot(frame):
    try:
        os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")[:-3]
        cv2.imwrite(os.path.join(SCREENSHOTS_DIR, f"detect_{timestamp}.jpg"), frame)
    except Exception:
        pass

def draw_text_with_bg(img, text, pos, scale=0.52, color=(0, 255, 255), bg_color=(0, 0, 0)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    (w, h), baseline = cv2.getTextSize(text, font, scale, 1)
    x, y = pos
    cv2.rectangle(img, (x - 4, y - h - 5), (x + w + 4, y + baseline + 3), bg_color, -1)
    cv2.putText(img, text, (x, y), font, scale, color, 1)

def draw_btn(img, rect, text, color):
    cv2.rectangle(img, (rect[0], rect[1]), (rect[2], rect[3]), (35, 35, 35), -1)
    cv2.rectangle(img, (rect[0], rect[1]), (rect[2], rect[3]), color, 1)
    cv2.putText(img, text, (rect[0] + 8, rect[1] + 21), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

def create_tray_image():
    img = Image.new('RGB', (64, 64), color=(30, 30, 30))
    d = ImageDraw.Draw(img)
    d.ellipse((12, 12, 52, 52), fill=(0, 220, 100), outline=(255, 255, 255), width=3)
    return img

def start_tray():
    global tray_icon, window_hidden, app_running
    def on_show(icon, item):
        global window_hidden
        window_hidden = False
    def on_hide(icon, item):
        global window_hidden
        window_hidden = True
    def on_exit(icon, item):
        global app_running
        app_running = False
        icon.stop()
    menu = pystray.Menu(pystray.MenuItem("Показать окно", on_show, default=True), pystray.MenuItem("Свернуть в трей", on_hide), pystray.MenuItem("Выход", on_exit))
    tray_icon = pystray.Icon("ObjectDetector", create_tray_image(), "Object Detector", menu)
    threading.Thread(target=tray_icon.run, daemon=True).start()
def mouse_callback(event, x, y, flags, param):
    global ix, iy, drawing, roi, save_screenshots, camera_index, switch_camera_flag
    if event == cv2.EVENT_LBUTTONDOWN:
        if BTN_SOUND[0] <= x <= BTN_SOUND[2] and BTN_SOUND[1] <= y <= BTN_SOUND[3]:
            select_sound()
            return
        if BTN_RESET[0] <= x <= BTN_RESET[2] and BTN_RESET[1] <= y <= BTN_RESET[3]:
            roi = None
            save_config()
            return
        if BTN_SAVE[0] <= x <= BTN_SAVE[2] and BTN_SAVE[1] <= y <= BTN_SAVE[3]:
            save_screenshots = not save_screenshots
            save_config()
            return
        if BTN_CAM[0] <= x <= BTN_CAM[2] and BTN_CAM[1] <= y <= BTN_CAM[3]:
            if len(available_cameras) > 1:
                cur_pos = available_cameras.index(camera_index) if camera_index in available_cameras else 0
                camera_index = available_cameras[(cur_pos + 1) % len(available_cameras)]
                save_config()
                switch_camera_flag = True
            return
        if BTN_TG[0] <= x <= BTN_TG[2] and BTN_TG[1] <= y <= BTN_TG[3]:
            setup_telegram()
            return
        if BTN_AUTO[0] <= x <= BTN_AUTO[2] and BTN_AUTO[1] <= y <= BTN_AUTO[3]:
            toggle_autostart()
            return
        drawing = True
        ix, iy = x, y
        roi = (x, y, x, y)
    elif event == cv2.EVENT_MOUSEMOVE and drawing:
        roi = (min(ix, x), min(iy, y), max(ix, x), max(iy, y))
    elif event == cv2.EVENT_LBUTTONUP and drawing:
        drawing = False
        x1, y1, x2, y2 = min(ix, x), min(iy, y), max(ix, x), max(iy, y)
        roi = (x1, y1, x2, y2) if (x2 - x1) > 15 and (y2 - y1) > 15 else None
        save_config()

def init_window():
    cv2.namedWindow(WINDOW_NAME)
    cv2.setMouseCallback(WINDOW_NAME, mouse_callback)
    cv2.createTrackbar("Min Size", WINDOW_NAME, min_area, 50000, lambda v: None)
    cv2.createTrackbar("Cooldown (s)", WINDOW_NAME, cooldown, 60, lambda v: None)

def main():
    global min_area, cooldown, last_beep, available_cameras, camera_index, switch_camera_flag, window_hidden, app_running
    load_config()
    available_cameras = get_available_cameras(5)
    if not available_cameras:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Error", "No cameras found!")
        root.destroy()
        return
    if camera_index not in available_cameras:
        camera_index = available_cameras[0]
    cap = cv2.VideoCapture(camera_index)
    start_tray()
    init_window()
    win_created = True
    bg_subtractor = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=50, detectShadows=False)
    while app_running:
        if not window_hidden:
            if not win_created:
                init_window()
                win_created = True
            elif cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                window_hidden = True
                cv2.destroyAllWindows()
                win_created = False
                continue
            new_min = cv2.getTrackbarPos("Min Size", WINDOW_NAME)
            new_cooldown = cv2.getTrackbarPos("Cooldown (s)", WINDOW_NAME)
            if new_min != min_area or new_cooldown != cooldown:
                min_area = max(100, new_min)
                cooldown = new_cooldown
                save_config()
        else:
            if win_created:
                cv2.destroyAllWindows()
                win_created = False
        if switch_camera_flag:
            switch_camera_flag = False
            cap.release()
            cap = cv2.VideoCapture(camera_index)
            bg_subtractor = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=50, detectShadows=False)
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.1)
            continue
        if roi and not drawing:
            x1, y1, x2, y2 = roi
            h, w = frame.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            work_frame = frame[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1
        else:
            work_frame = frame
            offset_x, offset_y = 0, 0
        if work_frame.size > 0:
            fg_mask = bg_subtractor.apply(work_frame)
            _, thresh = cv2.threshold(fg_mask, 200, 255, cv2.THRESH_BINARY)
            thresh = cv2.dilate(thresh, None, iterations=2)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            detected = False
            max_detected_area = 0
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < min_area:
                    continue
                detected = True
                max_detected_area = max(max_detected_area, area)
                cx, cy, cw, ch = cv2.boundingRect(cnt)
                cv2.rectangle(frame, (cx + offset_x, cy + offset_y), (cx + cw + offset_x, cy + ch + offset_y), (0, 255, 0), 2)
                draw_text_with_bg(frame, f"Size: {int(area)}", (cx + offset_x, cy + offset_y - 8), 0.5, (0, 255, 0))
            now = time.time()
            if detected and (now - last_beep >= cooldown):
                play_alert()
                if save_screenshots:
                    capture_screenshot(frame)
                if tg_enabled:
                    send_telegram_async(frame.copy(), max_detected_area)
                last_beep = now
        if not window_hidden and win_created:
            if roi:
                cv2.rectangle(frame, (roi[0], roi[1]), (roi[2], roi[3]), (255, 200, 0), 2)
            draw_btn(frame, BTN_SOUND, "Sound", (0, 255, 255))
            draw_btn(frame, BTN_RESET, "Reset Zone", (0, 200, 255))
            draw_btn(frame, BTN_SAVE, "Save: ON" if save_screenshots else "Save: OFF", (0, 255, 0) if save_screenshots else (150, 150, 150))
            draw_btn(frame, BTN_CAM, f"Cam: {camera_index}({len(available_cameras)})", (255, 180, 255) if len(available_cameras) > 1 else (120, 120, 120))
            draw_btn(frame, BTN_TG, "TG: ON" if tg_enabled else "TG: OFF", (0, 220, 255) if tg_enabled else (150, 150, 150))
            auto_on = is_autostart_enabled()
            draw_btn(frame, BTN_AUTO, "Auto: ON" if auto_on else "Auto: OFF", (0, 255, 150) if auto_on else (150, 150, 150))
            snd_name = os.path.basename(sound_path) if sound_path else "Default Beep"
            status_text = f"Sound: {snd_name} | Pause: {cooldown}s | [X] - Hide to Tray"
            draw_text_with_bg(frame, status_text, (10, frame.shape[0] - 12), 0.48, (255, 255, 255))
            cv2.imshow(WINDOW_NAME, frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("h") or key == 27:
                window_hidden = True
        else:
            time.sleep(0.03)
    cap.release()
    cv2.destroyAllWindows()
    if tray_icon:
        tray_icon.stop()

if __name__ == "__main__":
    main()



