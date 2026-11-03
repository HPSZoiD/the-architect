# Audio Pipeline Specification
The audio loop processes microphone input via PyAudio or sounddevice at 16000 Hz, 16-bit mono.
Voice Activity Detection uses WebRTC VAD and energy thresholding with a 30ms frame size.
Push-to-talk registers global hotkey Ctrl+Alt+Space using Windows ctypes API.