# image captioning

# Required imports
import logging
import os
import time
import atexit
import subprocess
from typing import Optional, Dict, List, Any, Union
from PIL import Image

# Azure Computer Vision imports
from azure.cognitiveservices.vision.computervision import ComputerVisionClient
from azure.cognitiveservices.vision.computervision.models import OperationStatusCodes
from msrest.authentication import CognitiveServicesCredentials

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger('azure_ai')

# Global variables
picam2 = None  # Not used on Pi Zero 2 W
computervision_client = None

# Azure Configuration
AZURE_CV_SUBSCRIPTION_KEY = 'ee7d614c19934189a3fbc47ede9e7a5a'
AZURE_CV_ENDPOINT = 'https://eye1.cognitiveservices.azure.com/'

def initialize_azure_client() -> bool:
    """Initialize the Azure Computer Vision client."""
    global computervision_client
    try:
        logger.info("Initializing Azure Computer Vision client...")
        computervision_client = ComputerVisionClient(
            AZURE_CV_ENDPOINT,
            CognitiveServicesCredentials(AZURE_CV_SUBSCRIPTION_KEY)
        )
        logger.info("Azure Computer Vision client initialized successfully")
        return True
    except Exception as e:
        logger.error(f"Failed to initialize Azure Computer Vision client: {e}")
        return False

# Initialize Azure client on import
if computervision_client is None:
    initialize_azure_client()

# Cleanup function for camera resources
def cleanup_camera() -> None:
    """Clean up camera resources."""
    global picam2
    if picam2:
        try:
            if hasattr(picam2, 'started') and picam2.started:
                logger.info("Stopping camera during cleanup...")
                picam2.stop()
        except Exception as e:
            logger.error(f"Error during camera cleanup: {e}")

# Register cleanup function
atexit.register(cleanup_camera)

