import time
from pathlib import Path
import cv2
from picamera2 import Picamera2
from libcamera import controls
import config
from motion import pan, tilt

MODEL = str(Path(__file__).resolve().parent / "face_detection_yunet.onnx")   # sempre ao lado deste arquivo


def run(stop=None):
    W, H = config.CAMERA_SIZE
    cam = Picamera2()
    cam.configure(cam.create_video_configuration(main={"size": (W, H), "format": "RGB888"}))
    cam.start()
    cam.set_controls({"AfMode": controls.AfModeEnum.Continuous})   # foco automático contínuo
    detector = cv2.FaceDetectorYN.create(MODEL, "", (W, H), 0.8)
    last_seen = time.time()

    while not (stop and stop.is_set()):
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
            pan.rest()
            tilt.aim(config.TILT["min"])      # cabeça caída: dormindo
        pan.step()
        tilt.step()


if __name__ == "__main__":
    run()