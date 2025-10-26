"""
Gemini AI Chatbot Integration for HealthAI
Real-time chat responses using Google's Gemini API
"""

import google.generativeai as genai
from typing import Dict, Optional

# ----------  CONFIG  ----------
GEMINI_API_KEY = "AIzaSyBodeg4WGECkW2_f1vmABsBOpHKnbwyCI8"   # ← your key
genai.configure(api_key=GEMINI_API_KEY)

# ----------  COMPATIBLE FUNCTIONS  ----------
def initialize_chatbot(api_key: str) -> bool:
    """Flask calls this to initialise the module."""
    # we ignore the key param because we already configured above
    return True

def get_chatbot_response(message: str,
                         blood_report_data: Optional[Dict] = None,
                         patient_info: Optional[Dict] = None) -> str:
    """Send message to Gemini and return raw reply (no fall-backs)."""
    try:
        model = genai.GenerativeModel("gemini-2.0-flash-001")
        ctx = []
        if patient_info:
            ctx.append(f"Patient: {patient_info.get('age', '?')} y/o {patient_info.get('sex', '')}.")
        if blood_report_data:
            ctx.append(f"Blood report: {blood_report_data}")
        prompt = "\n".join(ctx) + "\n\n" + message if ctx else message

        return model.generate_content(prompt).text.strip()
    except Exception as e:
        return f"Gemini error: {e}"