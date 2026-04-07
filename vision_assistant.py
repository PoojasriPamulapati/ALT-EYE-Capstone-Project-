import concurrent.futures
import google.generativeai as genai
import subprocess
try:
    import azure.cognitiveservices.speech as speechsdk
except Exception:
    speechsdk = None
import time
import os
import re
from PIL import Image
import threading
import sys
import json
import hashlib
import shutil
import socket
from datetime import datetime

# --- Device Context (Professional Assistive Technology) ---
DEVICE_CONTEXT = (
    "Device: Raspberry Pi Zero 2 W (ARM, limited CPU/RAM) running Raspberry Pi OS 32-bit based on Debian 12 (Trixie). "
    "Professional vision assistance system for visually impaired users. "
    "Headless environment (no GUI preview). Camera via rpicam-still preferred; fallback to libcamera-still, fswebcam, or OpenCV. "
    "Optimized capture resolution 1280x720 for speed and accuracy. "
    "Audio output uses espeak/espeak-ng via ALSA with professional voice settings. "
    "Azure Computer Vision API + Google Gemini AI for comprehensive analysis. "
    "GPIO button input uses BCM numbering (default pin 17). "
    "Responses must be professional, accurate, fast, and accessibility-compliant. "
    "Error handling and fallbacks are critical for assistive technology reliability."
)

# --- Professional Vision Assistant Configuration ---
# Google Gemini AI - Primary Vision Analysis
GEMINI_API_KEY = "AIzaSyArjLh7E87SA3PZH_rpzwVR2PY3yWsfcFs"

# Azure Computer Vision - OCR and Fallback Analysis
AZURE_CV_SUBSCRIPTION_KEY = 'ee7d614c19934189a3fbc47ede9e7a5a'
AZURE_CV_ENDPOINT = 'https://eye1.cognitiveservices.azure.com/vision/v3.2/analyze'

# Azure Speech Services - Voice Recognition
AZURE_SPEECH_KEY = "4SQh6IHA1arvrmSeS2cVIvN8vKiGzvdZyDpP1jYjgGZuyo5LtWPtJQQJ99BDACYeBjFXJ3w3AAAYACOGElWj"
AZURE_SPEECH_REGION = "eastus"

# --- Professional Voice Settings for Maximum Clarity ---
# Optimized for visually impaired users - clear, natural, fast
VOICE_SPEED = 125          # Slightly slower for clarity
VOICE_PITCH = 45           # Natural pitch variation
VOICE_AMPLITUDE = 190      # Clearer, louder output
VOICE_WORD_GAP = 1.0       # Natural pauses between words

# TTS Priority Order (fastest to highest quality)
TTS_ENGINES = [
    "espeak-ng",      # Fastest, most reliable
    "espeak",         # Fallback
    "pico2wave",      # Better quality, slower
    "piper"           # Best quality, slowest
]

# --- Global Variables ---
speaking = False
stop_speaking = threading.Event()
program_running = True
speech_recognizer = None
user_data = {"name": None, "pin": None, "memory": []}
USER_DATA_FILE = "user_data.json"
listen_for_stop_thread = None

# --- Visual Memory System ---
VISUAL_MEMORY_FILE = "visual_memory.json"
last_captured_image_path = None
last_captured_description = None

# --- GPIO Configuration ---
gpio_available = False
BUTTON_PIN = 17  # BCM pin number
BUTTON_ACTIVE_HIGH = False  # Active low button (button connects pin to GND)

# --- Initialize Services ---
print("Initializing services...")

# --- Initialize Gemini AI ---
gemini_model = None
GEMINI_QUOTA_EXCEEDED = False

if GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_GEMINI_API_KEY":
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        
        # Professional model names for vision analysis - LATEST MODELS
        model_names = [
            "gemini-2.5-flash",      # Latest, fastest, most accurate
            "gemini-2.0-flash",      # Previous generation (deprecated but available)
            "gemini-1.5-flash",      # Reliable fallback
            "gemini-1.5-pro",        # High quality fallback
            "gemini-pro-vision",       # Vision specialized
            "gemini-1.0-pro"         # Final fallback
        ]
        
        safety_settings = [
            {
                "category": "HARM_CATEGORY_HARASSMENT",
                "threshold": "BLOCK_NONE"
            },
            {
                "category": "HARM_CATEGORY_HATE_SPEECH", 
                "threshold": "BLOCK_NONE"
            },
            {
                "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                "threshold": "BLOCK_NONE"
            },
            {
                "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                "threshold": "BLOCK_NONE"
            }
        ]
        
        for model_name in model_names:
            try:
                gemini_model = genai.GenerativeModel(model_name, safety_settings=safety_settings)
                print(f"[GEMINI] Model initialized: {model_name}")
                break
            except Exception as model_error:
                print(f"[GEMINI] Model {model_name} failed: {model_error}")
                continue
        
        if not gemini_model:
            print("[GEMINI] All models failed, using Azure only")
            
    except Exception as e:
        print(f"[GEMINI] Initialization failed: {e}")
        gemini_model = None
else:
    print("[GEMINI] API key not configured")
    gemini_model = None

# Initialize chat session if Gemini is available
if gemini_model:
    try:
        chat = gemini_model.start_chat(history=[])
    except Exception as e:
        error_str = str(e).lower()
        if "quota" in error_str or "429" in error_str or "rate limit" in error_str or "limit" in error_str:
            print("[MODEL] Our model cannot respond as our free trial cloud was used. Please try again later.", flush=True)
            GEMINI_QUOTA_EXCEEDED = True
        else:
            print(f"[GEMINI] Error initializing chat: {e}", flush=True)
        gemini_model = None

# --- Professional TTS System for Raspberry Pi Zero 2W ---
# Natural, clear voice that works on your device

print("[TTS] Setting up natural voice TTS for Raspberry Pi Zero 2W...")

# Try flite (natural, lightweight voice)
try:
    result = subprocess.run(['flite', '-version'], capture_output=True, text=True)
    if result.returncode == 0:
        flite_available = True
        print("[TTS] Flite TTS available (natural voice)")
    else:
        flite_available = False
        print("[TTS] Flite not available")
except:
    flite_available = False
    print("[TTS] Flite not installed")

# Fallback to espeak with natural settings
try:
    result = subprocess.run(['espeak', '--version'], capture_output=True, text=True)
    if result.returncode == 0:
        espeak_available = True
        print("[TTS] espeak available (natural settings)")
    else:
        espeak_available = False
        print("[TTS] espeak not working")
except:
    espeak_available = False
    print("[TTS] espeak not available")

# Final fallback to pyttsx3
try:
    import pyttsx3
    engine = pyttsx3.init()
    pyttsx3_available = True
    print("[TTS] pyttsx3 available as final backup")
except Exception as e:
    print(f"[TTS] pyttsx3 failed: {e}")
    pyttsx3_available = False
    engine = None

print("[TTS] TTS setup complete - using natural voice system")



# Use espeak in a background thread for TTS (non-blocking, but prevents overlap)

# --- Optimized TTS for natural, clear, fast speech ---
def speak_espeak(text, force_block=False, is_recursive=False):
    """Professional TTS optimized for clarity, speed, and understandability.
    
    Args:
        text: The text to speak
        force_block: If True, blocks until speech is complete
        is_recursive: Internal flag to prevent double execution
    """
    if not text or not str(text).strip():
        return
    
    # Don't block the main thread for TTS
    if not force_block and not is_recursive:
        tts_thread = threading.Thread(
            target=speak_espeak,
            args=(text, True, True),
            daemon=True
        )
        tts_thread.start()
        return
    
    try:
        # Professional text preprocessing for maximum clarity
        safe_text = str(text).replace('"', '').replace("'", "")
        safe_text = re.sub(r'[\\*_`\[\]\(\)]', ' ', safe_text)
        safe_text = re.sub(r'\s+', ' ', safe_text).strip()
        
        # Add natural pauses for better understanding
        safe_text = safe_text.replace('.', '. ').replace(',', ', ')
        safe_text = re.sub(r'\s+', ' ', safe_text).strip()
        
        # Try espeak-ng first with professional settings
        espeak_exec = shutil.which('espeak-ng') or shutil.which('espeak')
        if espeak_exec:
            try:
                # Professional voice settings for maximum clarity
                cmd = [
                    espeak_exec,
                    '-v', 'en-us',           # English US accent
                    '-s', str(VOICE_SPEED),      # Optimized speed
                    '-a', str(VOICE_AMPLITUDE),  # Clear amplitude
                    '-p', str(VOICE_PITCH),       # Natural pitch
                    '-g', str(VOICE_WORD_GAP),     # Word gaps
                    '--stdout',                   # Output to stdout
                    safe_text
                ]
                
                # Direct speech with timeout
                result = subprocess.run(
                    cmd,
                    timeout=8,
                    stderr=subprocess.DEVNULL,
                    stdout=subprocess.PIPE
                )
                
                if result.returncode == 0:
                    # Play through aplay for better audio quality
                    aplay_cmd = ['aplay', '-q', '-D', 'plughw:0,0']
                    subprocess.run(
                        aplay_cmd,
                        input=result.stdout,
                        timeout=10,
                        stderr=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL
                    )
                    return
                else:
                    print(f"[TTS] espeak command failed: {result.returncode}")
                    
            except subprocess.TimeoutExpired:
                print("[TTS] espeak timeout, trying fallback")
            except Exception as e:
                print(f"[TTS] espeak error: {e}")
        
        # Fallback to pico2wave for better voice quality
        if shutil.which('pico2wave'):
            temp_wav = "/tmp/tts_output.wav"
            try:
                # Generate high-quality WAV
                subprocess.run(
                    ['pico2wave', '-w', temp_wav, '-l', 'en-US', safe_text],
                    timeout=8,
                    stderr=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    check=True
                )
                
                # Play with optimal audio settings
                subprocess.run(
                    ['aplay', '-q', '-D', 'plughw:0,0', '-r', '16000', temp_wav],
                    timeout=10,
                    stderr=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL
                )
                return
                
            except Exception as e:
                print(f"[TTS] pico2wave fallback failed: {e}")
                if os.path.exists(temp_wav):
                    try:
                        os.remove(temp_wav)
                    except:
                        pass
        
        # Final fallback - basic espeak
        if espeak_exec:
            try:
                subprocess.run(
                    [espeak_exec, '-v', 'en-us', '-s', '120', '-a', '180', safe_text],
                    timeout=8,
                    stderr=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL
                )
            except Exception as e:
                print(f"[TTS] Final fallback failed: {e}")
        else:
            print("[TTS] No TTS engine available")
            
    except Exception as e:
        print(f"[TTS] Critical error in speech: {e}")
    finally:
        # Cleanup temp files
        temp_wav = "/tmp/tts_output.wav"
        if os.path.exists(temp_wav):
            try:
                os.remove(temp_wav)
            except:
                pass

