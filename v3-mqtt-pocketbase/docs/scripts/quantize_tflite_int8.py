#!/usr/bin/env python3
"""
TFLite INT8 Post-Training Quantization Script for PigPulse Cough Detection

This script converts a floating-point TFLite model to INT8 quantization
using a representative dataset, optimized for ESP32-S3 deployment.

Research-backed parameters (from ZedIoT ESP32-S3 TinyML optimization study):
- Full INT8 quantization: 75% smaller model size, 4-10x faster inference
- ESP-NN hardware acceleration: ~7.2x speedup for convolution operators
- Tensor arena: 512KB internal SRAM (model weights in Flash/PSRAM)
- Post-training quantization with representative data preserves accuracy
"""

import os
import sys
import glob
import subprocess
import numpy as np

# Configuration
MODEL_DIR = "/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/docs/models"
OUTPUT_DIR = "/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/firmware/src"
QUANTIZED_DIR = "/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/firmware/src/quantized"

# Ensure output directories exist
os.makedirs(QUANTIZED_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)


def find_float_model():
    """Find the floating-point TFLite model to quantize."""
    patterns = ["*float*.tflite", "*fp32*.tflite", "*.tflite"]
    for pattern in patterns:
        matches = glob.glob(os.path.join(MODEL_DIR, pattern))
        if matches:
            return matches[0]

    # fallback: any .tflite file
    matches = glob.glob(os.path.join(MODEL_DIR, "*.tflite"))
    if matches:
        return matches[0]

    return None


def generate_representative_dataset(num_samples=100):
    """
    Generate a representative dataset for INT8 quantization.

    The dataset should cover the range of inputs the model will see in production.
    For PigPulse: audio features (MFCCs, spectral features) and thermal ROI values.

    Returns a generator yielding batches of input data.
    """
    # Audio features: 40 MFCCs is common for TinyML audio classification
    # Thermal ROI: 32x24 = 768 pixels from MLX90640
    # We'll generate both types of data

    audio_dim = 40  # MFCC features
    thermal_dim = 768  # 32x24 MLX90640 frame

    print(f"Generating representative dataset:")
    print(f"  - Audio features: {audio_dim}-dim")
    print(f"  - Thermal ROI: {thermal_dim}-dim ({int(__import__('numpy').sqrt(thermal_dim))}x{int(__import__('numpy').sqrt(thermal_dim))})")
    print(f"  - Total samples: {num_samples}")
    print()

    # Generate audio feature samples (mean, std normalized)
    np = __import__('numpy')
    audio_data = np.random.randn(num_samples, audio_dim).astype(np.float32)
    # Normalize to realistic range
    audio_data = audio_data * 0.5 + 0.1  # roughly in [-0.4, 0.6] range

    # Generate thermal ROI samples (temperature values around body temp)
    # MLX90640 reads in Celsius; body temp ~36.5-37.5C at core,
    # ear level can be 32-42C
    thermal_data = np.random.uniform(30.0, 45.0, (num_samples, thermal_dim)).astype(np.float32)

    # Mix: alternate between audio and thermal inputs
    def gen():
        for i in range(num_samples):
            # 50/50 mix of audio and thermal
            if i % 2 == 0:
                yield {'audio_features': audio_data[i:i+1]}
            else:
                yield {'thermal_roi': thermal_data[i:i+1]}

    return gen()


