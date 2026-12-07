import cv2

W, H = 320, 240   # small images are faster, and plenty for finding a face
CAM = 0           # your webcam's /dev/videoN number

cam = cv2.VideoCapture(CAM)
cam.set(cv2.CAP_PROP_FRAME_WIDTH, W)
cam.set(cv2.CAP_PROP_FRAME_HEIGHT, H)

detector = cv2.FaceDetectorYN.create("face_detection_yunet_2022mar.onnx", "", (W, H), 0.8)

while True:
    ok, frame = cam.read()
    if not ok:
        print("no image from the camera, check CAM")
        break
    frame = cv2.resize(frame, (W, H))   # in case the camera ignored the size
    _, faces = detector.detect(frame)
    if faces is None:
        print("no face")
        continue
    x, y, w, h = faces[0][:4]          # the most confident face
    cx, cy = x + w / 2, y + h / 2      # its center, in pixels
    # -1 = left/top edge, 0 = center, +1 = right/bottom edge
    print(f"x {(cx - W/2) / (W/2):+.2f}   y {(cy - H/2) / (H/2):+.2f}")