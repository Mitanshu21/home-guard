11 labelled clips at 5 fps, hand-drawn zones. Precision: share of alerts that were right. Recall: share of real events that raised an alert. Counts in brackets.

| Detector | Alert | Precision | Recall | ms/frame (CPU) |
|---|---|---|---|---|
| onnx:yolox-nano | chewing | 0% (0/2) | n/a (0) | 14.8 |
| onnx:yolox-nano | climbing | 80% (4/5) | 83% (5/6) | 14.8 |
| onnx:yolox-nano | danger zone | 33% (1/3) | 50% (1/2) | 14.8 |
| onnx:yolox-tiny | chewing | 0% (0/2) | n/a (0) | 43.9 |
| onnx:yolox-tiny | climbing | 80% (4/5) | 83% (5/6) | 43.9 |
| onnx:yolox-tiny | danger zone | 50% (1/2) | 50% (1/2) | 43.9 |
| onnx:yolox-s | chewing | 0% (0/2) | n/a (0) | 164.1 |
| onnx:yolox-s | climbing | 80% (4/5) | 83% (5/6) | 164.1 |
| onnx:yolox-s | danger zone | 50% (1/2) | 50% (1/2) | 164.1 |
| yolo | chewing | 0% (0/2) | n/a (0) | 37.7 |
| yolo | climbing | 80% (4/5) | 83% (5/6) | 37.7 |
| yolo | danger zone | 100% (1/1) | 50% (1/2) | 37.7 |
