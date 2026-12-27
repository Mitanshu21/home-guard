"""Draw zones on a frame from your camera and print YAML to paste into config.yaml."""
import cv2
import numpy as np
import yaml

from . import camera

KINDS = ("furniture", "surface", "danger")


def draw_zones(source) -> None:
    frame = next(camera.frames(source, fps=2))[1]
    h, w = frame.shape[:2]
    zones, points = [], []

    def click(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            points.append((x, y))

    cv2.namedWindow("zones")
    cv2.setMouseCallback("zones", click)
    print("Click corners of a zone, Enter to finish it, u to undo a point, q to quit.")
    while True:
        view = frame.copy()
        for z in zones:
            cv2.polylines(view, [np.array(z["px"], np.int32)], True, (0, 200, 255), 2)
        for p in points:
            cv2.circle(view, p, 4, (0, 255, 0), -1)
        cv2.imshow("zones", view)
        key = cv2.waitKey(30) & 0xFF
        if key == ord("u") and points:
            points.pop()
        elif key == 13 and len(points) >= 3:
            name = input("Zone name (e.g. sofa): ").strip() or f"zone{len(zones) + 1}"
            kind = input(f"Kind {KINDS}: ").strip()
            kind = kind if kind in KINDS else "furniture"
            zones.append({"name": name, "kind": kind, "px": list(points),
                          "points": [[round(x / w, 3), round(y / h, 3)] for x, y in points]})
            points.clear()
        elif key == ord("q"):
            break
    cv2.destroyAllWindows()
    print(yaml.safe_dump({"zones": [{k: z[k] for k in ("name", "kind", "points")} for z in zones]},
                         default_flow_style=None, sort_keys=False))
