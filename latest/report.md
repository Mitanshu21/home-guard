19 labelled clips at 5 fps, hand-drawn zones. Precision: share of alerts that were right. Recall: share of real events that raised an alert. Counts in brackets.

| Detector | Alert | Precision | Recall | ms/frame (CPU) |
|---|---|---|---|---|
| onnx:yolox-nano | chewing | 0% (0/4) | n/a (0) | 15.4 |
| onnx:yolox-nano | climbing | 86% (6/7) | 64% (7/11) | 15.4 |
| onnx:yolox-nano | danger zone | 33% (1/3) | 50% (1/2) | 15.4 |
| onnx:yolox-tiny | chewing | 0% (0/4) | n/a (0) | 43.8 |
| onnx:yolox-tiny | climbing | 86% (6/7) | 64% (7/11) | 43.8 |
| onnx:yolox-tiny | danger zone | 50% (1/2) | 50% (1/2) | 43.8 |
| onnx:dfine-n | chewing | 0% (0/4) | n/a (0) | 77.8 |
| onnx:dfine-n | climbing | 78% (7/9) | 73% (8/11) | 77.8 |
| onnx:dfine-n | danger zone | 50% (1/2) | 50% (1/2) | 77.8 |
| onnx:dfine-s | chewing | 0% (0/4) | n/a (0) | 196.7 |
| onnx:dfine-s | climbing | 78% (7/9) | 73% (8/11) | 196.7 |
| onnx:dfine-s | danger zone | 33% (1/3) | 50% (1/2) | 196.7 |
| yolo | chewing | 0% (0/4) | n/a (0) | 37.6 |
| yolo | climbing | 88% (7/8) | 73% (8/11) | 37.6 |
| yolo | danger zone | 100% (1/1) | 50% (1/2) | 37.6 |

onnx:yolox-nano: 7 false alarms in 4.8 minutes of footage (88.1 per hour; too little footage for a stable rate).
onnx:yolox-tiny: 6 false alarms in 4.8 minutes of footage (75.5 per hour; too little footage for a stable rate).
onnx:dfine-n: 7 false alarms in 4.8 minutes of footage (88.1 per hour; too little footage for a stable rate).
onnx:dfine-s: 8 false alarms in 4.8 minutes of footage (100.7 per hour; too little footage for a stable rate).
yolo: 5 false alarms in 4.8 minutes of footage (62.9 per hour; too little footage for a stable rate).
