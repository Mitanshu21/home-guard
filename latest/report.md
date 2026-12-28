11 labelled clips at 5 fps, hand-drawn zones. Precision: share of alerts that were right. Recall: share of real events that raised an alert. Counts in brackets.

| Detector | Alert | Precision | Recall | ms/frame (CPU) |
|---|---|---|---|---|
| onnx:yolox-nano | chewing | 0% (0/2) | n/a (0) | 9.1 |
| onnx:yolox-nano | climbing | 80% (4/5) | 83% (5/6) | 9.1 |
| onnx:yolox-nano | danger zone | 33% (1/3) | 50% (1/2) | 9.1 |

onnx:yolox-nano: 5 false alarms in 3.2 minutes of footage (94.1 per hour; too little footage for a stable rate).