def capture_image_fallback(max_retries: int = 2) -> Optional[str]:
    """Enhanced camera capture with retries and optimized for Pi Zero 2 W.
    
    Args:
        max_retries: Maximum number of retry attempts
        
    Returns:
        str: Path to the captured image, or None if capture failed
    """
    # Create photos directory
    image_dir = os.path.join(os.path.expanduser("~"), "Desktop", "photos")
    os.makedirs(image_dir, exist_ok=True)
    image_path = os.path.join(image_dir, f"vision_capture_{int(time.time())}.jpg")
    
    logger.info(f"Starting image capture to: {image_path}")
    
    # Optimized camera commands for Pi Zero 2 W (Debian 12 / Trixie)
    camera_commands = [
        # libcamera-still (modern, well-supported)
        ["libcamera-still", "-o", image_path, 
         "--width", "1280", "--height", "720",
         "--timeout", "500",  # Reduced timeout for faster capture
         "--nopreview",
         "--immediate",  # Take picture immediately
         "--quality", "85"],  # Slightly reduced quality for speed
        
        # rpicam-still (legacy)
        ["rpicam-still", "-o", image_path,
         "--timeout", "500",
         "--nopreview",
         "--immediate",
         "--width", "1280",
         "--height", "720",
         "--quality", "85"],
         
        # fswebcam (last resort)
        ["fswebcam", "-r", "1280x720",
         "--no-banner",
         "--skip", "5",  # Skip frames for better quality
         "--jpeg", "85",
         image_path]
    ]
        
    # Check available camera tools once and cache
    available_tools = {}
    for tool in ["libcamera-still", "rpicam-still", "raspistill", "fswebcam"]:
        try:
            subprocess.run(
                [tool, "--help"], 
                stdout=subprocess.PIPE, 
                stderr=subprocess.PIPE, 
                timeout=1
            )
            available_tools[tool] = True
            logger.info(f"Found camera tool: {tool}")
        except Exception:
            available_tools[tool] = False
            logger.warning(f"Camera tool not found: {tool}")
    
    start_time = time.time()
    last_error = None
    
    # Try each command with retries
    for attempt in range(max_retries + 1):
        for cmd in camera_commands:
            tool_name = cmd[0]
            if not available_tools.get(tool_name, True):
                logger.debug(f"Skipping {tool_name} (not available)")
                continue
                
            try:
                logger.info(f"Attempt {attempt+1}: {tool_name}")
                
                # Run the capture command with timeout
                result = subprocess.run(
                    cmd, 
                    capture_output=True, 
                    text=True, 
                    timeout=10  # Shorter timeout
                )
                
                # Verify the image was created and has content
                if result.returncode == 0 and os.path.exists(image_path):
                    file_size = os.path.getsize(image_path)
                    logger.info(f"Captured {file_size} bytes with {tool_name}")
                    
                    if file_size < 5000:  # 5KB minimum size
                        logger.warning("Image too small, trying next method")
                        os.remove(image_path)
                        continue
                        
                    # Basic image validation
                    try:
                        with Image.open(image_path) as img:
                            # Auto-rotate if needed (for Pi camera)
                            if hasattr(img, '_getexif'):
                                exif = img._getexif()
                                if exif and 274 in exif:  # Orientation tag
                                    orientation = exif[274]
                                    if orientation == 3:
                                        img = img.rotate(180, expand=True)
                                    elif orientation == 6:
                                        img = img.rotate(270, expand=True)
                                    elif orientation == 8:
                                        img = img.rotate(90, expand=True)
                                    img.save(image_path, quality=85)
                        
                        duration = time.time() - start_time
                        logger.info(f"Capture successful in {duration:.2f}s using {tool_name}")
                        return image_path
                            
                    except Exception as img_error:
                        logger.error(f"Image validation failed: {img_error}")
                        if os.path.exists(image_path):
                            os.remove(image_path)
                
                else:
                    logger.warning(f"{tool_name} failed with return code {result.returncode}")
                    if os.path.exists(image_path):
                        os.remove(image_path)
                        
            except subprocess.TimeoutExpired:
                logger.warning(f"{tool_name} timed out")
                if os.path.exists(image_path):
                    os.remove(image_path)
            except Exception as e:
                last_error = str(e)
                logger.error(f"{tool_name} error: {last_error}")
                if os.path.exists(image_path):
                    os.remove(image_path)
        
        # If we get here, all capture methods failed
        error_msg = f"Failed to capture image after {attempt + 1} attempts"
        if last_error:
            error_msg += f": {last_error}"
        logger.error(error_msg)
        
        # If this was the last attempt, try OpenCV
        if attempt == max_retries - 1:
            # Ultimate fallback: try OpenCV
            logger.info("Trying OpenCV as ultimate fallback...")
            try:
                import cv2
                start_capture_cv = time.time()
                
                for camera_index in [0, 1, 2]:
                    try:
                        logger.info(f"Trying OpenCV camera index {camera_index}...")
                        cap = cv2.VideoCapture(camera_index)
                        
                        if cap.isOpened():
                            # Set resolution
                            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1024)
                            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 768)
                            
                            # Capture image
                            ret, frame = cap.read()
                            cap.release()
                            
                            if ret and frame is not None:
                                cv2.imwrite(image_path, frame)
                                
                                if os.path.exists(image_path) and os.path.getsize(image_path) > 1000:
                                    logger.info(f"✅ OpenCV capture successful using camera {camera_index}")
                                    # Rotate image if needed
                                    try:
                                        with Image.open(image_path) as img:
                                            rotated_img = img.rotate(90, expand=True)
                                            rotated_img.save(image_path)
                                    except Exception as rotate_error:
                                        logger.warning(f"Image rotation failed: {rotate_error}")
                                    
                                    duration_cv = time.time() - start_capture_cv
                                    logger.info(f"OpenCV capture duration: {duration_cv:.2f}s cam={camera_index}")
                                    return image_path
                        
                        cap.release()
                                
                    except Exception as e:
                        logger.error(f"OpenCV camera {camera_index} failed: {e}")
                        continue
                
                logger.error("All camera methods failed")
                return None
            
            except ImportError:
                logger.warning("OpenCV not available")
            except Exception as e:
                logger.error(f"OpenCV capture failed: {e}")
    
    return None

def capture_image_rpicam() -> Optional[str]:
    """Capture image using rpicam/raspistill as primary method for Pi Zero 2 W."""
    return capture_image_fallback()

def capture_image() -> Optional[str]:
    """Capture image using the best available method."""
    return capture_image_rpicam()

