19 labelled clips at 5 fps, zones found automatically. Precision: share of alerts that were right. Recall: share of real events that raised an alert. Counts in brackets.

| Detector | Alert | Precision | Recall | ms/frame (CPU) |
|---|---|---|---|---|
| onnx:yolox-nano | chewing | n/a (0) | n/a (0) | 14.4 |
| onnx:yolox-nano | climbing | 60% (3/5) | 36% (4/11) | 14.4 |
| onnx:yolox-nano | danger zone | 25% (1/4) | 50% (1/2) | 14.4 |
| onnx:yolox-tiny | chewing | 0% (0/4) | n/a (0) | 44.7 |
| onnx:yolox-tiny | climbing | 75% (3/4) | 36% (4/11) | 44.7 |
| onnx:yolox-tiny | danger zone | 25% (1/4) | 50% (1/2) | 44.7 |
| onnx:dfine-n | chewing | 0% (0/8) | n/a (0) | 80.8 |
| onnx:dfine-n | climbing | 36% (4/11) | 55% (6/11) | 80.8 |
| onnx:dfine-n | danger zone | 50% (1/2) | 50% (1/2) | 80.8 |
| onnx:dfine-s | chewing | 0% (0/11) | n/a (0) | 200.2 |
| onnx:dfine-s | climbing | 36% (4/11) | 45% (5/11) | 200.2 |
| onnx:dfine-s | danger zone | 50% (1/2) | 50% (1/2) | 200.2 |
| yolo | chewing | 0% (0/4) | n/a (0) | 37.6 |
| yolo | climbing | 50% (2/4) | 27% (3/11) | 37.6 |
| yolo | danger zone | 50% (1/2) | 50% (1/2) | 37.6 |

onnx:yolox-nano: 5 false alarms in 4.8 minutes of footage (62.9 per hour; too little footage for a stable rate).
onnx:yolox-tiny: 8 false alarms in 4.8 minutes of footage (100.7 per hour; too little footage for a stable rate).
onnx:dfine-n: 16 false alarms in 4.8 minutes of footage (201.4 per hour; too little footage for a stable rate).
onnx:dfine-s: 19 false alarms in 4.8 minutes of footage (239.1 per hour; too little footage for a stable rate).
yolo: 7 false alarms in 4.8 minutes of footage (88.1 per hour; too little footage for a stable rate).
