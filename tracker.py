"""Rastreamento do rosto: a cabeça segue você pela câmera.

Dormir: se ninguém aparece por SLEEP_AFTER segundos, a cabeça cai e a câmera
desliga (o Pi descansa). Ela só acorda quando você diz "piranha".
Enquanto o ouvido grava um pedido, a cabeça fica parada (o servo faz barulho).

Teste: python3 tracker.py   (sem o ouvido, ela não acorda depois de dormir)
"""
import time
from pathlib import Path
import cv2
from picamera2 import Picamera2
from libcamera import controls
import config
from motion import pan, tilt
from talk import awake, listening

MODEL = str(Path(__file__).resolve().parent / "face_detection_yunet.onnx")   # sempre ao lado deste arquivo


def _fall_asleep():
    """Cabeça caída e parada."""
    pan.rest()
    tilt.aim(config.TILT["min"])
    for _ in range(150):                  # termina o movimento devagar (~3 s)
        pan.step()
        tilt.step()
        time.sleep(0.02)


def run(stop=None):
    W, H = config.CAMERA_SIZE
    cam = Picamera2()
    cam.configure(cam.create_video_configuration(main={"size": (W, H), "format": "RGB888"}))
    detector = cv2.FaceDetectorYN.create(MODEL, "", (W, H), 0.8)

    def start_camera():
        cam.start()
        cam.set_controls({"AfMode": controls.AfModeEnum.Continuous})   # foco automático contínuo

    start_camera()
    last_seen = time.time()

    while not (stop and stop.is_set()):
        if not awake.is_set():                # dormindo: câmera desligada até ouvir "piranha"
            awake.wait(timeout=1)
            if awake.is_set():
                print("[rastreio] acordei!")
                start_camera()
                last_seen = time.time()
            continue
        if listening.is_set():                # gravando o seu pedido: cabeça parada, sem zumbido de servo
            time.sleep(0.05)
            continue

        _, faces = detector.detect(cam.capture_array())
        if faces is not None:
            last_seen = time.time()
            x, y, w, h = faces[0][:4]
            ex = (x + w / 2 - W / 2) / (W / 2)   # -1 .. +1
            ey = (y + h / 2 - H / 2) / (H / 2)
            if abs(ex) > config.DEADZONE:
                pan.aim(pan.target + config.PAN_SIGN * config.GAIN * ex)
            if abs(ey) > config.DEADZONE:
                tilt.aim(tilt.target + config.TILT_SIGN * config.GAIN * ey)
        elif time.time() - last_seen > config.SLEEP_AFTER:
            print("[rastreio] ninguém por perto, vou dormir. Diga 'piranha' para me acordar.")
            awake.clear()
            cam.stop()
            _fall_asleep()
            continue
        pan.step()
        tilt.step()


if __name__ == "__main__":
    run()
