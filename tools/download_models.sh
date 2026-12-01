#!/usr/bin/env bash
# Download all model weights into engines/cat2/models/ (licences: see engines/models/README.md)
set -e
cd "$(dirname "$0")/../engines/cat2/models"
curl -L -o face_landmarker.task "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
curl -L -o selfie_multiclass.tflite "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite"
curl -L -o u2net.onnx "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx"
curl -L -o u2net_human_seg.onnx "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
curl -L -o realesr-general-x4v3.onnx "https://huggingface.co/CoderViking/realesr-general-x4v3-onnx/resolve/main/realesr-general-x4v3.onnx"
echo "all models downloaded"
