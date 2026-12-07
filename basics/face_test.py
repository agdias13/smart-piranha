import cv2
from picamera2 import Picamera2
from libcamera import controls

W, H = 320, 240   # small images are faster, and plenty for finding a face

cam = Picamera2()
cam.configure(cam.create_video_configuration(main={"size": (W, H), "format": "RGB888"}))
cam.start()
cam.set_controls({"AfMode": controls.AfModeEnum.Continuous})   # keep refocusing

detector = cv2.FaceDetectorYN.create("../face_detection_yunet.onnx", "", (W, H), 0.8)

while True:
    frame = cam.capture_array()
    _, faces = detector.detect(frame)
    if faces is None:
        print("no face")
        continue
    x, y, w, h = faces[0][:4]          # the most confident face
    cx, cy = x + w / 2, y + h / 2      # its center, in pixels
    # -1 = left/top edge, 0 = center, +1 = right/bottom edge
    print(f"x {(cx - W/2) / (W/2):+.2f}   y {(cy - H/2) / (H/2):+.2f}")