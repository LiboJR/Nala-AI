"""
E.D.I.T.H. — Computer Vision (Module 4) + Facial Recognition (Module 3)

Rules enforced in code, not just docs:
  - Recognition ONLY matches against faces explicitly enrolled by the user
    via enroll_face(). There is no path to querying an external/private
    database — none is wired in, by design.
  - Enrollment requires the caller to explicitly pass a name + image; there
    is no silent/background enrollment.
  - Unknown faces are reported as "unknown" and nothing else — EDITH does
    not attempt to guess identity for unenrolled people.

Uses OpenCV (Haar cascade for detection, LBPH for recognition) so it runs
with just `opencv-contrib-python` installed — no GPU / heavy model download
required for the prototype. YOLO object detection is wired as an optional
upgrade path (see detect_objects()).
"""

from pathlib import Path
import json

import cv2
import numpy as np

import config


FACE_CASCADE_PATH = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"


class FaceRecognitionModule:
    """Enrolled-only face recognition. See module docstring for the hard
    rule: no identification of unenrolled/unknown people against any
    external database."""

    def __init__(self, faces_dir: Path = config.ENROLLED_FACES_DIR):
        self.faces_dir = Path(faces_dir)
        self.faces_dir.mkdir(exist_ok=True)
        self.labels_path = self.faces_dir / "labels.json"
        self.detector = cv2.CascadeClassifier(FACE_CASCADE_PATH)
        self.recognizer = cv2.face.LBPHFaceRecognizer_create()
        self.label_map = {}  # int label -> name
        self._load_or_init()

    def _load_or_init(self):
        if self.labels_path.exists():
            self.label_map = {int(k): v for k, v in json.loads(self.labels_path.read_text()).items()}
            model_path = self.faces_dir / "lbph_model.yml"
            if model_path.exists():
                self.recognizer.read(str(model_path))

    def _save(self):
        (self.labels_path).write_text(json.dumps(self.label_map))
        self.recognizer.write(str(self.faces_dir / "lbph_model.yml"))

    def _detect_faces_gray(self, frame_bgr):
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        faces = self.detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
        return gray, faces

    def enroll_face(self, name: str, frame_bgr: np.ndarray) -> dict:
        """Explicit, user-authorized enrollment. Requires a name + a frame
        containing exactly one clear face."""
        gray, faces = self._detect_faces_gray(frame_bgr)
        if len(faces) != 1:
            return {"status": "error", "reason": f"expected exactly 1 face, found {len(faces)}"}
        x, y, w, h = faces[0]
        face_roi = gray[y:y + h, x:x + w]

        existing_label = next((lbl for lbl, n in self.label_map.items() if n == name), None)
        label = existing_label if existing_label is not None else (max(self.label_map.keys(), default=-1) + 1)
        self.label_map[label] = name

        labels_arr = np.array([label])
        try:
            self.recognizer.update([face_roi], labels_arr)
        except cv2.error:
            self.recognizer.train([face_roi], labels_arr)
        self._save()
        return {"status": "enrolled", "name": name}

    def identify(self, frame_bgr: np.ndarray) -> list:
        """Returns a list of {bbox, name, confidence}. name is 'unknown'
        for any face that doesn't match an enrolled profile above the
        confidence threshold — never a guess against outside data."""
        results = []
        if not self.label_map:
            gray, faces = self._detect_faces_gray(frame_bgr)
            for (x, y, w, h) in faces:
                results.append({"bbox": [int(x), int(y), int(w), int(h)], "name": "unknown", "confidence": None})
            return results

        gray, faces = self._detect_faces_gray(frame_bgr)
        for (x, y, w, h) in faces:
            roi = gray[y:y + h, x:x + w]
            label, dist = self.recognizer.predict(roi)
            # LBPH: lower distance = more confident. Threshold tuned conservatively.
            if dist < 70:
                name = self.label_map.get(label, "unknown")
            else:
                name = "unknown"
            results.append({"bbox": [int(x), int(y), int(w), int(h)], "name": name, "confidence": float(dist)})
        return results


def detect_objects(frame_bgr: np.ndarray) -> list:
    """Optional upgrade path: wire in a YOLO model here (e.g. ultralytics
    YOLOv8/v11) for real object detection. Left as a stub so the prototype
    doesn't force a multi-hundred-MB model download; falls back to
    reporting nothing rather than fabricating detections."""
    try:
        from ultralytics import YOLO
    except ImportError:
        return []
    model = getattr(detect_objects, "_model", None)
    if model is None:
        model = YOLO("yolov8n.pt")
        detect_objects._model = model
    results = model(frame_bgr, verbose=False)
    detections = []
    for r in results:
        for box in r.boxes:
            cls = int(box.cls[0])
            conf = float(box.conf[0])
            xyxy = box.xyxy[0].tolist()
            detections.append({"class": model.names[cls], "confidence": conf, "bbox": xyxy})
    return detections


def extract_text_ocr(frame_bgr: np.ndarray) -> str:
    """OCR via pytesseract (matches your existing N.A.L.A. dependency)."""
    try:
        import pytesseract
    except ImportError:
        return ""
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    return pytesseract.image_to_string(gray)


if __name__ == "__main__":
    print("Vision module loaded. Enrolled faces:",
          FaceRecognitionModule().label_map)