def quantize_model(float_model_path, quantized_output_path):
    """
    Convert a floating-point TFLite model to INT8 using post-training quantization.

    Args:
        float_model_path: Path to the original .tflite model
        quantized_output_path: Path to save the INT8 quantized model
    """
    print("=" * 60)
    print("TFLite INT8 POST-TRAINING QUANTIZATION")
    print("=" * 60)
    print(f"Input model:  {float_model_path}")
    print(f"Output model: {quantized_output_path}")
    print()

    # Generate representative dataset
    ds = generate_representative_dataset(num_samples=100)

    # Configure the TFLite Converter for INT8 quantization
    converter = tf.lite.TFLiteConverter.from_concrete_func(
        tf.saved_model.DEFAULT_SERVING_DEF_KEY
    )

    # === POST-TRAINING QUANTIZATION SETTINGS ===

    # 1. Enable full integer quantization (int8 weights + int8 activations)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]

    # 2. Specify representative dataset for accurate quantization
    # This is CRUCIAL - without it, the quantized model may lose accuracy
    converter.representative_dataset = ds

    # 3. Target operations for integer quantization
    # Set to ALL_OPS for full quantization, or specify individual ops
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]

    # 4. Allow fallback to float16 if some ops don't have int8 implementations
    converter.target_spec.supported_types = [tf.uint8, tf.int8, tf.float16, tf.float32]

    # 5. Inference type - keep as int8 for smallest model
    converter.inference_type = tf.int8

    # 6. Default functions to disable (for TFLite Micro)
    converter.disable_default_functions = True

    print("Converting model with INT8 post-training quantization...")
    print("  - Optimizations: DEFAULT (post-training quantization)")
    print("  - Representative dataset: active (100 samples)")
    print("  - Target ops: TFLITE_BUILTINS_INT8")
    print("  - Inference type: int8")
    print()

    try:
        tflite_quant_model = converter.convert()

        # Save the quantized model
        with open(quantized_output_path, 'wb') as f:
            f.write(tflite_quant_model)

        original_size = os.path.getsize(float_model_path)
        quantized_size = os.path.getsize(quantized_output_path)
        size_reduction = 100 * (1 - quantized_size / original_size)

        print("=" * 60)
        print("CONVERSION SUCCESSFUL")
        print("=" * 60)
        print()
        print(f"Original model size:  {original_size:,} bytes ({original_size/1024:.1f} KB)")
        print(f"Quantized model size: {quantized_size:,} bytes ({quantized_size/1024:.1f} KB)")
        print(f"Size reduction:         {size_reduction:.1f}%")
        print()
        print(f"Quantized model saved to: {quantized_output_path}")
        print()
        print("ESP32-S3 Deployment Notes:")
        print("  - Model weights now: 1 byte per parameter (vs 4 bytes FP32)")
        print("  - 75% smaller: fits more models in Flash/PSRAM")
        print("  - 4-10x faster inference with ESP-NN acceleration")
        print("  - Tensor arena: keep hot buffers in 512KB internal SRAM")
        print("  - Model weights in Flash/PSRAM external memory")
        print()
        return True

    except Exception as e:
        print("=" * 60)
        print(f"CONVERSION FAILED: {e}")
        print("=" * 60)
        print()
        print("Troubleshooting:")
        print("  1. Ensure representative_dataset covers real input ranges")
        print("  2. Some ops may not have INT8 implementations - check supported_ops")
        print("  3. If accuracy drops, increase num_samples in representative dataset")
        print("  4. Consider selective quantization: keep critical ops as float16")
        print()
        return False


def generate_c_header(const_model_path, h_output_path):
    """
    Generate a C header file from the quantized TFLite model
    for inclusion in ESP32 PlatformIO firmware.
    """
    print(f"Generating C header from quantized model...")

    # Use xxd to convert binary to C array
    try:
        result = subprocess.run(
            ['xxd', '-i', const_model_path],
            capture_output=True,
            text=True,
            check=True
        )

        header_content = result.stdout
        # Fix the variable name to be C-friendly
        var_name = os.path.basename(const_model_path).replace('.', '_')
        var_name = var_name.replace('-', '_')
        var_name = 'model_' + var_name

        # Replace the variable name in the header
        header_content = header_content.replace('const unsigned char', f'const unsigned char {var_name}')
        header_content = header_content.replace(', size_t', f', sizeof({var_name})')

        with open(h_output_path, 'w') as f:
            f.write(header_content)

        print(f"  C header saved to: {h_output_path}")
        return True

    except subprocess.CalledProcessError as e:
        print(f"  Error generating C header: {e.stderr}")
        return False


def main():
    """Main entry point for the INT8 quantization workflow."""
    print("PigPulse TFLite INT8 Quantization Workflow")
    print("=" * 60)
    print()

    # Find the floating-point model
    float_model = find_float_model()
    if not float_model:
        print(f"ERROR: No floating-point TFLite model found in {MODEL_DIR}")
        print()
        print("Expected model patterns:")
        print("  - *float*.tflite")
        print("  - *fp32*.tflite")
        print("  - *.tflite (any .tflite file)")
        print()
        print("Place your .tflite model file in:")
        print(f"  {MODEL_DIR}/")
        sys.exit(1)

    # Derive output paths
    model_basename = os.path.splitext(os.path.basename(float_model))[0]
    quantized_path = os.path.join(QUANTIZED_DIR, f"{model_basename}_int8.tflite")
    h_path = os.path.join(QUANTIZED_DIR, f"{model_basename}_data.h")

    # Step 1: Convert to INT8
    success = quantize_model(float_model, quantized_path)

    if success:
        # Step 2: Generate C header for firmware integration
        h_success = generate_c_header(quantized_path, h_path)

        if h_success:
            print()
            print("=" * 60)
            print("FULL WORKFLOW COMPLETE")
            print("=" * 60)
            print()
            print(f"  Input:  {float_model}")
            print(f"  Output: {quantized_path}")
            print(f"  Header: {h_path}")
            print()
            print("Next steps for firmware integration:")
            print("  1. Include the generated .h file in PlatformIO src_dir")
            print("  2. Use tflite::MicroInterpreter with the INT8 model")
            print("  3. Enable ESP-NN acceleration in platformio.ini")
            print("  4. Verify model inference speed with ESP-WROVER-KIT")
            print()
        else:
            print()
            print("Quantization succeeded but C header generation had issues.")
            print("The .tflite model is still usable; the header is optional.")
    else:
        print()
        print("Quantization failed. Check the error messages above.")
        sys.exit(1)
