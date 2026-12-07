import time
import cv2
import config
from motion import pan, tilt

CAM = 0   # your webcam's /dev/videoN number

def run(stop=None):
    W, H = config.CAMERA_SIZE
    cam = cv2.VideoCapture(CAM)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, W)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, H)
    detector = cv2.FaceDetectorYN.create("face_detection_yunet.onnx", "", (W, H), 0.8)
    last_seen = time.time()

    while not (stop and stop.is_set()):
        ok, frame = cam.read()
        if not ok:                            # camera hiccup: try again shortly
            time.sleep(0.1)
            continue
        frame = cv2.resize(frame, (W, H))
        _, faces = detector.detect(frame)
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
            tilt.aim(config.TILT["min"])      # head droops: asleep
        pan.step()
        tilt.step()

if __name__ == "__main__":
    run()