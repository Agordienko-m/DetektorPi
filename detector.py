import cv2
import time
import json
import os
import datetime
import tkinter as tk
from tkinter import filedialog, messagebox
import pygame
import winsound

CONFIG_FILE = "config.json"
SCREENSHOTS_DIR = "screenshots"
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

BTN_SOUND = (10, 10, 150, 45)
BTN_RESET = (160, 10, 290, 45)
BTN_SAVE = (300, 10, 425, 45)
BTN_CAM = (435, 10, 540, 45)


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
    global roi, sound_path, min_area, cooldown, save_screenshots, camera_index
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
        except Exception:
            pass


def save_config():
    data = {
        "roi": list(roi) if roi else None,
        "sound_path": sound_path,
        "min_area": min_area,
        "cooldown": cooldown,
        "save_screenshots": save_screenshots,
        "camera_index": camera_index
    }
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def select_sound():
    global sound_path
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    file_path = filedialog.askopenfilename(
        title="Select audio file",
        filetypes=[("Audio Files", "*.wav *.mp3"), ("All Files", "*.*")]
    )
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
        filepath = os.path.join(SCREENSHOTS_DIR, f"detect_{timestamp}.jpg")
        cv2.imwrite(filepath, frame)
    except Exception:
        pass
def draw_text_with_bg(img, text, pos, scale=0.6, color=(0, 255, 255), bg_color=(0, 0, 0)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    thickness = 2
    (w, h), baseline = cv2.getTextSize(text, font, scale, thickness)
    x, y = pos
    cv2.rectangle(img, (x - 4, y - h - 6), (x + w + 4, y + baseline + 4), bg_color, -1)
    cv2.putText(img, text, (x, y), font, scale, color, thickness)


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
                next_pos = (cur_pos + 1) % len(available_cameras)
                camera_index = available_cameras[next_pos]
                save_config()
                switch_camera_flag = True
            return

        drawing = True
        ix, iy = x, y
        roi = (x, y, x, y)

    elif event == cv2.EVENT_MOUSEMOVE:
        if drawing:
            roi = (min(ix, x), min(iy, y), max(ix, x), max(iy, y))

    elif event == cv2.EVENT_LBUTTONUP:
        if drawing:
            drawing = False
            x1, y1, x2, y2 = min(ix, x), min(iy, y), max(ix, x), max(iy, y)
            if (x2 - x1) > 15 and (y2 - y1) > 15:
                roi = (x1, y1, x2, y2)
            else:
                roi = None
            save_config()


def main():
    global min_area, cooldown, last_beep, available_cameras, camera_index, switch_camera_flag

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

    cv2.namedWindow(WINDOW_NAME)
    cv2.setMouseCallback(WINDOW_NAME, mouse_callback)
    cv2.createTrackbar("Min Size", WINDOW_NAME, min_area, 50000, lambda v: None)
    cv2.createTrackbar("Cooldown (s)", WINDOW_NAME, cooldown, 60, lambda v: None)

    bg_subtractor = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=50, detectShadows=False)

    while True:
        if cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
            break

        if switch_camera_flag:
            switch_camera_flag = False
            cap.release()
            cap = cv2.VideoCapture(camera_index)
            bg_subtractor = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=50, detectShadows=False)

        new_min = cv2.getTrackbarPos("Min Size", WINDOW_NAME)
        new_cooldown = cv2.getTrackbarPos("Cooldown (s)", WINDOW_NAME)

        if new_min != min_area or new_cooldown != cooldown:
            min_area = max(100, new_min)
            cooldown = new_cooldown
            save_config()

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
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < min_area:
                    continue
                detected = True
                cx, cy, cw, ch = cv2.boundingRect(cnt)
                cv2.rectangle(frame, (cx + offset_x, cy + offset_y), (cx + cw + offset_x, cy + ch + offset_y), (0, 255, 0), 2)
                draw_text_with_bg(frame, f"Size: {int(area)}", (cx + offset_x, cy + offset_y - 8), 0.55, (0, 255, 0))

            now = time.time()
            if detected and (now - last_beep >= cooldown):
                play_alert()
                if save_screenshots:
                    capture_screenshot(frame)
                last_beep = now

        if roi:
            cv2.rectangle(frame, (roi[0], roi[1]), (roi[2], roi[3]), (255, 200, 0), 2)

        cv2.rectangle(frame, (BTN_SOUND[0], BTN_SOUND[1]), (BTN_SOUND[2], BTN_SOUND[3]), (40, 40, 40), -1)
        cv2.rectangle(frame, (BTN_SOUND[0], BTN_SOUND[1]), (BTN_SOUND[2], BTN_SOUND[3]), (0, 255, 255), 1)
        cv2.putText(frame, "Select Sound", (BTN_SOUND[0] + 10, BTN_SOUND[1] + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (0, 255, 255), 2)

        cv2.rectangle(frame, (BTN_RESET[0], BTN_RESET[1]), (BTN_RESET[2], BTN_RESET[3]), (40, 40, 40), -1)
        cv2.rectangle(frame, (BTN_RESET[0], BTN_RESET[1]), (BTN_RESET[2], BTN_RESET[3]), (0, 200, 255), 1)
        cv2.putText(frame, "Reset Zone", (BTN_RESET[0] + 12, BTN_RESET[1] + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (0, 200, 255), 2)

        save_color = (0, 255, 0) if save_screenshots else (150, 150, 150)
        save_label = "Save: ON" if save_screenshots else "Save: OFF"
        cv2.rectangle(frame, (BTN_SAVE[0], BTN_SAVE[1]), (BTN_SAVE[2], BTN_SAVE[3]), (40, 40, 40), -1)
        cv2.rectangle(frame, (BTN_SAVE[0], BTN_SAVE[1]), (BTN_SAVE[2], BTN_SAVE[3]), save_color, 1)
        cv2.putText(frame, save_label, (BTN_SAVE[0] + 15, BTN_SAVE[1] + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, save_color, 2)

        cam_color = (255, 180, 255) if len(available_cameras) > 1 else (120, 120, 120)
        cam_label = f"Cam: {camera_index} ({len(available_cameras)})"
        cv2.rectangle(frame, (BTN_CAM[0], BTN_CAM[1]), (BTN_CAM[2], BTN_CAM[3]), (40, 40, 40), -1)
        cv2.rectangle(frame, (BTN_CAM[0], BTN_CAM[1]), (BTN_CAM[2], BTN_CAM[3]), cam_color, 1)
        cv2.putText(frame, cam_label, (BTN_CAM[0] + 10, BTN_CAM[1] + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, cam_color, 2)

        snd_name = os.path.basename(sound_path) if sound_path else "Default Beep"
        status_text = f"Sound: {snd_name} | Pause: {cooldown}s"
        draw_text_with_bg(frame, status_text, (10, frame.shape[0] - 15), 0.55, (255, 255, 255))

        cv2.imshow(WINDOW_NAME, frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q") or key == 27:
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