# Azure Speech Recognition (optional)
speech_recognizer = None
if speechsdk is None:
    print("Azure Speech SDK not available — speech recognition disabled.")
else:
    try:
        if not AZURE_SPEECH_KEY or AZURE_SPEECH_KEY == "YOUR_AZURE_SPEECH_KEY":
            raise ValueError("Azure Speech Key not configured.")
        if not AZURE_SPEECH_REGION or AZURE_SPEECH_REGION == "YOUR_AZURE_SPEECH_REGION":
            raise ValueError("Azure Speech Region not configured.")

        speech_config = speechsdk.SpeechConfig(subscription=AZURE_SPEECH_KEY, region=AZURE_SPEECH_REGION)
        audio_config = speechsdk.audio.AudioConfig(use_default_microphone=True)
        speech_recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, audio_config=audio_config)
        
        speech_recognizer.properties.set_property(
            speechsdk.PropertyId.SpeechServiceConnection_InitialSilenceTimeoutMs, "5000")
        speech_recognizer.properties.set_property(
            speechsdk.PropertyId.SpeechServiceConnection_EndSilenceTimeoutMs, "1000")
        
        print("Azure Speech Recognition initialized.")
    except ValueError as ve:
        print(f"Configuration Error: {ve}")
        speech_recognizer = None
    except Exception as e:
        print(f"Error initializing Azure Speech Recognition: {e}")
        speech_recognizer = None

# Azure Computer Vision
try:
    from azure_ai import capture_image
    print("Azure Computer Vision functions (capture_image) imported.")
except ImportError:
    print("Error: Could not import from azure_ai.py. Make sure it's in the correct path.")
    exit()
except Exception as e:
    print(f"Error setting up Azure CV functions: {e}")
    exit()

