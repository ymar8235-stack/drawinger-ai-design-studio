# Model files (engines/models/)

| file | source | licence | used by |
|---|---|---|---|
| face_landmarker.task | Google MediaPipe model gallery (storage.googleapis.com/mediapipe-models) | Apache-2.0 | tools 11, 16, 17, 20 |
| selfie_multiclass.tflite | Google MediaPipe model gallery | Apache-2.0 | tools 11, 12, 16, 17 |
| u2net.onnx | U-2-Net (xuebinqin), ONNX export from rembg releases | Apache-2.0 | tools 12, 13, 14, 17, 20 |
| u2net_human_seg.onnx | same | Apache-2.0 | tools 11, 12, 17, 20 |
| realesr-general-x4v3.onnx | Real-ESRGAN general x4v3 (xinntao), ONNX export (export script: huggingface.co/CoderViking/realesr-general-x4v3-onnx) | BSD-3-Clause | tools 18, 15(optional) |

Deliberately excluded: big-lama inpainting weights (licence of the pretrained
weights disputed upstream: advimman/lama issues #366/#368).