def analyze_local_image() -> Optional[str]:
    """Capture and analyze an image using Azure Computer Vision.
    
    Returns:
        str: Caption of the image, or None if analysis failed
    """
    image_path = capture_image()
    if not image_path:
        logger.error("Image capture failed, cannot analyze.")
        return None
    
    try:
        if not os.path.exists(image_path):
            logger.error(f"Image file does not exist: {image_path}")
            return None
            
        file_size = os.path.getsize(image_path)
        logger.debug(f"Analyzing image: {image_path}, size: {file_size} bytes")
        
        if file_size < 1000:
            logger.error(f"Image file too small: {file_size} bytes")
            return None
            
        with open(image_path, "rb") as image_stream:
            logger.info("Analyzing local image for caption...")
            try:
                analysis = computervision_client.analyze_image_in_stream(
                    image_stream,
                    visual_features=["Description", "Tags"],
                    language="en"
                )
                
                if analysis.description and analysis.description.captions:
                    caption = analysis.description.captions[0].text
                    logger.info(f"Caption found: {caption}")
                    return caption
                else:
                    logger.warning("No caption found in image analysis")
                    return None
                    
            except Exception as api_error:
                logger.error(f"Azure API call failed: {api_error}")
                return None
                
    except Exception as e:
        logger.error(f"Error during image analysis: {e}")
        return None

def ocr(image_path: Optional[str] = None) -> Optional[str]:
    """Perform OCR on an image.
    
    Args:
        image_path: Path to the image file. If None, captures a new image.
        
    Returns:
        str: Extracted text, or None if OCR failed
    """
    if image_path is None:
        image_path = capture_image()
        if not image_path:
            logger.error("Image capture failed, cannot perform OCR.")
            return None

    try:
        with open(image_path, "rb") as image_file:
            logger.info("Reading text from image...")
            
            # Start the async OCR call
            read_response = computervision_client.read_in_stream(
                image_file,
                raw=True,
                reading_order="basic"
            )
            
            # Get the operation location
            operation_location = read_response.headers["Operation-Location"]
            operation_id = operation_location.split("/")[-1]
            
            # Wait for the operation to complete
            start_time = time.time()
            while True:
                if time.time() - start_time > 30:  # 30 second timeout
                    logger.error("OCR operation timed out")
                    return None
                    
                result = computervision_client.get_read_result(operation_id)
                if result.status not in ['notStarted', 'running']:
                    break
                time.sleep(0.5)  # Reduced sleep time for faster response
                
            # Process the results
            if result.status == OperationStatusCodes.succeeded:
                all_text = []
                for page in result.analyze_result.read_results:
                    for line in page.lines:
                        all_text.append(line.text)
                
                if all_text:
                    logger.info(f"Extracted {len(all_text)} lines of text")
                    return "\n".join(all_text)
                else:
                    logger.info("No text found in image")
                    return None
            else:
                logger.error(f"OCR failed with status: {result.status}")
                return None
                
    except Exception as e:
        logger.error(f"Error during OCR: {e}")
        return None

def analyze_image_from_path(image_path: str) -> Optional[str]:
    """Analyze an existing local image and return a short caption.
    
    Args:
        image_path: Path to the image file
        
    Returns:
        str: Caption of the image, or None if analysis failed
    """
    if not image_path or not os.path.exists(image_path):
        logger.error(f"Invalid image path: {image_path}")
        return None
        
    try:
        with open(image_path, "rb") as image_stream:
            analysis = computervision_client.analyze_image_in_stream(
                image_stream,
                visual_features=["Description"],
                language="en"
            )
            
            if analysis.description and analysis.description.captions:
                caption = analysis.description.captions[0].text
                logger.info(f"Caption found: {caption}")
                return caption
            return None
            
    except Exception as e:
        logger.error(f"Error analyzing image: {e}")
        return None

def ocr_from_path(image_path: str) -> Optional[str]:
    """Run OCR on an existing local image.
    
    Args:
        image_path: Path to the image file
        
    Returns:
        str: Extracted text, or None if OCR failed
    """
    return ocr(image_path)

# Example usage
if __name__ == '__main__':
    # Test image capture and analysis
    print("Testing image capture and analysis...")
    caption = analyze_local_image()
    print(f"Analysis result: {caption}")
    
    # Test OCR
    print("\nTesting OCR...")
    text = ocr()
    print(f"OCR result: {text}")

#         print(f"Resulting Caption: {caption}")

#     else:

#         print("Captioning test failed or no caption found.")

#

#     print("\n--- Testing OCR ---")

#     text = ocr()

#     if text:

#         print(f"Resulting Text:\n{text}")

#     else:

#         print("OCR test failed or no text found.")

#

#     # Test capturing multiple times

#     print("\n--- Testing Multiple Captures ---")

#     for i in range(3):

#         print(f"Capture attempt {i+1}")

#         path = capture_image()

#         if path:

#             print(f"  Success: {path}")

#         else:

#             print("  Failed")

#         time.sleep(2) # Pause between attempts