# --- Core Functions ---
def clean_markdown(text):
    """Removes common Markdown formatting for cleaner speech."""
    text = re.sub(r'(\*\*|__)(.*?)(\1)', r'\2', text)
    text = re.sub(r'(\*|_)(.*?)(\1)', r'\2', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
    text = re.sub(r'^\s*[-*_]{3,}\s*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*>\s?', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*#+\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'\n+', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'([.!?])\s*', r'\1 ', text)
    text = re.sub(r'([,;:])\s*', r'\1 ', text)
    text = text.strip()
    return text

def speak_with_piper(text):
    """Use Piper TTS for high-quality speech synthesis - Command-line only."""
    try:
        if stop_speaking.is_set():
            return True
        
        # Create unique temporary file
        temp_path = f"/tmp/piper_{int(time.time() * 1000)}.wav"
        
        # Clean text for shell command
        safe_text = text.replace('"', '\\"').replace('$', '\\$').replace('`', '\\`')
        
        # Piper synthesis command
        cmd = f'echo "{safe_text}" | python3 -m piper --model {PIPER_MODEL_PATH} --output_file {temp_path}'
        
        # Run synthesis
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        
        if result.returncode == 0 and os.path.exists(temp_path):
            # Play audio
            play_result = subprocess.run(['aplay', temp_path], capture_output=True)
            if play_result.returncode != 0:
                subprocess.run(['paplay', temp_path], capture_output=True)
            
            # Clean up
            try:
                os.unlink(temp_path)
            except:
                pass
            return True
        else:
            print(f"Piper synthesis failed: {result.stderr}")
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except:
                pass
            return False
    except Exception as e:
        print(f"Piper error: {e}")
        return False

def speak_with_pyttsx3(text):
    """Fallback wrapper kept for compatibility - use espeak instead."""
    try:
        speak_espeak(text)
        return True
    except Exception as e:
        print(f"espeak fallback error: {e}")
        return False

def listen_for_stop():
    """Continuously listens for stop commands while speaking."""
    global speaking, stop_speaking, listen_for_stop_thread
    # If Azure Speech SDK is available, prefer voice stop commands
    if speechsdk:
        stop_words = ["stop", "hey stop", "stop it", "ok stop", "ok"]
        while speaking and not stop_speaking.is_set():
            try:
                temp_config = speechsdk.SpeechConfig(subscription=AZURE_SPEECH_KEY, region=AZURE_SPEECH_REGION)
                temp_audio = speechsdk.audio.AudioConfig(use_default_microphone=True)
                temp_recognizer = speechsdk.SpeechRecognizer(speech_config=temp_config, audio_config=temp_audio)
                result = temp_recognizer.recognize_once_async().get()
                if result.reason == speechsdk.ResultReason.RecognizedSpeech:
                    text = result.text.lower().strip()
                    if any(stop_word == text or stop_word in text for stop_word in stop_words):
                        print("Stop command detected via speech!")
                        stop_speaking.set()
                        speaking = False
                        break
            except Exception as e:
                # If speech recognition fails, fall back to small sleep and loop
                time.sleep(0.1)
                continue
    else:
        # No speech SDK: fall back to checking stdin and GPIO for stop
        import select
        while speaking and not stop_speaking.is_set():
            try:
                if sys.stdin in select.select([sys.stdin], [], [], 0.1)[0]:
                    _ = sys.stdin.readline()
                    print("Stop detected via Enter key")
                    stop_speaking.set()
                    speaking = False
                    break
                # If GPIO button pressed, the main loop sets stop via interrupt_event
            except Exception:
                time.sleep(0.1)
                continue

    listen_for_stop_thread = None
    print("[DEBUG] listen_for_stop thread exited.")

def speak(text, is_error=False, interrupt_event=None, interrupt_callback=None):
    """Clear, meaningful speech optimized for visually impaired users."""
    global speaking, stop_speaking

    if not text:
        print("Assistant: (No text to speak)")
        return

    cleaned_text = clean_markdown(str(text))
    print(f"Assistant: [SPEAKING] {cleaned_text[:60]}{'...' if len(cleaned_text) > 60 else ''}", flush=True)

    try:
        speaking = True
        stop_speaking.clear()
        
        # Split long text into shorter sentences for better processing
        sentences = []
        if len(cleaned_text) > 60:
            # Split into sentences with better punctuation
            import re
            # Split on sentence endings, but keep punctuation
            sentences = re.split(r'([.!?]+)', cleaned_text)
            # Rejoin punctuation with sentences
            cleaned_sentences = []
            current_sentence = ""
            for i, part in enumerate(sentences):
                current_sentence += part
                if i % 2 == 1:  # This is punctuation
                    cleaned_sentences.append(current_sentence.strip())
                    current_sentence = ""
                elif i == len(sentences) - 1:  # Last part
                    cleaned_sentences.append(current_sentence.strip())
            sentences = [s.strip() for s in cleaned_sentences if s.strip()]
        else:
            sentences = [cleaned_text]
        
        # Speak each sentence with clear, meaningful settings
        for sentence in sentences:
            if not sentence.strip():
                continue
                
            # Try flite first with clear, meaningful settings
            if flite_available:
                try:
                    print(f"[TTS] Using Flite TTS (clear meaningful voice)", flush=True)
                    # Use clear, natural settings for better communication
                    cmd = ['flite', '-voice', 'slt', '-t', sentence]
                    subprocess.run(cmd, timeout=12, check=True)
                    print(f"[TTS] Flite TTS completed successfully", flush=True)
                    # Meaningful pause between sentences
                    time.sleep(0.5)
                    continue
                except Exception as e:
                    print(f"[TTS] Flite failed: {e}, trying espeak", flush=True)
            
            # Fallback to espeak with clear, meaningful settings
            try:
                print(f"[TTS] Using espeak (clear meaningful voice)", flush=True)
                # Clear, meaningful settings for visually impaired users
                cmd = [
                    'espeak', 
                    '-s', '90',            # Slower speed for clarity (90 WPM)
                    '-a', '170',           # Clear volume
                    '-p', '45',            # Natural pitch variation
                    '-ven',                # English voice
                    '-g', '20',            # Good gap between words
                    '-k', '25',            # Proper emphasis on words
                    sentence
                ]
                subprocess.run(cmd, timeout=10, check=True)
                print(f"[TTS] espeak completed successfully", flush=True)
                # Meaningful pause between sentences
                time.sleep(0.6)
                continue
            except Exception as e:
                print(f"[TTS] espeak failed: {e}", flush=True)
        
        speaking = False
        stop_speaking.set()
        
    except Exception as e:
        print(f"[ERROR] Speech system error: {e}", flush=True)
        speaking = False
        stop_speaking.set()
    
    print("[DEBUG] Speech complete", flush=True)

def listen():
    """Listens for user input and returns the recognized text."""
    try:
        # If speech SDK is available, use it; otherwise fall back to stdin
        if speechsdk:
            print("Listening (Azure Speech)...")
            temp_config = speechsdk.SpeechConfig(subscription=AZURE_SPEECH_KEY, region=AZURE_SPEECH_REGION)
            temp_audio = speechsdk.audio.AudioConfig(use_default_microphone=True)
            temp_recognizer = speechsdk.SpeechRecognizer(speech_config=temp_config, audio_config=temp_audio)
            temp_recognizer.properties.set_property(
                speechsdk.PropertyId.SpeechServiceConnection_InitialSilenceTimeoutMs, "10000")
            temp_recognizer.properties.set_property(
                speechsdk.PropertyId.SpeechServiceConnection_EndSilenceTimeoutMs, "2000")
            result = temp_recognizer.recognize_once_async().get()
            print(f"[DEBUG] Recognizer result: '{getattr(result, 'text', '')}' (Reason: {getattr(result, 'reason', None)})")
            if getattr(result, 'reason', None) == getattr(speechsdk.ResultReason, 'RecognizedSpeech', None):
                text = result.text.strip()
                print(f"User: {text}")
                if text.lower() in ["goodbye", "good bye", "bye", "exit", "quit"]:
                    speak("Goodbye! Have a great day!")
                    global program_running
                    program_running = False
                    return None
                return text
            return None
        else:
            print("Listening via keyboard (press Enter to submit)...")
            line = input()
            if not line:
                return None
            return line.strip()
    except Exception as e:
        print(f"Error in listen function: {e}")
        return None

# --- Action Functions ---
def handle_describe_intent():
    """Captures image and provides 3-4 line natural scene description."""
    from azure_ai import analyze_local_image as get_image_caption_azure
    
    # Get basic caption first
    caption = get_image_caption_azure()
    if not caption:
        return "Sorry, I couldn't describe the image."
    
    # Enhance with detailed analysis for better scene understanding
    try:
        image_path = capture_image()
        if image_path:
            img = Image.open(image_path)
            
            # Enhanced prompt for detailed scene description
            enhanced_prompt = f"""You are describing this scene to a visually impaired person. 
Based on the initial analysis "{caption}", provide a natural 3-4 line description:

Line 1: What type of scene this is (indoor/outdoor, room type, location)
Line 2: Main objects and people visible with their positions
Line 3: Important details about lighting, colors, and atmosphere
Line 4: Any notable features or activities happening

Speak naturally and clearly. Focus on what matters most for understanding the scene."""
            
            response = gemini_model.generate_content([enhanced_prompt, img])
            enhanced_desc = response.text.strip()
            
            # Format into clean lines
            lines = [line.strip() for line in enhanced_desc.split('\n') if line.strip()]
            if len(lines) >= 3:
                return ' '.join(lines[:4])  # Take first 4 lines max
            else:
                return enhanced_desc
                
    except Exception as e:
        print(f"Enhanced description failed: {e}")
        
    # Fallback to basic caption
    return f"I see: {caption}"

def handle_read_intent():
    """Professional-grade text reading with comprehensive information extraction."""
    from azure_ai import ocr as read_text_from_image_azure
    text_found = read_text_from_image_azure()
    if not text_found:
        return "No readable text detected. Please ensure text is clear and well-lit, then try again."
    
    cleaned_ocr = clean_markdown(text_found)
    text_compact = " ".join(line.strip() for line in str(text_found).splitlines())
    
    # Professional information extraction system
    extracted_info = []
    
    # Enhanced price detection with multiple formats
    import re
    price_patterns = [
        r"(mrp|maximum\s*retail\s*price)\s*[:\-]?\s*(rs\.?|₹|inr|rupees?)\s*([0-9]+(?:\.[0-9]{1,2})?)",
        r"(price|cost|rate|amount)\s*[:\-]?\s*(rs\.?|₹|inr)?\s*([0-9]+(?:\.[0-9]{1,2})?)",
        r"(rs\.?|₹|inr|rupees?)\s*([0-9]+(?:\.[0-9]{1,2})?)",
        r"([0-9]+(?:\.[0-9]{1,2})?\s*(rs\.?|₹|inr|rupees?)"
    ]
    
    for pattern in price_patterns:
        match = re.search(pattern, text_compact, re.IGNORECASE)
        if match:
            amount = match.group(3) if match.lastindex and match.lastindex >= 3 else match.group(2)
            extracted_info.append(f"Price: ₹{amount}")
            break
    
    # Comprehensive date detection
    date_patterns = [
        # Expiry dates
        r"(exp|expiry|expire|best\s*before|use\s*by|valid\s*thru|valid\s*till)\s*[:\-]?\s*([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{2,4})",
        # Manufacturing dates
        r"(mfg|mfd|manufactured|packed|production|date\s*of\s*manufacture|manufacturing\s*date)\s*(date|on)?\s*[:\-]?\s*([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{2,4})"
    ]
    
    for pattern in date_patterns:
        match = re.search(pattern, text_compact, re.IGNORECASE)
        if match:
            date_text = match.group(2) if match.lastindex >= 2 else match.group(1)
            date_type = "Expiry" if "exp" in match.group(1).lower() or "best" in match.group(1).lower() else "Manufactured"
            extracted_info.append(f"{date_type}: {date_text}")
            break
    
    # Professional brand/product identification
    lines = [line.strip() for line in str(text_found).splitlines() if line.strip()]
    if lines:
        # Skip common headers and identify brand/product names
        exclude_patterns = [
            r'^(mrp|price|exp|mfg|net|weight|ingredients|nutrition|direction|usage|storage)',
            r'^[0-9]',  # Lines starting with numbers
            r'^[a-z]\.$',  # Single letters
            r'^[^\w]{1,2}$'  # Special characters
        ]
        
        brand_candidates = []
        for line in lines[:8]:  # Check first 8 lines for brand
            if not any(re.search(pattern, line, re.IGNORECASE) for pattern in exclude_patterns):
                if 3 <= len(line) <= 40 and re.search(r'[A-Za-z]', line):
                    # Likely brand or product name
                    brand_candidates.append(line)
        
        if brand_candidates:
            extracted_info.append(f"Brand/Product: {brand_candidates[0]}")
    
    # Additional important information detection
    # Contact information
    contact_patterns = [
        r"(customer\s*care|support|helpline|contact)\s*[:\-]?\s*([0-9\s\-\+\(\)]{6,})",
        r"([0-9\s\-\+\(\)]{6,})\s*(customer\s*care|support|helpline)"
    ]
    
    for pattern in contact_patterns:
        match = re.search(pattern, text_compact, re.IGNORECASE)
        if match:
            contact = match.group(2) if match.lastindex >= 2 else match.group(1)
            extracted_info.append(f"Contact: {contact.strip()}")
            break
    
    # Professional response formatting
    if extracted_info:
        info_summary = " | ".join(extracted_info)
        return f"Critical information: {info_summary}. Complete text: {cleaned_ocr}"
    else:
        # If no specific info found, provide full text with context
        return f"Text content: {cleaned_ocr}"

def handle_currency_intent():
    """Professional currency detection with multi-note analysis and total calculation."""
    image_path = capture_image()
    if not image_path:
        return "Currency detection unavailable. Please check camera and try again."
    try:
        print(f"[CURRENCY] Analyzing currency in image {image_path}...")
        img = Image.open(image_path)
        
        # Professional currency analysis prompt
        prompt = """You are a currency detection specialist for assistive technology. 
Analyze this image with professional accuracy:

1. Identify if currency is present
2. Determine country and currency type
3. For Indian currency: Identify exact denomination (10, 20, 50, 100, 200, 500, 2000 rupees)
4. Count all visible notes/coins of each denomination
5. Calculate total amount accurately
6. Verify authenticity indicators if visible

CRITICAL: Respond ONLY in this exact format:
"Currency Detected: Indian [denomination] Rupee note(s) - Total: ₹[amount]"
OR
"Currency Detected: [currency type] - Total: [amount]"
OR
"No currency detected in this image"

Professional standards:
- Be 100% accurate about denomination
- Count all visible currency items
- Calculate exact total
- If uncertain, say "No currency detected"
- No conversational filler - direct, factual response"""

        response = gemini_model.generate_content([prompt, img])
        result = response.text.strip()
        
        # Validate response format and content
        if "currency detected" in result.lower():
            # Ensure proper formatting for accessibility
            if "indian" in result.lower() and "rupee" in result.lower():
                return result
            elif "total:" in result.lower():
                return result
            else:
                return "Currency detected but type unclear. Please position currency clearly and try again."
        else:
            return "No currency detected in this image. Please ensure currency is visible and well-lit."
            
    except FileNotFoundError:
        print(f"[ERROR] Currency image file not found: {image_path}")
        return "System error: Image file not found. Please try again."
    except Exception as e:
        print(f"[ERROR] Currency detection failed: {e}")
        return "Currency detection temporarily unavailable. Please try again in a moment."

def handle_vqa_intent(command):
    """Captures image and answers a visual question using Gemini."""
    vqa_triggers = ["what is", "what are", "is there", "are there", "can you see", "how many", "what color", "tell me about", "describe the"]
    question = command
    for trigger in vqa_triggers:
        if command.lower().startswith(trigger):
            question = command
            break
        elif f"about this image {trigger}" in command.lower():
            question = command.split(trigger, 1)[-1].strip()
            break
        elif f"in this image {trigger}" in command.lower():
            question = command.split(trigger, 1)[-1].strip()
            break

    image_path = capture_image()
    if not image_path:
        return "Sorry, I couldn't capture the image to answer your question."
    try:
        print(f"Sending image {image_path} and question '{question}' to AI for VQA...")
        img = Image.open(image_path)
        response = gemini_model.generate_content([question, img])
        return response.text
    except FileNotFoundError:
        print(f"Error: Image file not found at {image_path}")
        return "Sorry, the captured image file was not found."
    except Exception as e:
        print(f" VQA error: {e}")
        if hasattr(e, 'response') and hasattr(e.response, 'prompt_feedback'):
            print(f" prompt feedback: {e.response.prompt_feedback}")
            return "I cannot answer that question based on the image due to safety guidelines."
        return "Sorry, I encountered an error trying to answer your question about the image."


def handle_visual_request(command):
    """Capture one image and answer targeted visual requests with high accuracy.
    - If the command implies reading text (mrp, price, expiry, ingredients, read), run OCR and extract the asked info.
    - Otherwise, run captioning or VQA for general 'what is/see/check' questions.
    """
    global last_captured_image_path, last_captured_description
    
    command_lower = command.lower().strip()

    # Capture once
    image_path = capture_image()
    if not image_path:
        return "Sorry, I couldn't capture the image to answer that."
    
    # Update global tracking
    last_captured_image_path = image_path
    last_captured_description = None

    # First, check if we recognize any saved objects
    recognition_result = recognize_saved_objects(image_path)
    if recognition_result:
        # Get description for future reference
        last_captured_description = get_image_description(image_path)
        return f"I recognize {recognition_result}"

    # Decide OCR vs caption/VQA
    ocr_triggers = [
        "read", "mrp", "price", "expiry", "expire", "manufacture", "mfg",
        "ingredients", "instruction", "serial", "model", "spec", "text", "label"
    ]

    try:
        if any(t in command_lower for t in ocr_triggers):
            # OCR path
            from azure_ai import ocr_from_path
            text_found = ocr_from_path(image_path)
            if not text_found:
                return "Sorry, I couldn't read any clear text."

            # Extract targeted info heuristically for key asks
            text_compact = " ".join(line.strip() for line in str(text_found).splitlines())

            # Heuristics: MRP / Price
            if any(k in command_lower for k in ["mrp", "price", "cost", "rupees", "rs", "₹"]):
                import re
                price_match = re.search(r"(mrp|price)\s*[:\-]?\s*(rs\.?|₹)?\s*([0-9]+(?:\.[0-9]{1,2})?)", text_compact, re.IGNORECASE)
                if not price_match:
                    price_match = re.search(r"(rs\.?|₹)\s*([0-9]+(?:\.[0-9]{1,2})?)", text_compact, re.IGNORECASE)
                if price_match:
                    amount = price_match.group(3) if price_match.lastindex and price_match.lastindex >= 3 else price_match.group(2)
                    return f"I think the price is {amount} rupees."

            # Heuristics: Expiry
            if any(k in command_lower for k in ["expiry", "expire", "best before", "use by"]):
                import re
                exp_match = re.search(r"(exp|expiry|use by|best before)[:\-\s]*([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{2,4})", text_compact, re.IGNORECASE)
                if exp_match:
                    return f"Expiry appears to be {exp_match.group(2)}."

            # Heuristics: Battery percentage (text on device)
            if any(k in command_lower for k in ["battery", "percentage", "percent"]):
                import re
                bat_match = re.search(r"([0-9]{1,3})\s*%", text_compact)
                if bat_match:
                    return f"Battery shows {bat_match.group(1)} percent."

            # Heuristics: Manufacturing / Packed date
            if any(k in command_lower for k in [
                "manufacturing", "manufactured", "mfg", "mfd", "packed", "packaged", "pkd", "manf", "manufacture date", "made on"
            ]):
                import re
                mfg_match = re.search(r"(mfg|mfd|manufactured\s*on|manufacturing\s*date|packed\s*on|packaged\s*on|pkd|pd|manf\s*date)[:\-\s]*([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4}|[A-Za-z]{3,9}\s+[0-9]{1,2},?\s+[0-9]{2,4})", text_compact, re.IGNORECASE)
                if mfg_match:
                    return f"Manufacturing date appears to be {mfg_match.group(2)}."

            # Heuristics: Ingredients list
            if any(k in command_lower for k in ["ingredient", "ingredients", "composition", "contains"]):
                lines = [ln.strip() for ln in str(text_found).splitlines()]
                # Find the line with Ingredients
                start_idx = -1
                for idx, ln in enumerate(lines):
                    if re.search(r"^\s*ingredients\b|\bcomposition\b|\bcontains\b", ln, re.IGNORECASE):
                        start_idx = idx
                        break
                if start_idx != -1:
                    # Collect lines until a new section header or empty line
                    collected = []
                    section_stop = re.compile(r"^(allergen|allergy|nutrition|nutritional|direction|usage|storage|manufactured|mfg|net\s*wt|mrp|exp|expiry|best\s*before|use\s*by)\b", re.IGNORECASE)
                    for ln in lines[start_idx:start_idx+12]:  # limit to next ~12 lines
                        if section_stop.search(ln):
                            break
                        if ln.strip():
                            collected.append(ln)
                    if collected:
                        # Remove leading header word
                        collected[0] = re.sub(r"^(ingredients|composition|contains)\s*[:\-]?\s*", "", collected[0], flags=re.IGNORECASE)
                        text_out = " ".join(collected)
                        return f"Ingredients: {clean_markdown(text_out)}"

            # Heuristics: Brand / Model
            if any(k in command_lower for k in ["brand", "company", "manufacturer", "model", "model number", "sku", "product name", "name"]):
                import re
                lines = [ln.strip() for ln in str(text_found).splitlines() if ln.strip()]
                brand = None
                model = None
                # Direct label extraction
                for ln in lines:
                    if not brand:
                        m = re.search(r"\bbrand\b\s*[:\-]\s*(.+)", ln, re.IGNORECASE)
                        if m:
                            brand = m.group(1).strip()
                    if not model:
                        m = re.search(r"\bmodel\s*(no\.?|number|#)?\b\s*[:\-]\s*([A-Za-z0-9][A-Za-z0-9\-_/\.]+)", ln, re.IGNORECASE)
                        if m:
                            model = m.group(2).strip()
                    if brand and model:
                        break
                # Fallback brand guess from top lines
                if not brand and lines:
                    for ln in lines[:3]:
                        if re.match(r"^(mrp|ingredients|expiry|exp|mfg|mfd|net\s*wt|use\s*by|nutrition)\b", ln, re.IGNORECASE):
                            continue
                        if 2 <= len(ln) <= 40 and re.search(r"[A-Za-z]", ln):
                            brand = ln.strip()
                            break
                # Fallback model guess
                if not model:
                    for ln in lines[:8]:
                        m = re.search(r"\b(SKU|Model|Model\s*No\.?|Model\s*Number|Part\s*No\.?|PN|P\/N)\b\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/\.]+)", ln, re.IGNORECASE)
                        if m:
                            model = m.group(2).strip()
                            break
                if brand and model:
                    return f"Brand appears to be '{brand}', model '{model}'."
                if brand:
                    return f"Brand appears to be '{brand}'."
                if model:
                    return f"Model appears to be '{model}'."

            # Default OCR return
            cleaned_ocr = clean_markdown(text_found)
            return f"Here's what I could read: {cleaned_ocr}"
        else:
            # Caption / VQA path
            try:
                from azure_ai import analyze_image_from_path
                caption = analyze_image_from_path(image_path)
                last_captured_description = caption
            except Exception:
                caption = None

            if caption and any(k in command_lower for k in ["what is", "what are", "how many", "color", "who", "which"]):
                try:
                    img = Image.open(image_path)
                    response = gemini_model.generate_content([command, img])
                    last_captured_description = response.text
                    return response.text
                except Exception:
                    pass

            if caption:
                last_captured_description = caption
                return f"I see: {caption}"

            # Fallback to VQA if caption not helpful
            try:
                img = Image.open(image_path)
                response = gemini_model.generate_content([command, img])
                last_captured_description = response.text
                return response.text
            except Exception as e:
                print(f"Visual request error: {e}")
                return "Sorry, I couldn't analyze the image this time."
    except Exception as e:
        print(f"handle_visual_request error: {e}")
        return "Sorry, I had trouble understanding the image."

def handle_chat_intent(command):
    """Handles general conversation using Gemini (no image)."""
    try:
        command_str = str(command)
        response = chat.send_message(command_str)
        return response.text
    except Exception as e:
        print(f"Gemini chat error: {e}")
        if "response.prompt_feedback" in str(e):
            return "I cannot provide a response to that due to safety guidelines."
        return "Sorry, I had trouble processing that. Can you try asking differently?"

def load_visual_memory():
    """Load visual memory from file."""
    try:
        if os.path.exists(VISUAL_MEMORY_FILE):
            with open(VISUAL_MEMORY_FILE, 'r') as f:
                return json.load(f)
    except Exception as e:
        print(f"Error loading visual memory: {e}")
    return {"objects": {}, "images": {}, "descriptions": {}}

def save_visual_memory(memory_data):
    """Save visual memory to file."""
    try:
        with open(VISUAL_MEMORY_FILE, 'w') as f:
            json.dump(memory_data, f, indent=4)
    except Exception as e:
        print(f"Error saving visual memory: {e}")

def get_image_description(image_path, command_context=None):
    """Enhanced image analysis with detailed, structured descriptions.
    
    Args:
        image_path: Path to the image file
        command_context: Optional context from the user's command
        
    Returns:
        str: Detailed natural language description of the image
    """
    global GEMINI_QUOTA_EXCEEDED, gemini_model
    
    # Check if image exists and is valid
    if not os.path.exists(image_path):
        print(f"[ERROR] Image not found: {image_path}")
        return "I couldn't access the captured image. Please try again."
        
    try:
        # Check if image is valid and get basic properties
        with Image.open(image_path) as img:
            img.verify()
            width, height = img.size
            mode = img.mode
            format = img.format
            size_kb = os.path.getsize(image_path) / 1024
    except Exception as e:
        print(f"[ERROR] Invalid image file: {e}")
        return "The captured image appears to be corrupted. Please try again."
    
    # Default response if all else fails
    default_response = "I can see the image, but I'm having trouble analyzing it right now."
    
    # Try Gemini first (if available and quota not exceeded)
    if not GEMINI_QUOTA_EXCEEDED and gemini_model is not None:
        try:
            print("[ANALYSIS] Using Gemini for detailed analysis...")
            with Image.open(image_path) as img:
                # Resize large images for faster processing
                max_size = (1024, 1024)
                img.thumbnail(max_size, Image.Resampling.LANCZOS)
                
                # Professional-grade prompt for comprehensive scene analysis
                prompt = (
                    "You are a professional vision assistant for visually impaired users. "
                    "Provide exactly 2-3 lines that are immediately useful:\n\n"
                    "Line 1: Main scene/objects (what's visible)\n"
                    "Line 2: Important details (colors, positions, text)\n"
                    "Line 3: Safety/actionable info (if relevant)\n\n"
                    "Be concise, clear, and helpful. Maximum 50 words total."
                )
                
                # Add command context if available
                if command_context:
                    prompt += f"\n\nUser's request: {command_context}\n\n"
                else:
                    prompt += "\n\nPlease describe what you see in detail:"
                
                # Generate the description with timeout
                try:
                    response = gemini_model.generate_content([prompt, img])
                    if response and hasattr(response, 'text'):
                        description = response.text.strip()
                        if description:
                            return description
                            
                except Exception as gen_error:
                    print(f"[WARN]  generation failed: {gen_error}")
                    # Continue to fallback if generation fails
                        
        except Exception as e:
            error_msg = str(e).lower()
            if any(q in error_msg for q in ["quota", "429", "rate limit", "limit"]):
                print("[MODEL] Our model cannot respond as our free trial cloud was used. Please try again later.", flush=True)
                GEMINI_QUOTA_EXCEEDED = True
            else:
                print(f"[ANALYSIS] Analysis failed: {e}", flush=True)
    
    # Fall back to Azure Computer Vision with enhanced analysis
    print("[ANALYSIS] Using Azure Computer Vision for detailed image analysis")
    try:
        from azure_ai import analyze_image_from_path, ocr_from_path, computervision_client, initialize_azure_client
        import concurrent.futures
            
        # Ensure Azure client is initialized
        if computervision_client is None:
            if not initialize_azure_client():
                print("[ERROR] Failed to initialize Azure Computer Vision client")
                return "I'm having trouble connecting to the image analysis service right now."
        
        def get_detailed_analysis():
            """Generate a detailed, natural language description of the image using Azure CV."""
            try:
                # Ensure client is available
                if computervision_client is None:
                    if not initialize_azure_client():
                        return "I'm having trouble connecting to the image analysis service right now."
                
                # Get detailed analysis with additional visual features
                with open(image_path, "rb") as image_stream:
                    analysis = computervision_client.analyze_image_in_stream(
                        image_stream,
                        visual_features=["Description", "Tags", "Color", "ImageType", "Objects", "Faces", "Adult", "Categories"],
                        language="en",
                        model_version="latest"
                    )
                
                # Build natural language description
                description_parts = []
                
                # 1. Start with main subject and confidence
                if analysis.description and analysis.description.captions:
                    caption = analysis.description.captions[0]
                    confidence = int(caption.confidence * 100) if hasattr(caption, 'confidence') else 0
                    if confidence > 50:  # Only mention confidence if it's reasonably high
                        description_parts.append(f"I can see {caption.text.capitalize()}")
                
                # 2. Add details about people with more natural phrasing
                if hasattr(analysis, 'faces') and analysis.faces:
                    people = []
                    for face in analysis.faces:
                        person_desc = []
                        if hasattr(face, 'gender') and face.gender:
                            person_desc.append(face.gender.lower())
                        if hasattr(face, 'age') and face.age:
                            person_desc.append(f"around {face.age} years old")
                        if person_desc:
                            people.append("a " + " ".join(person_desc))
                    
                    if people:
                        people_text = ", ".join(people[:-1])
                        if len(people) > 1:
                            people_text += f", and {people[-1]}"
                        else:
                            people_text = people[0]
                        description_parts.append(f"In the image, there appears to be {people_text}.")
                
                # 3. Add objects with more context
                if hasattr(analysis, 'objects') and analysis.objects:
                    objects = [obj.object_property for obj in analysis.objects if hasattr(obj, 'object_property')]
                    if objects:
                        obj_text = ", ".join(objects[:-1])
                        if len(objects) > 1:
                            obj_text += f", and {objects[-1]}"
                        else:
                            obj_text = objects[0]
                        description_parts.append(f"The scene includes {obj_text}.")
                
                # 4. Add environment and setting with more natural flow
                if hasattr(analysis, 'tags') and analysis.tags:
                    # Get high-confidence tags and filter out duplicates
                    high_confidence_tags = [tag.name for tag in analysis.tags 
                                          if tag.confidence > 0.7 and 
                                          not any(tag.name.lower() in part.lower() for part in description_parts)]
                    
                    if high_confidence_tags:
                        tags_text = ", ".join(high_confidence_tags[:5])
                        description_parts.append(f"The setting looks {tags_text}.")
                
                # 5. Add color information with more natural phrasing
                if hasattr(analysis, 'color') and analysis.color:
                    if hasattr(analysis.color, 'dominant_colors') and analysis.color.dominant_colors:
                        colors = analysis.color.dominant_colors[:3]
                        if colors:
                            description_parts.append(f"The main colors in the image are {', '.join(colors)}.")
                
                # 6. Add image type information
                if hasattr(analysis, 'image_type') and analysis.image_type:
                    img_types = []
                    if analysis.image_type.clip_art_type > 0:
                        img_types.append("clip art")
                    if analysis.image_type.line_drawing_type > 0:
                        img_types.append("line drawing")
                    if img_types:
                        description_parts.append(f"This appears to be a {' or '.join(img_types)} image.")
                
                # 7. Add adult content warning if needed
                if hasattr(analysis, 'adult') and analysis.adult:
                    if analysis.adult.is_adult_content:
                        description_parts.append("Note: This image may contain adult content.")
                    if analysis.adult.is_racy_content:
                        description_parts.append("Note: This image may contain suggestive content.")
                
                # 8. Add text content if available
                if hasattr(analysis, 'text') and analysis.text:
                    text_content = analysis.text.strip()
                    if len(text_content) > 100:  # If text is long, summarize
                        text_content = text_content[:97] + "..."
                    if text_content:
                        description_parts.append(f"There's some text that reads: {text_content}")
                
                # Combine all parts with proper spacing and formatting
                if not description_parts:
                    return "I can see the image but I'm having trouble describing it in detail."
                
                # Join with appropriate punctuation and capitalization
                full_description = ". ".join(part[0].upper() + part[1:] if part else "" for part in description_parts)
                full_description = re.sub(r'\.\.+', '.', full_description)  # Remove duplicate periods
                return full_description
                
            except Exception as e:
                print(f"[ERROR] Detailed analysis failed: {e}")
                return "I can see the image, but I'm having some trouble analyzing it right now. Please try again."
        
        # Run OCR and detailed analysis in parallel
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            # Start OCR
            ocr_future = executor.submit(ocr_from_path, image_path)
            # Start detailed analysis
            analysis_future = executor.submit(get_detailed_analysis)
            
            # Get results with timeouts
            ocr_text = None
            detailed_analysis = None
            
            try:
                ocr_text = ocr_future.result(timeout=15)
                if ocr_text:
                    print(f"[INFO] Extracted text: {ocr_text}")
            except Exception as e:
                print(f"[WARN] OCR failed: {e}")
            
            try:
                detailed_analysis = analysis_future.result(timeout=15)
            except Exception as e:
                print(f"[WARN] Detailed analysis failed: {e}")
                detailed_analysis = default_response
            
            # Combine results
            if ocr_text and detailed_analysis:
                return f"{detailed_analysis} Here's the text I found: {ocr_text}"
            elif ocr_text:
                return f"I found this text in the image: {ocr_text}"
            elif detailed_analysis:
                return detailed_analysis
            else:
                return default_response
                
    except Exception as e:
        print(f"[ERROR] Azure analysis failed: {e}")
        return default_response
    
    return default_response

def save_current_info():
    """Save the last captured image description as useful information."""
    global last_captured_image_path, last_captured_description
    
    if not last_captured_image_path:
        return "No recent image to save information from."
    
    if not last_captured_description:
        last_captured_description = get_image_description(last_captured_image_path)
    
    if not last_captured_description:
        return "Could not get description of the recent image."
    
    memory_data = load_visual_memory()
    info_id = f"info_{int(time.time())}"
    
    memory_data["descriptions"][info_id] = {
        "description": last_captured_description,
        "image_path": last_captured_image_path,
        "saved_at": datetime.now().isoformat(),
        "type": "useful_info"
    }
    
    save_visual_memory(memory_data)
    return f"I've saved this information: {last_captured_description}"

def recognize_saved_objects(image_path):
    """Check if the current image contains any saved objects/people."""
    memory_data = load_visual_memory()
    
    if not memory_data["objects"]:
        return None
    
    try:
        img = Image.open(image_path)
        
        # Create a comprehensive prompt for recognition
        saved_objects = []
        for obj_id, obj_data in memory_data["objects"].items():
            saved_objects.append(f"'{obj_data['name']}': {obj_data['description']}")
        
        objects_list = "\n".join(saved_objects)
        
        prompt = f"""Analyze this image and check if it contains any of these previously saved objects/people:

{objects_list}

If you see any of these objects/people, respond with:
"RECOGNIZED: [object_name] - [what they are doing/what you see]"

If none are found, respond with:
"NO_MATCH"

Be very careful and only say RECOGNIZED if you are confident it's the same object/person."""
        
        response = gemini_model.generate_content([prompt, img])
        result = response.text.strip()
        
        if result.startswith("RECOGNIZED:"):
            return result.replace("RECOGNIZED:", "").strip()
        else:
            return None
            
    except Exception as e:
        print(f"Error in object recognition: {e}")
        return None

def handle_remember_command(command):
    """Handle remember/save/copy commands for objects and information."""
    global last_captured_image_path, last_captured_description
    
    command_lower = command.lower().strip()
    
    # Check for "save this info" or "remember this info"
    if any(phrase in command_lower for phrase in ["save this info", "remember this info", "copy this info", "save this information"]):
        return save_current_info()
    
    # Extract name from command
    name = None
    
    # Patterns for name extraction
    patterns = [
        r'save\s+(?:him|her|it|this)\s+as\s*["\']?([^"\']+)["\']?',
        r'remember\s+(?:him|her|it|this)\s+as\s*["\']?([^"\']+)["\']?',
        r'copy\s+(?:him|her|it|this)\s+as\s*["\']?([^"\']+)["\']?',
        r'(?:he|she|it|this)\s+is\s*["\']?([^"\']+)["\']?',
        r'remember\s+this\s+is\s*["\']?([^"\']+)["\']?',
        r'save\s+this\s+is\s*["\']?([^"\']+)["\']?',
        r'copy\s+this\s+is\s*["\']?([^"\']+)["\']?',
        r'remember\s*["\']?([^"\']+)["\']?',
        r'save\s*["\']?([^"\']+)["\']?',
        r'copy\s*["\']?([^"\']+)["\']?'
    ]
    
    for pattern in patterns:
        match = re.search(pattern, command_lower)
        if match:
            name = match.group(1).strip()
            break
    
    if not name:
        return "I couldn't understand what name to save. Please say something like 'save him as John' or 'remember this is my phone'."
    
    # Save the object with the extracted name
    return save_object_with_name(name, last_captured_image_path, last_captured_description)

def handle_navigation_intent():
    """Professional navigation mode with walking safety analysis for outdoor/walkable areas."""
    global speaking, stop_speaking

    speaking = True
    stop_speaking.clear()
    speak("Navigation mode activated. I'll analyze walkable areas for safety. Say 'stop navigation' to exit.")

    target_interval = 4.0
    
    # Professional navigation prompt with walking safety focus
    nav_prompt = """You are a professional navigation assistant for visually impaired users. 
Analyze this image focusing on WALKING SAFETY and PATH CLEARANCE:

CRITICAL ANALYSIS REQUIRED:
1. Is this an outdoor/walkable area? (sidewalk, path, road, trail, open space)
2. Path clearance: Are there obstacles in the next 5-10 steps?
3. Surface conditions: Even, uneven, wet, debris, stairs?
4. Safety hazards: Potholes, drops, curbs, traffic?
5. Clear path direction: Safe to walk straight, turn left, turn right?

RESPONSE FORMAT (use ONLY these templates):
- "Safe to walk. Clear path for 10 steps ahead."
- "Safe to walk. Clear path for 5 steps ahead."
- "Caution: Obstacle right in 3 steps. Turn left."
- "Caution: Uneven surface ahead. Walk carefully."
- "Warning: Drop/curb ahead in 2 steps. Stop."
- "Hazard: Pothole left in 4 steps. Turn right."

PROFESSIONAL STANDARDS:
- ONLY respond if outdoor/walkable area detected
- Estimate steps based on adult stride (1 step ≈ 0.8 meters)
- Be specific about distance (3, 5, 10 steps)
- Prioritize safety over convenience
- Use clear, actionable guidance
- If uncertain, say "Area analysis unclear. Proceed with caution."

If NOT outdoor/walkable area, respond: "Not a walkable area. Navigation guidance unavailable."

Be concise, accurate, and safety-focused."""

    while speaking:
        start_time = time.time()
        guidance_text = None
        image_processed = False

        try:
            image_path = capture_image()
            if image_path:
                try:
                    img = Image.open(image_path)
                    print("[NAVIGATION] Analyzing walkable area for safety...")
                    response = gemini_model.generate_content([nav_prompt, img])
                    guidance_text = response.text.strip()
                    image_processed = True
                    
                    # Validate response format and content
                    if not any(keyword in guidance_text.lower() for keyword in 
                              ["safe to walk", "caution", "warning", "hazard", "not a walkable area", "unclear"]):
                        guidance_text = "Area analysis unclear. Proceed with caution."
                        
                except FileNotFoundError:
                    print(f"[ERROR] Navigation image file not found: {image_path}")
                    guidance_text = "Camera error. Please check and try again."
                except Exception as e:
                    print(f"[ERROR] Navigation analysis failed: {e}")
                    guidance_text = "Navigation temporarily unavailable."
            else:
                guidance_text = "Camera capture failed. Please try again."

            if guidance_text:
                speak(guidance_text)

            if image_processed:
                listen_for_stop()

        except Exception as loop_error:
            print(f"[ERROR] Navigation loop error: {loop_error}")
            speak("Navigation system error. Please restart.")
            time.sleep(2)

        if speaking:
            elapsed_time = time.time() - start_time
            sleep_duration = max(0, target_interval - elapsed_time)
            print(f"[NAVIGATION] Loop time: {elapsed_time:.2f}s, sleep: {sleep_duration:.2f}s")
            stop_speaking.wait(timeout=sleep_duration)
            if stop_speaking.is_set():
                print("[NAVIGATION] Stop command received, exiting navigation.")
                speaking = False

    speak("Navigation mode deactivated.")
    return None

# --- Intent Processing ---
def save_user_data():
    """Save user data to file."""
    try:
        if os.path.exists(USER_DATA_FILE):
            backup_file = f"{USER_DATA_FILE}.backup"
            with open(USER_DATA_FILE, 'r') as src, open(backup_file, 'w') as dst:
                dst.write(src.read())
        
        with open(USER_DATA_FILE, 'w') as f:
            json.dump(user_data, f, indent=4)
            
        if os.path.exists(f"{USER_DATA_FILE}.backup"):
            os.remove(f"{USER_DATA_FILE}.backup")
    except Exception as e:
        print(f"Error saving user data: {e}")
        if os.path.exists(f"{USER_DATA_FILE}.backup"):
            os.replace(f"{USER_DATA_FILE}.backup", USER_DATA_FILE)

def load_user_data():
    """Load user data from file."""
    global user_data
    try:
        if os.path.exists(USER_DATA_FILE):
            with open(USER_DATA_FILE, 'r') as f:
                loaded_data = json.load(f)
                if all(key in loaded_data for key in ["name", "pin", "memory"]):
                    user_data = loaded_data
                    return True
    except Exception as e:
        print(f"Error loading user data: {e}")
    return False

def get_last_session_time():
    """Get the last session timestamp."""
    try:
        if os.path.exists(USER_DATA_FILE):
            with open(USER_DATA_FILE, 'r') as f:
                data = json.load(f)
                return data.get("last_session", None)
    except Exception:
        return None

def update_last_session():
    """Update the last session timestamp."""
    user_data["last_session"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_user_data()

def get_welcome_message():
    """Generate appropriate welcome message based on last session."""
    last_session = get_last_session_time()
    if last_session:
        try:
            last_time = time.strptime(last_session, "%Y-%m-%d %H:%M:%S")
            current_time = time.localtime()
            
            time_diff = time.mktime(current_time) - time.mktime(last_time)
            days_diff = time_diff / (24 * 3600)
            
            if days_diff < 1:
                return f"Welcome back {user_data['name']}! It's good to see you again so soon."
            elif days_diff < 2:
                return f"Welcome back {user_data['name']}! It's been a day since we last met."
            else:
                return f"Welcome back {user_data['name']}! It's been {int(days_diff)} days since we last met."
        except:
            return f"Welcome back {user_data['name']}! I'm your vision assistant. How can I help you?"
    return f"Hello {user_data['name']}! I'm your vision assistant. How can I help you?"

def hash_pin(pin):
    """Hash the PIN for security."""
    return hashlib.sha256(pin.encode()).hexdigest()

def verify_pin(input_pin):
    """Verify the input PIN against stored hash."""
    return user_data["pin"] == hash_pin(input_pin)

def setup_new_user():
    """Initial setup for new user."""
    global user_data
    
    speak("Hello! I am your vision assistant. What is your name?")
    name = None
    while not name:
        name = listen()
        if name:
            user_data["name"] = name.strip()
            speak(f"Nice to meet you, {name}. Let's set up your PIN.")
    
    pin_set = False
    while not pin_set:
        speak("Please say your 4-digit PIN.")
        first_pin = None
        while not first_pin or not first_pin.isdigit() or len(first_pin) != 4:
            first_pin = listen()
            if first_pin:
                first_pin = ''.join(filter(str.isdigit, first_pin))
                if len(first_pin) != 4:
                    speak("Please say a 4-digit PIN.")
        
        speak("Please confirm your PIN by saying it again.")
        second_pin = None
        while not second_pin or not second_pin.isdigit() or len(second_pin) != 4:
            second_pin = listen()
            if second_pin:
                second_pin = ''.join(filter(str.isdigit, second_pin))
                if len(second_pin) != 4:
                    speak("Please say a 4-digit PIN.")
        
        if first_pin == second_pin:
            user_data["pin"] = hash_pin(first_pin)
            pin_set = True
            speak("PIN set successfully!")
        else:
            speak("PINs don't match. Let's try again.")
    
    save_user_data()
    speak(f"Setup complete! Welcome {name}.")

def clear_memory():
    """Clear all user data and memory."""
    global user_data
    speak("To clear all data, please confirm your PIN.")
    input_pin = None
    attempts = 0
    max_attempts = 3

    while attempts < max_attempts:
        input_pin = None
        while not input_pin or not input_pin.isdigit() or len(input_pin) != 4:
            input_pin = listen()
            if input_pin:
                input_pin = ''.join(filter(str.isdigit, input_pin))
                if len(input_pin) != 4:
                    speak("Please say a 4-digit PIN.")
        
        if verify_pin(input_pin):
            user_data = {"name": None, "pin": None, "memory": []}
            if os.path.exists(USER_DATA_FILE):
                os.remove(USER_DATA_FILE)
            speak("All data cleared successfully. Let's set up your profile again.")
            setup_new_user()
            return True
        else:
            attempts += 1
            if attempts < max_attempts:
                speak(f"Incorrect PIN. You have {max_attempts - attempts} attempts remaining.")
            else:
                speak("Too many incorrect attempts. Memory clear cancelled.")
                return False

def add_to_memory(text, context=None):
    """Add information to memory."""
    memory_entry = {
        "text": text,
        "context": context,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    user_data["memory"].append(memory_entry)
    save_user_data()

def handle_copy_command(command):
    """Handle copy commands to store information."""
    if not command:
        speak("What would you like me to remember?")
        text = listen()
        if text:
            add_to_memory(text)
            speak("I've remembered that.")
    else:
        text = command.lower().replace("copy", "").replace("that", "").strip()
        if text:
            add_to_memory(text)
            speak("I've remembered that.")
        else:
            speak("What would you like me to remember?")
            text = listen()
            if text:
                add_to_memory(text)
                speak("I've remembered that.")

def process_command(command):
    """Determines intent, calls the appropriate action, and returns the response text."""
    global speaking, user_data
    
    if not command:
        return None

    response_text = None
    pre_computation_message = None
    command_lower = command.lower().strip()

    if command_lower in ["clc", "clear", "clear all", "clear memory", "clear everything"]:
        speak("I will help you clear all data. Please confirm your PIN.")
        clear_memory()
        return None

    if command_lower.startswith(("copy", "copy that")):
        handle_copy_command(command)
        return "Information stored in memory."

    # Handle visual memory commands (remember/save/copy with names)
    if any(command_lower.startswith(prefix) for prefix in [
        "remember ", "save ", "copy "
    ]):
        # Check if it's a visual memory command (not just regular copy)
        if any(phrase in command_lower for phrase in [
            "as ", "is ", "this is", "him as", "her as", "it as", "this as",
            "save this info", "remember this info", "copy this info"
        ]):
            return handle_remember_command(command)
        else:
            # Regular copy command
            handle_copy_command(command)
            return "Information stored in memory."

    if speaking and any(word in command_lower for word in ["exit", "stop", "quit", "goodbye", "cancel navigation"]):
        print("Stop command received via standard listen.")
        speaking = False
        stop_speaking.set()
        return "Okay, stopping navigation."

    if any(word in command_lower for word in ["start navigation", "guide me", "navigation mode"]):
        response_text = handle_navigation_intent()
    elif any(word in command_lower for word in ["describe what you see", "caption this", "look around"]):
        pre_computation_message = "Okay, let me see. One moment."
        response_text = handle_describe_intent()
    elif any(word in command_lower for word in ["read the text", "what does this say", "read this"]):
        pre_computation_message = "Okay, I'll try to read the text."
        response_text = handle_read_intent()
    elif any(word in command_lower for word in ["currency", "note", "rupee", "money"]):
        pre_computation_message = "Okay, let me check the currency."
        response_text = handle_currency_intent()
    # New visual quick-intent routing for blind-friendly triggers
    elif any(command_lower.startswith(prefix) for prefix in [
        "wt ", "what ", "read ", "see ", "check ", "say ", "when ", "where ", "which ", "who ", "how many", "what is", "what do you see", "what is this"
    ]):
        pre_computation_message = "Okay, capturing a photo. One moment."
        response_text = handle_visual_request(command)
    elif any(phrase in command_lower for phrase in ["about this image", "in this image", "what do you see", "what is this", "can you see", "how many", "what color", "color of", "wearing", "what is the color of", "what color is"]):
        if not any(word in command_lower for word in ["describe what you see", "caption this", "look around", "color of", "what does this say", "read this"]):
            pre_computation_message = "Okay, let me look at the image to answer that."
            response_text = handle_vqa_intent(command)
    elif any(word in command_lower for word in ["exit", "quit", "goodbye", "stop listening", "shut down"]):
        response_text = "Goodbye!"
        return False
    else:
        if not speaking:
            pre_computation_message = "Thinking..."
            response_text = handle_chat_intent(command)
        else:
            print(f"Ignoring command during navigation: {command}")
            return None

    if pre_computation_message:
        speak(pre_computation_message)

    return response_text

# --- Professional Button-Based Vision Assistant ---

if __name__ == "__main__":
    import sys
    import atexit
    
    # GPIO Setup for Professional Button Interface
    gpio_available = False
    BUTTON_PIN = 17  # BCM17 = Physical Pin 11
    BUTTON_ACTIVE_HIGH = False  # Active LOW (connects to GND)
    
    try:
        import RPi.GPIO as GPIO
        gpio_available = True
        print("[GPIO] RPi.GPIO library loaded successfully")
    except ImportError as e:
        gpio_available = False
        print(f"[GPIO] RPi.GPIO library not available: {e}")
        print("[GPIO] Install with: sudo apt install python3-rpi.gpio")
    except Exception as e:
        gpio_available = False
        print(f"[GPIO] GPIO initialization error: {e}")

    # Professional GPIO Configuration
    if gpio_available:
        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(BUTTON_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
            active_level = GPIO.LOW
            print(f"[GPIO] Button configured: BCM{BUTTON_PIN} (Physical Pin 11) - Active LOW", flush=True)
            print(f"[GPIO] Wiring: Connect BCM{BUTTON_PIN} to GND (Physical Pin 6)", flush=True)
            
            # Test initial state
            initial_state = GPIO.input(BUTTON_PIN)
            print(f"[GPIO] Initial pin state: {'HIGH' if initial_state == GPIO.HIGH else 'LOW'}", flush=True)
            
            # Wait for pin to stabilize
            time.sleep(0.5)
            stable_state = GPIO.input(BUTTON_PIN)
            print(f"[GPIO] Stable pin state: {'HIGH' if stable_state == GPIO.HIGH else 'LOW'}", flush=True)
            
            # If pin is LOW initially, it might be floating or already pressed
            if stable_state == GPIO.LOW:
                print("[WARNING] Pin is LOW - check wiring or button may be stuck", flush=True)
                
        except Exception as e:
            print(f"[GPIO] Setup failed: {e}", flush=True)
            gpio_available = False
    else:
        print("[GPIO] GPIO not available - using Enter key only", flush=True)

    # Global button state management
    button_pressed = False
    speech_in_progress = False
    running = True

    def cleanup_gpio():
        """Clean up GPIO resources on exit."""
        global gpio_available
        if gpio_available:
            try:
                GPIO.cleanup()
                print("[GPIO] Cleaned up GPIO resources")
            except:
                pass

    # Register cleanup
    atexit.register(cleanup_gpio)

    def button_callback(channel):
        """Professional button interrupt handler."""
        global button_pressed, speech_in_progress
        
        current_time = time.time() * 1000  # Convert to milliseconds
        
        # Debounce (300ms)
        if hasattr(button_callback, 'last_time'):
            if current_time - button_callback.last_time < 300:
                return
        button_callback.last_time = current_time
        
        print(f"[BUTTON] Button pressed - interrupting current operation", flush=True)
        
        # Set button flag
        button_pressed = True
        
        # If speech is in progress, interrupt it
        if speech_in_progress:
            global speaking, stop_speaking
            stop_speaking.set()
            speaking = False
            speech_in_progress = False
            print("[BUTTON] Speech interrupted by button", flush=True)

    # Setup button interrupt
    if gpio_available:
        try:
            # Remove any existing edge detection
            try:
                GPIO.remove_event_detect(BUTTON_PIN)
            except:
                pass
                
            # Try to setup edge detection
            GPIO.add_event_detect(
                BUTTON_PIN,
                GPIO.FALLING,  # Active LOW button
                callback=button_callback,
                bouncetime=300
            )
            print("[GPIO] Button interrupt enabled (FALLING edge)", flush=True)
        except Exception as e:
            print(f"[GPIO] Edge detection setup failed: {e}", flush=True)
            print("[GPIO] Button will work via polling fallback", flush=True)
            # Continue with polling - button still works

    def wait_for_button():
        """Wait for button press with timeout and perfect detection."""
        global button_pressed, gpio_available
        
        button_pressed = False
        start_time = time.time()
        timeout = 300  # 5 minutes
        
        print("[DEBUG] Starting button detection loop", flush=True)
        
        # Wait for initial stable state
        if gpio_available:
            try:
                # Read pin multiple times to get stable state
                readings = []
                for _ in range(10):
                    readings.append(GPIO.input(BUTTON_PIN))
                    time.sleep(0.05)
                stable_state = max(readings)  # Most common reading
                print(f"[DEBUG] Initial stable state: {'HIGH' if stable_state == GPIO.HIGH else 'LOW'}", flush=True)
                
                # If pin is LOW initially, give user option to override
                if stable_state == GPIO.LOW:
                    print("[DEBUG] Pin is LOW - button may be stuck or pressed", flush=True)
                    print("[INFO] Press Enter to continue with button, or release button to reset", flush=True)
                    
                    # Wait for either button release or Enter key
                    override_start = time.time()
                    while time.time() - override_start < 15:  # Wait 15 seconds
                        # Check for button release
                        current_readings = []
                        for _ in range(3):
                            current_readings.append(GPIO.input(BUTTON_PIN))
                            time.sleep(0.02)
                        current_state = max(current_readings)
                        if current_state == GPIO.HIGH:
                            print("[DEBUG] Button released - ready for normal operation", flush=True)
                            break
                            
                        # Check for Enter key override
                        try:
                            import select
                            if select.select([sys.stdin], [], [], 0.1)[0]:
                                sys.stdin.readline()
                                print("[INFO] Enter key pressed - continuing with current button state", flush=True)
                                break
                        except:
                            pass
                    
                    # If button was released, continue normally
                    if current_state == GPIO.HIGH:
                        print("[DEBUG] Button released - normal operation", flush=True)
                    else:
                        print("[INFO] Continuing with button as-is (may be stuck pressed)", flush=True)
                        
            except Exception as e:
                print(f"[DEBUG] GPIO read error: {e}", flush=True)
                gpio_available = False
        
        while not button_pressed and (time.time() - start_time) < timeout:
            time.sleep(0.1)  # Slower polling to avoid false triggers
            
            # Check for GPIO button press (polling fallback)
            if gpio_available:
                try:
                    current_state = GPIO.input(BUTTON_PIN)
                    
                    # Debug: Show current state every 3 seconds
                    if hasattr(wait_for_button, 'last_debug'):
                        if time.time() - wait_for_button.last_debug > 3:
                            print(f"[DEBUG] GPIO state: {'LOW' if current_state == GPIO.LOW else 'HIGH'}", flush=True)
                            wait_for_button.last_debug = time.time()
                    else:
                        wait_for_button.last_debug = time.time()
                    
                    # Only register if button is pressed and stays pressed
                    if current_state == GPIO.LOW:  # Button pressed (active LOW)
                        if not button_pressed:  # First detection
                            # Confirm it's really pressed (check multiple times)
                            confirm_readings = []
                            for _ in range(3):
                                confirm_readings.append(GPIO.input(BUTTON_PIN))
                                time.sleep(0.05)
                            
                            # Only register if all readings are LOW (button really pressed)
                            if all(reading == GPIO.LOW for reading in confirm_readings):
                                button_pressed = True
                                print("[BUTTON] Button press detected via polling", flush=True)
                                break
                            else:
                                print("[DEBUG] False trigger - button not consistently pressed", flush=True)
                except Exception as e:
                    print(f"[DEBUG] GPIO read error: {e}", flush=True)
            
            # Check for Enter key as backup
            try:
                import select
                if select.select([sys.stdin], [], [], 0)[0]:
                    sys.stdin.readline()
                    if not button_pressed:
                        button_pressed = True
                        print("[INPUT] Enter key pressed", flush=True)
                        break
            except:
                pass
        
        return button_pressed

    def capture_and_analyze():
        """Capture image and provide professional analysis."""
        global speech_in_progress
        
        try:
            speech_in_progress = True
            
            # Capture image
            print("[SYSTEM] Capturing image...", flush=True)
            from azure_ai import capture_image
            import concurrent.futures
            
            image_path = None
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(capture_image)
                try:
                    image_path = future.result(timeout=5)
                    print(f"[SYSTEM] Image captured: {image_path}", flush=True)
                except concurrent.futures.TimeoutError:
                    print("[ERROR] Camera capture timeout", flush=True)
                    speak("Camera timeout. Please check camera connection.")
                    return False
                except Exception as e:
                    print(f"[ERROR] Camera capture failed: {e}", flush=True)
                    speak("Camera error. Please check camera connection.")
                    return False

            if not image_path or not os.path.exists(image_path):
                print("[ERROR] Invalid image path", flush=True)
                speak("Image capture failed. Please try again.")
                return False

            # Analyze image
            print("[SYSTEM] Analyzing image...", flush=True)
            caption = None
            
            # Check if Gemini is available
            using_azure_only = (gemini_model is None or GEMINI_QUOTA_EXCEEDED)
            timeout = 45 if using_azure_only else 15
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(get_image_description, image_path)
                try:
                    caption = future.result(timeout=timeout)
                    print(f"[SYSTEM] Analysis complete: {len(caption) if caption else 0} chars", flush=True)
                except concurrent.futures.TimeoutError:
                    print("[WARN] Analysis timeout", flush=True)
                    caption = "Analysis taking longer than expected. Image captured successfully."
                except Exception as e:
                    print(f"[ERROR] Analysis failed: {e}", flush=True)
                    caption = "Image captured. Analysis temporarily unavailable."

            # Speak result
            if caption:
                speak(caption)
            else:
                speak("Image captured. Unable to analyze at this time.")
                
            return True
            
        except Exception as e:
            print(f"[ERROR] Capture/analysis failed: {e}", flush=True)
            speak("System error. Please try again.")
            return False
        finally:
            speech_in_progress = False

    # Main operation loop
    print("[SYSTEM] Professional Vision Assistant Ready", flush=True)
    print("[SYSTEM] Press button (GPIO17/Physical Pin 11) or Enter to capture image", flush=True)
    print("[SYSTEM] Press button during speech to interrupt and capture next image", flush=True)
    
    # Test audio system on startup
    print("[SYSTEM] Testing audio system...", flush=True)
    try:
        speak("Welcome to Alt Eye. Press button to capture images.")
        time.sleep(2)  # Allow time for speech to complete
        print("[AUDIO] Audio test completed successfully", flush=True)
    except Exception as e:
        print(f"[AUDIO] Audio test failed: {e}", flush=True)
        print("[AUDIO] Please check audio system configuration", flush=True)
    
    # Initial welcome message
    speak("Alt Eye ready. Press button to capture and analyze images.")
    
    while running:
        try:
            # Wait for button press ONLY
            print("[SYSTEM] Waiting for button press...", flush=True)
            if wait_for_button():
                print("[BUTTON] Button press detected - starting capture", flush=True)
                
                # Small delay to prevent double-trigger
                time.sleep(0.5)
                
                # Capture and analyze
                success = capture_and_analyze()
                
                if success:
                    print("[SYSTEM] Operation completed successfully", flush=True)
                else:
                    print("[SYSTEM] Operation failed, ready for next attempt", flush=True)
                
                # Reset button state
                button_pressed = False
                
            else:
                print("[SYSTEM] Timeout - no button press detected", flush=True)
                
        except KeyboardInterrupt:
            print("\n[SYSTEM] Shutdown requested by user", flush=True)
            speak("Vision assistant shutting down.")
            running = False
        except Exception as e:
            print(f"[ERROR] Main loop error: {e}", flush=True)
            speak("System error occurred. Ready for next capture.")
            button_pressed = False

    print("[SYSTEM] Vision assistant stopped", flush=True)
