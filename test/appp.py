
import io
import os
import re
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from PIL import Image
import pdfplumber
import pytesseract
import google.generativeai as genai
from gemini_chatbot import get_chatbot_response


# ---------- CONFIG ----------
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
GEMINI_API_KEY = "AIzaSyBodeg4WGECkW2_f1vmABsBOpHKnbwyCI8"   # ← change if required
genai.configure(api_key=GEMINI_API_KEY)
gemini_model = genai.GenerativeModel("gemini-2.0-flash-001")
app = Flask(__name__)
CORS(app)

chat_sessions = {}
#  Real-time Gemini Tamil chat
@app.route("/api/chat", methods=["POST"])
def tamil_chat():
    data      = request.json or {}
    user_msg  = data.get("message", "").strip()
    if not user_msg:
        return jsonify({"reply": "கேள்வி எதுவும் இல்லை."})

    # optional: inject blood report or patient info here later
    reply = get_chatbot_response(user_msg, blood_report_data=None, patient_info=None)
    return jsonify({"reply": reply})
# ---------- AGE BAND HELPER ----------
def age_band(age: int) -> str:
    """Return age-key used in REF tables below."""
    if age < 0:  age = 0
    if age > 100: age = 100
    if age <= 0:                return '0d'   # 0-28 d
    if age <= 1:                return '1m'   # 1-11 m
    if age <= 3:                return '1y'   # 1-3 y
    if age <= 6:                return '3y'   # 3-6 y
    if age <= 12:               return '6y'   # 6-12 y
    if age <= 17:               return '13y'  # 13-17 y
    if age <= 23:               return '18y'  # 18-23 y
    if age <= 64:               return '24y'  # 24-64 y
    return '65y'                              # ≥ 65 y

# ---------- OCR ----------
def ocr_image(img: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(img, lang='eng')
    except Exception:
        return pytesseract.image_to_string(img)

def robust_extract_text(file_bytes: bytes, ext: str) -> str:
    text = ""
    if ext == ".pdf":
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for p in pdf.pages:
                text += (p.extract_text() or "") + "\n"
                for table in (p.extract_tables() or []):
                    for row in table:
                        for cell in row:
                            cell_txt = str(cell).strip()
                            if cell_txt and re.search(r"\d", cell_txt):
                                text += f" {cell_txt} "
    else:  # png/jpg
        img = Image.open(io.BytesIO(file_bytes))
        text = ocr_image(img)
    return re.sub(r"\n+", "\n", text).strip()

# ---------- PARSER ----------
number_pattern = r"(?<!\d)(?:\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+)(?:%| mg/dL| mmol/L| g/dL| ng/mL| µg/L| pg/mL| fL| IU/L| )?"

def find_value(patterns, text):
    for pat in patterns:
        regex = re.compile(rf"{pat}[^\n:\r]?:?\s({number_pattern})", flags=re.IGNORECASE)
        m = regex.search(text)
        if m:
            raw = m.group(1).replace(",", "")
            val = re.sub(r"[^0-9.%-]", "", raw)
            try:
                return float(val[:-1]) if val.endswith("%") else float(val)
            except Exception:
                continue
    return None

def parse_values(text: str) -> dict:
    v = {}
    v['age']                 =  find_value([r'male\s*/\s*(\d+)\s*y', r'age\s*:\s*(\d+)\s*y', r'patient.*age\s*(\d+)'], text)
    if v['age'] and v['age'] > 100:
        v['age'] = None
    v['hemoglobin']          = find_value(['hemoglobin','hb','hgb'], text)
    v['rbc']                 = find_value(['rbc','red blood cell','erythrocyte'], text)
    v['pcv']                 = find_value(['pcv','hematocrit','hct'], text)
    v['mcv']                 = find_value(['mcv'], text)
    v['mch']                 = find_value(['mch'], text)
    v['mchc']                = find_value(['mchc'], text)
    v['platelets']           = find_value(['platelet','plt'], text)
    v['mpv']                 = find_value(['mpv'], text)
    v['pdw']                 = find_value(['pdw'], text)
    v['wbc']                 = find_value(['wbc','white blood cell','leukocyte'], text)
    v['neutrophils']         = find_value(['neutrophil','neut%'], text)
    v['lymphocytes']         = find_value(['lymphocyte','lymp%'], text)
    v['monocytes']           = find_value(['monocyte','mono%'], text)
    v['eosinophils']         = find_value(['eosinophil','eo%'], text)
    v['basophils']           = find_value(['basophil','baso%'], text)
    v['glucose']             = find_value(['glucose','fbs','rbs'], text)
    v['hba1c']               = find_value(['hba1c','a1c'], text)
    v['cholesterol']         = find_value(['cholesterol','chol'], text)
    v['ldl']                 = find_value(['ldl','ldl-c'], text)
    v['hdl']                 = find_value(['hdl','hdl-c'], text)
    v['triglycerides']       = find_value(['triglyceride','tg','tgl'], text)
    v['vldl']                = find_value(['vldl'], text)
    v['alt']                 = find_value(['alt','sgpt'], text)
    v['ast']                 = find_value(['ast','sgot'], text)
    v['alp']                 = find_value(['alp'], text)
    v['ggt']                 = find_value(['ggt'], text)
    v['total_bilirubin']     = find_value(['total bilirubin','tbil'], text)
    v['direct_bilirubin']    = find_value(['direct bilirubin','dbil'], text)
    v['indirect_bilirubin']  = find_value(['indirect bilirubin','ibil'], text)
    v['albumin']             = find_value(['albumin','alb'], text)
    v['total_protein']       = find_value(['total protein','tp'], text)
    v['globulin']            = find_value(['globulin','glob'], text)
    v['a_g_ratio']           = find_value(['a/g','albumin/globulin'], text)
    v['creatinine']          = find_value(['creatinine','cre'], text)
    v['bun']                 = find_value(['bun','blood urea'], text)
    v['uric_acid']           = find_value(['uric acid','ua'], text)
    v['sodium']              = find_value(['sodium','na'], text)
    v['potassium']           = find_value(['potassium','k'], text)
    v['chloride']            = find_value(['chloride','cl'], text)
    v['calcium']             = find_value(['calcium','ca'], text)
    v['phosphorus']          = find_value(['phosphorus','phos'], text)
    v['magnesium']           = find_value(['magnesium','mg'], text)
    v['tsh']                 = find_value(['tsh'], text)
    v['free_t4']             = find_value(['free t4','ft4'], text)
    v['free_t3']             = find_value(['free t3','ft3'], text)
    v['vitamin_d']           = find_value(['vitamin d','25-oh'], text)
    v['vitamin_b12']         = find_value(['vitamin b12','b12'], text)
    v['folate']              = find_value(['folate','folic acid'], text)
    v['ferritin']            = find_value(['ferritin'], text)
    v['tibc']                = find_value(['tibc'], text)
    v['crp']                 = find_value(['crp','c-reactive'], text)
    v['esr']                 = find_value(['esr'], text)
    v['ph']                  = find_value(['ph'], text)
    return {k: val for k, val in v.items() if val is not None}

# ---------- AGE-BASED REFERENCE TABLE (40+ parameters) ----------
REF = {
    'hemoglobin': {
        '0d': (14.0, 24.0), '1m': (10.0, 18.0), '1y': (10.5, 13.5),
        '3y': (11.0, 14.0), '6y': (11.5, 15.0), '13y': (12.0, 16.0),
        '18y': (13.0, 17.0), '24y': (13.0, 17.0), '65y': (12.0, 16.0)
    },
    'rbc': {
        '0d': (4.0, 6.0), '1m': (3.0, 5.0), '1y': (3.8, 5.2),
        '3y': (4.0, 5.5), '6y': (4.2, 5.7), '13y': (4.5, 5.9),
        '18y': (4.5, 6.0), '24y': (4.5, 6.0), '65y': (4.2, 5.8)
    },
    'pcv': {
        '0d': (45, 65), '1m': (30, 45), '1y': (33, 41),
        '3y': (34, 42), '6y': (35, 45), '13y': (36, 46),
        '18y': (38, 50), '24y': (38, 50), '65y': (35, 48)
    },
    'wbc': {
        '0d': (9, 30), '1m': (6, 18), '1y': (5, 15),
        '3y': (5, 14), '6y': (4.5, 13), '13y': (4.5, 11),
        '18y': (4.0, 10.5), '24y': (4.0, 10.5), '65y': (4.0, 10.5)
    },
    'platelets': {
        '0d': (150, 450), '1m': (150, 450), '1y': (150, 450),
        '3y': (150, 450), '6y': (150, 450), '13y': (150, 450),
        '18y': (150, 450), '24y': (150, 450), '65y': (150, 450)
    },
    'mpv': {
        '0d': (7.5, 12), '1m': (7.5, 12), '1y': (7.5, 12),
        '3y': (7.5, 12), '6y': (7.5, 12), '13y': (7.5, 12),
        '18y': (7.5, 12), '24y': (7.5, 12), '65y': (7.5, 12)
    },
    'pdw': {
        '0d': (10, 17), '1m': (10, 17), '1y': (10, 17),
        '3y': (10, 17), '6y': (10, 17), '13y': (10, 17),
        '18y': (10, 17), '24y': (10, 17), '65y': (10, 17)
    },
    'neutrophils': {
        '0d': (50, 80), '1m': (30, 60), '1y': (30, 60),
        '3y': (35, 65), '6y': (40, 70), '13y': (40, 75),
        '18y': (40, 80), '24y': (40, 80), '65y': (40, 80)
    },
    'lymphocytes': {
        '0d': (20, 40), '1m': (40, 70), '1y': (35, 65),
        '3y': (30, 60), '6y': (25, 55), '13y': (20, 50),
        '18y': (20, 50), '24y': (20, 50), '65y': (20, 50)
    },
    'monocytes': {
        '0d': (2, 10), '1m': (2, 10), '1y': (2, 10),
        '3y': (2, 10), '6y': (2, 10), '13y': (2, 10),
        '18y': (2, 10), '24y': (2, 10), '65y': (2, 10)
    },
    'eosinophils': {
        '0d': (0, 6), '1m': (0, 6), '1y': (0, 6),
        '3y': (0, 6), '6y': (0, 6), '13y': (0, 6),
        '18y': (0, 6), '24y': (0, 6), '65y': (0, 6)
    },
    'basophils': {
        '0d': (0, 2), '1m': (0, 2), '1y': (0, 2),
        '3y': (0, 2), '6y': (0, 2), '13y': (0, 2),
        '18y': (0, 2), '24y': (0, 2), '65y': (0, 2)
    },
    'glucose': {
        '0d': (60, 100), '1m': (60, 100), '1y': (60, 100),
        '3y': (60, 100), '6y': (60, 100), '13y': (60, 100),
        '18y': (70, 100), '24y': (70, 100), '65y': (70, 110)
    },
    'hba1c': {
        '0d': (4, 5.7), '1m': (4, 5.7), '1y': (4, 5.7),
        '3y': (4, 5.7), '6y': (4, 5.7), '13y': (4, 5.7),
        '18y': (4, 5.7), '24y': (4, 5.7), '65y': (4, 5.7)
    },
    'cholesterol': {
        '0d': (50, 130), '1m': (50, 130), '1y': (50, 170),
        '3y': (50, 170), '6y': (50, 180), '13y': (50, 190),
        '18y': (50, 200), '24y': (50, 200), '65y': (50, 220)
    },
    'ldl': {
        '0d': (20, 80), '1m': (20, 80), '1y': (20, 100),
        '3y': (20, 110), '6y': (20, 120), '13y': (25, 130),
        '18y': (30, 130), '24y': (30, 130), '65y': (30, 150)
    },
    'hdl': {
        '0d': (20, 70), '1m': (20, 70), '1y': (25, 80),
        '3y': (30, 80), '6y': (35, 85), '13y': (35, 85),
        '18y': (40, 85), '24y': (40, 85), '65y': (35, 85)
    },
    'triglycerides': {
        '0d': (30, 90), '1m': (30, 90), '1y': (30, 100),
        '3y': (30, 110), '6y': (30, 120), '13y': (30, 130),
        '18y': (30, 150), '24y': (30, 150), '65y': (30, 170)
    },
    'vldl': {
        '0d': (5, 30), '1m': (5, 30), '1y': (5, 30),
        '3y': (5, 30), '6y': (5, 30), '13y': (5, 30),
        '18y': (5, 30), '24y': (5, 30), '65y': (5, 30)
    },
    'alt': {
        '0d': (5, 40), '1m': (5, 40), '1y': (5, 45),
        '3y': (5, 45), '6y': (5, 45), '13y': (5, 45),
        '18y': (5, 45), '24y': (5, 45), '65y': (5, 45)
    },
    'ast': {
        '0d': (5, 40), '1m': (5, 40), '1y': (5, 40),
        '3y': (5, 40), '6y': (5, 40), '13y': (5, 40),
        '18y': (5, 40), '24y': (5, 40), '65y': (5, 40)
    },
    'alp': {
        '0d': (80, 300), '1m': (80, 300), '1y': (80, 300),
        '3y': (80, 300), '6y': (80, 300), '13y': (80, 300),
        '18y': (40, 130), '24y': (40, 130), '65y': (40, 130)
    },
    'ggt': {
        '0d': (5, 60), '1m': (5, 60), '1y': (5, 60),
        '3y': (5, 60), '6y': (5, 60), '13y': (5, 60),
        '18y': (5, 60), '24y': (5, 60), '65y': (5, 60)
    },
    'total_bilirubin': {
        '0d': (0.2, 1.2), '1m': (0.2, 1.2), '1y': (0.2, 1.2),
        '3y': (0.2, 1.2), '6y': (0.2, 1.2), '13y': (0.2, 1.2),
        '18y': (0.2, 1.2), '24y': (0.2, 1.2), '65y': (0.2, 1.2)
    },
    'direct_bilirubin': {
        '0d': (0, 0.3), '1m': (0, 0.3), '1y': (0, 0.3),
        '3y': (0, 0.3), '6y': (0, 0.3), '13y': (0, 0.3),
        '18y': (0, 0.3), '24y': (0, 0.3), '65y': (0, 0.3)
    },
    'indirect_bilirubin': {
        '0d': (0, 0.9), '1m': (0, 0.9), '1y': (0, 0.9),
        '3y': (0, 0.9), '6y': (0, 0.9), '13y': (0, 0.9),
        '18y': (0, 0.9), '24y': (0, 0.9), '65y': (0, 0.9)
    },
    'albumin': {
        '0d': (2.5, 4.5), '1m': (2.5, 4.5), '1y': (3.0, 4.5),
        '3y': (3.0, 4.5), '6y': (3.0, 4.5), '13y': (3.0, 5.0),
        '18y': (3.5, 5.0), '24y': (3.5, 5.0), '65y': (3.5, 5.0)
    },
    'total_protein': {
        '0d': (5.0, 7.0), '1m': (5.0, 7.0), '1y': (5.5, 7.5),
        '3y': (5.5, 7.5), '6y': (6.0, 8.0), '13y': (6.0, 8.0),
        '18y': (6.3, 8.2), '24y': (6.3, 8.2), '65y': (6.3, 8.2)
    },
    'globulin': {
        '0d': (1.5, 3.5), '1m': (1.5, 3.5), '1y': (1.8, 3.5),
        '3y': (1.8, 3.5), '6y': (2.0, 3.5), '13y': (2.0, 3.5),
        '18y': (2.3, 3.5), '24y': (2.3, 3.5), '65y': (2.3, 3.5)
    },
    'a_g_ratio': {
        '0d': (1.0, 2.5), '1m': (1.0, 2.5), '1y': (1.0, 2.5),
        '3y': (1.0, 2.5), '6y': (1.0, 2.5), '13y': (1.0, 2.5),
        '18y': (1.3, 1.7), '24y': (1.3, 1.7), '65y': (1.3, 1.7)
    },
    'creatinine': {
        '0d': (0.3, 1.0), '1m': (0.2, 0.7), '1y': (0.2, 0.6),
        '3y': (0.2, 0.6), '6y': (0.3, 0.7), '13y': (0.3, 0.9),
        '18y': (0.6, 1.2), '24y': (0.6, 1.2), '65y': (0.6, 1.3)
    },
    'bun': {
        '0d': (5, 20), '1m': (5, 20), '1y': (5, 20),
        '3y': (5, 20), '6y': (5, 20), '13y': (5, 20),
        '18y': (7, 20), '24y': (7, 20), '65y': (7, 20)
    },
    'uric_acid': {
        '0d': (2.5, 7.0), '1m': (2.5, 7.0), '1y': (2.5, 7.0),
        '3y': (2.5, 7.0), '6y': (2.5, 7.0), '13y': (2.5, 7.0),
        '18y': (2.5, 7.0), '24y': (2.5, 7.0), '65y': (2.5, 7.0)
    },
    'sodium': {
        '0d': (130, 150), '1m': (130, 150), '1y': (135, 150),
        '3y': (135, 150), '6y': (135, 150), '13y': (135, 150),
        '18y': (136, 145), '24y': (136, 145), '65y': (136, 145)
    },
    'potassium': {
        '0d': (3.5, 5.5), '1m': (3.5, 5.5), '1y': (3.5, 5.5),
        '3y': (3.5, 5.5), '6y': (3.5, 5.5), '13y': (3.5, 5.5),
        '18y': (3.5, 5.5), '24y': (3.5, 5.5), '65y': (3.5, 5.5)
    },
    'chloride': {
        '0d': (98, 107), '1m': (98, 107), '1y': (98, 107),
        '3y': (98, 107), '6y': (98, 107), '13y': (98, 107),
        '18y': (98, 107), '24y': (98, 107), '65y': (98, 107)
    },
    'calcium': {
        '0d': (8.5, 11.0), '1m': (8.5, 11.0), '1y': (9.0, 11.0),
        '3y': (9.0, 10.5), '6y': (9.0, 10.5), '13y': (9.0, 10.5),
        '18y': (8.5, 10.5), '24y': (8.5, 10.5), '65y': (8.5, 10.5)
    },
    'phosphorus': {
        '0d': (4.5, 9.0), '1m': (4.5, 9.0), '1y': (4.0, 7.0),
        '3y': (3.5, 6.0), '6y': (3.0, 5.5), '13y': (2.5, 5.0),
        '18y': (2.5, 4.5), '24y': (2.5, 4.5), '65y': (2.5, 4.5)
    },
    'magnesium': {
        '0d': (1.5, 2.5), '1m': (1.5, 2.5), '1y': (1.5, 2.5),
        '3y': (1.5, 2.5), '6y': (1.5, 2.5), '13y': (1.5, 2.5),
        '18y': (1.7, 2.2), '24y': (1.7, 2.2), '65y': (1.7, 2.2)
    },
    'tsh': {
        '0d': (0.7, 15), '1m': (0.7, 15), '1y': (0.7, 6),
        '3y': (0.7, 6), '6y': (0.7, 5), '13y': (0.4, 5),
        '18y': (0.4, 4.5), '24y': (0.4, 4.5), '65y': (0.4, 6)
    },
    'free_t4': {
        '0d': (1.0, 4.0), '1m': (1.0, 4.0), '1y': (1.0, 4.0),
        '3y': (1.0, 4.0), '6y': (1.0, 4.0), '13y': (0.8, 2.0),
        '18y': (0.8, 1.8), '24y': (0.8, 1.8), '65y': (0.8, 1.8)
    },
    'free_t3': {
        '0d': (2.0, 7.0), '1m': (2.0, 7.0), '1y': (2.0, 7.0),
        '3y': (2.0, 7.0), '6y': (2.0, 7.0), '13y': (2.0, 5.0),
        '18y': (2.3, 4.2), '24y': (2.3, 4.2), '65y': (2.3, 4.2)
    },
    'vitamin_d': {
        '0d': (15, 60), '1m': (15, 60), '1y': (20, 60),
        '3y': (20, 60), '6y': (20, 60), '13y': (20, 60),
        '18y': (20, 60), '24y': (20, 60), '65y': (20, 60)
    },
    'vitamin_b12': {
        '0d': (200, 900), '1m': (200, 900), '1y': (200, 900),
        '3y': (200, 900), '6y': (200, 900), '13y': (200, 900),
        '18y': (200, 900), '24y': (200, 900), '65y': (200, 900)
    },
    'ferritin': {
        '0d': (100, 600), '1m': (100, 600), '1y': (10, 140),
        '3y': (10, 140), '6y': (10, 140), '13y': (15, 150),
        '18y': (15, 200), '24y': (15, 200), '65y': (15, 200)
    },
    'crp': {
        '0d': (0, 5), '1m': (0, 5), '1y': (0, 5),
        '3y': (0, 5), '6y': (0, 5), '13y': (0, 5),
        '18y': (0, 5), '24y': (0, 5), '65y': (0, 5)
    },
    'esr': {
        '0d': (0, 20), '1m': (0, 20), '1y': (0, 20),
        '3y': (0, 20), '6y': (0, 20), '13y': (0, 20),
        '18y': (0, 20), '24y': (0, 20), '65y': (0, 20)
    },
    'ph': {
        '0d': (7.35, 7.45), '1m': (7.35, 7.45), '1y': (7.35, 7.45),
        '3y': (7.35, 7.45), '6y': (7.35, 7.45), '13y': (7.35, 7.45),
        '18y': (7.35, 7.45), '24y': (7.35, 7.45), '65y': (7.35, 7.45)
    }
}

# ---------- ANALYSER ----------
def analyse_report(values: dict) -> list:
    findings = []
    age_key = age_band(int(values.get('age', 25)))   # fallback adult
    def ck(param, low=None, high=None):
        val = values.get(param)
        if val is None: return
        l, h = REF[param][age_key]
        if low is not None and val < low: findings.append(f"Low {param.replace('_',' ').title()}")
        elif high is not None and val > high: findings.append(f"High {param.replace('_',' ').title()}")
        elif val < l: findings.append(f"Low {param.replace('_',' ').title()}")
        elif val > h: findings.append(f"High {param.replace('_',' ').title()}")

    ck('hemoglobin')
    ck('rbc')
    ck('pcv')
    ck('wbc')
    ck('platelets')
    ck('mpv')
    ck('pdw')
    ck('neutrophils')
    ck('lymphocytes')
    ck('monocytes')
    ck('eosinophils')
    ck('basophils')
    ck('glucose')
    ck('hba1c')
    ck('cholesterol')
    ck('ldl')
    ck('hdl')
    ck('triglycerides')
    ck('vldl')
    ck('alt')
    ck('ast')
    ck('alp')
    ck('ggt')
    ck('total_bilirubin')
    ck('direct_bilirubin')
    ck('indirect_bilirubin')
    ck('albumin')
    ck('total_protein')
    ck('globulin')
    ck('a_g_ratio')
    ck('creatinine')
    ck('bun')
    ck('uric_acid')
    ck('sodium')
    ck('potassium')
    ck('chloride')
    ck('calcium')
    ck('phosphorus')
    ck('magnesium')
    ck('tsh')
    ck('free_t4')
    ck('free_t3')
    ck('vitamin_d')
    ck('vitamin_b12')
    ck('ferritin')
    ck('crp')
    ck('esr')
    ck('ph')

    if not findings:
        findings.append("All parameters are within normal range.")
    return list(set(findings))

# ---------- TAMIL ADVICE MAP (every flag) ----------
tamil_advice = {
    "Low Hemoglobin": "ஹீமோகுளோபின் குறைவு – சோர்வு, மூச்சுத்திணறல் வரலாம். தினமும் முருங்கைக்கீரை 75 g, சிவப்பு இறைச்சி 50 g, பீட்ரூட் ஜூஸ் 100 ml, பேரிச்சம்பழம் 2.",
    "High Hemoglobin": "ஹீமோகுளோபின் அதிகம் – இரத்தம் தடிமனாகும் அபாயம். தினமும் 3 லிட்டர் தண்ணீர், நெல்லிக்காய் ஜூஸ் 30 ml, தயிர் 200 ml.",
    "Low Rbc": "ஆர்பிசி குறைவு – உடல் சோர்வு. பச்சை கீரை 100 g, பீன்ஸ் 50 g, பேரிச்சம்பழம் 2.",
    "High Rbc": "ஆர்பிசி அதிகம் – இரத்தம் அடர்த்தியாகும். தினமும் 3 லிட்டர் தண்ணீர், நெல்லிக்காய் ஜூஸ்.",
    "Low Pcv": "பிசிவி குறைவு – பலவீனம். கீரை 100 g, பீட்ரூட் 100 g, இறைச்சி 50 g.",
    "High Pcv": "பிசிவி அதிகம் – தண்ணீர் அதிகம், நெல்லிக்காய் ஜூஸ்.",
    "Low Wbc": "வெள்ளை அணுக்கள் குறைவு – எலுமிச்சை 1, இஞ்சி 10 g, பூண்டு 2 பல், பச்சை கீரை 100 g.",
    "High Wbc": "வெள்ளை அணுக்கள் அதிகம் – தொற்று. எலுமிச்சை ஜூஸ் 200 ml, தண்ணீர் 3 L, ஓய்வு.",
    "Low Platelets": "பிளேட்லெட் குறைவு – முருங்கைக்கீரை 100 g, பப்பாளி இலை சாறு 10 ml, மாதுளை 1.",
    "High Platelets": "பிளேட்லெட் அதிகம் – இரத்த உறைபின் அபாயம். தண்ணீர் அதிகம், மருத்துவரை அணுகவும்.",
    "Low Mpv": "எம்பிவி குறைவு – எலும்பு மச்சை குறைவு. பால் 200 ml, முட்டை 1, பச்சை கீரை 100 g.",
    "High Mpv": "எம்பிவி அதிகம் – பிளேட்லெட் அழிவு. மருத்துவரை அணுகவும், தண்ணீர் அதிகம்.",
    "Low Pdw": "பிடிவு குறைவு – சாதாரணம்.",
    "High Pdw": "பிடிவு அதிகம் – பிளேட்லெட் அழிவு. மருத்துவரை அணுகவும்.",
    "Low Neutrophils": "நியூட்ரோபில் குறைவு – தொற்று அபாயம். பூண்டு 2, இஞ்சி 10 g, எலுமிச்சை 1, ஓய்வு.",
    "High Neutrophils": "நியூட்ரோபில் அதிகம் – பாக்டீரியா தொற்று. எலுமிச்சை ஜூஸ் 200 ml, தண்ணீர் 3 L, மருத்துவரை அணுகவும்.",
    "Low Lymphocytes": "லிம்போசைட் குறைவு – வைரஸ் தொற்று அபாயம். பப்பாளி 100 g, பச்சை கீரை 100 g, ஓய்வு.",
    "High Lymphocytes": "லிம்போசைட் அதிகம் – வைரஸ் தொற்று. எலுமிச்சை ஜூஸ் 200 ml, ஓய்வு, மருத்துவரை அணுகவும்.",
    "Low Monocytes": "மோனோசைட் குறைவு – சாதாரணம்.",
    "High Monocytes": "மோனோசைட் அதிகம் – தொற்று / அழற்சி. எலுமிச்சை ஜூஸ், பூண்டு 2, மருத்துவரை அணுகவும்.",
    "Low Eosinophils": "ஈோசினோபில் குறைவு – சாதாரணம்.",
    "High Eosinophils": "ஈோசினோபில் அதிகம் – ஒவ்வாமை / பராசைட். துளசி 5 இலை, தண்ணீர் அதிகம், மருத்துவரை அணுகவும்.",
    "Low Basophils": "பேசோபில் குறைவு – சாதாரணம்.",
    "High Basophils": "பேசோபில் அதிகம் – ஒவ்வாமை / அழற்சி. துளசி 5 இலை, மருத்துவரை அணுகவும்.",
    "Low Glucose": "சர்க்கரை குறைவு – தேன் 1 ஸ்பூன், பால் 200 ml, பப்பாளி 100 g உடனே.",
    "High Glucose": "சர்க்கரை அதிகம் – இனிப்பு தவிர்க்கவும். வெள்ளரிக்காய் 100 g, பச்சை கீரை 75 g, பச்சை பயறு 50 g, நடைப்பயிற்சி 30 நிமிடம்.",
    "Low Hba1c": "எச்பிஏ1சி குறைவு – சாதாரணம்.",
    "High Hba1c": "எச்பிஏ1சி அதிகம் – நீரிழிவு கட்டுப்பாடு குறைவு. சர்க்கரை கட்டுப்பாடு, நடைப்பயிற்சி.",
    "Low Cholesterol": "மொத்த கொழுப்பு குறைவு – சாதாரணமாக பரவாயில்லை. சீரான உணவு தொடரவும்.",
    "High Cholesterol": "மொத்த கொழுப்பு அதிகம் – இதய அபாயம். வெள்ளரிக்காய் 100 g, அவகாடோ 50 g, ஓட்ஸ் 50 g.",
    "Low Ldl": "எல்டிஎல் குறைவு – நல்லது. சாதாரணம்.",
    "High Ldl": "எல்டிஎல் அதிகம் – கெட்ட கொழுப்பு. அவகாடோ 50 g, பாதாம் 10, ஓட்ஸ் 50 g, ஆலிவ் எண்ணெய் 1 ஸ்பூன்.",
    "Low Hdl": "எச்டிஎல் குறைவு – நல்ல கொழுப்பு குறைவு. பாதாம் 10, முந்திரி 10, ஆலிவ் எண்ணெய் 1 ஸ்பூன், நடைப்பயிற்சி.",
    "High Hdl": "எச்டிஎல் அதிகம் – நல்லது. சாதாரணம்.",
    "Low Triglycerides": "ட்ரைகிளிசரைடு குறைவு – சாதாரணம்.",
    "High Triglycerides": "ட்ரைகிளிசரைடு அதிகம் – வெள்ளரிக்காய் 100 g, பப்பாளி 100 g, ஓட்ஸ் 50 g, சர்க்கரை தவிர்க்கவும்.",
    "Low Vldl": "விஎல்டிஎல் குறைவு – சாதாரணம்.",
    "High Vldl": "விஎல்டிஎல் அதிகம் – கெட்ட கொழுப்பு. ஓட்ஸ் 50 g, அவகாடோ 50 g, சர்க்கரை குறைக்கவும்.",
    "Low Alt": "ஏஎல்டி குறைவு – சாதாரணம்.",
    "High Alt": "ஏஎல்டி அதிகம் – கல்லீரல் பாதிப்பு. எலுமிச்சை 1, சீரகம் 5 g, கீரை 100 g, எண்ணெய் குறைக்கவும்.",
    "Low Ast": "ஏஎஸ்டி குறைவு – சாதாரணம்.",
    "High Ast": "ஏஎஸ்டி அதிகம் – கல்லீரல்/மாரடைப்பு. எலுமிச்சை 1, சீரகம் 5 g, எண்ணெய் குறைக்கவும், மருத்துவரை அணுகவும்.",
    "Low Alp": "ஏஎல்பி குறைவு – சாதாரணம்.",
    "High Alp": "ஏஎல்பி அதிகம் – எலும்பு வளர்ச்சி / கல்லீரல். மருத்துவரை அணுகவும்.",
    "Low Ggt": "ஜிஜிடி குறைவு – சாதாரணம்.",
    "High Ggt": "ஜிஜிடி அதிகம் – கல்லீரல் / மது பாதிப்பு. மது தவிர்க்கவும், மருத்துவரை அணுகவும்.",
    "Low Total Bilirubin": "மொத்த பிலிரூபின் குறைவு – சாதாரணம்.",
    "High Total Bilirubin": "மொத்த பிலிரூபின் அதிகம் – கல்லீரல் / பித்தநீர் அடைப்பு. எலுமிச்சை 1, சீரகம் 5 g, எண்ணெய் குறைக்கவும்.",
    "Low Direct Bilirubin": "டைரக்ட் பிலிரூபின் குறைவு – சாதாரணம்.",
    "High Direct Bilirubin": "டைரக்ட் பிலிரூபின் அதிகம் – பித்தநீர் அடைப்பு. மருத்துவரை அணுகவும்.",
    "Low Indirect Bilirubin": "இன்டைரக்ட் பிலிரூபின் குறைவு – சாதாரணம்.",
    "High Indirect Bilirubin": "இன்டைரக்ட் பிலிரூபின் அதிகம் – ஹீமோலிசிஸ். மருத்துவரை அணுகவும்.",
    "Low Albumin": "அல்புமின் குறைவு – ஊட்டச்சத்து குறைவு. பால் 200 ml, முட்டை 1, பீன்ஸ் 50 g.",
    "High Albumin": "அல்புமின் அதிகம் – நீர்ச்சத்து குறைவு. தண்ணீர் அதிகம்.",
    "Low Total Protein": "மொத்த புரதம் குறைவு – ஊட்டச்சத்து குறைவு. பால் 200 ml, முட்டை 1, பீன்ஸ் 50 g.",
    "High Total Protein": "மொத்த புரதம் அதிகம் – நீர்ச்சத்து குறைவு / மையிலோமா. மருத்துவரை அணுகவும்.",
    "Low Globulin": "குளோபுலின் குறைவு – நோய் எதிர்ப்பு குறைவு. பால் 200 ml, முட்டை 1, பீன்ஸ் 50 g.",
    "High Globulin": "குளோபுலின் அதிகம் – அழற்சி / நோய். எலுமிச்சை ஜூஸ் 200 ml, பூண்டு 2, மருத்துவரை அணுகவும்.",
    "Low A G Ratio": "ஏ/ஜி விகிதம் குறைவு – கல்லீரல் பாதிப்பு / நோய். மருத்துவரை அணுகவும்.",
    "High A G Ratio": "ஏ/ஜி விகிதம் அதிகம் – நீர்ச்சத்து குறைவு. தண்ணீர் அதிகம்.",
    "Low Creatinine": "கிரியடினின் குறைவு – தசை குறைவு. புரதம் அதிகம், உடற்பயிற்சி.",
    "High Creatinine": "கிரியடினின் அதிகம் – சிறுநீரக பாதிப்பு. உப்பு குறைக்கவும், தண்ணீர் 3 L, தர்பூசணி 100 g, வெள்ளரிக்காய் 100 g.",
    "Low Bun": "பியூஎன் குறைவு – சாதாரணம் / குறைந்த புரதம். புரதம் அதிகம்.",
    "High Bun": "பியூஎன் அதிகம் – சிறுநீரக பாதிப்பு / நீர்ச்சத்து குறைவு. தண்ணீர் 3 L, உப்பு குறைக்கவும்.",
    "Low Uric Acid": "யூரிக் அமிலம் குறைவு – சாதாரணம்.",
    "High Uric Acid": "யூரிக் அமிலம் அதிகம் – கால் வலி/கல். தர்பூசணி 100 g, வெள்ளரிக்காய் 100 g, பாதாம் 10, மதுபானம் தவிர்க்கவும்.",
    "Low Sodium": "சோடியம் குறைவு – நீர்ச்சத்து அதிகம். உப்பு சேர்க்கவும், மருத்துவரை அணுகவும்.",
    "High Sodium": "சோடியம் அதிகம் – நீர்ச்சத்து குறைவு. தண்ணீர் அதிகம், உப்பு குறைக்கவும்.",
    "Low Potassium": "பொட்டாசியம் குறைவு – தசை பலவீனம். வாழைப்பழம் 1, ஆரஞ்சு 1, மருத்துவரை அணுகவும்.",
    "High Potassium": "பொட்டாசியம் அதிகம் – சிறுநீரக பாதிப்பு. மருத்துவரை அணுகவும்.",
    "Low Chloride": "குளோரைடு குறைவு – நீர்ச்சத்து அதிகம். உப்பு சேர்க்கவும்.",
    "High Chloride": "குளோரைடு அதிகம் – நீர்ச்சத்து குறைவு. தண்ணீர் அதிகம்.",
    "Low Calcium": "கல்சியம் குறைவு – எலும்பு பலவீனம். பால் 200 ml, முட்டை 1, பச்சை கீரை 100 g, சூரிய ஒளி 15 நிமிடம்.",
    "High Calcium": "கல்சியம் அதிகம் – மருத்துவரை அணுகவும். தண்ணீர் அதிகம்.",
    "Low Phosphorus": "பாஸ்பரஸ் குறைவு – எலும்பு பலவீனம். பால் 200 ml, முட்டை 1, பீன்ஸ் 50 g.",
    "High Phosphorus": "பாஸ்பரஸ் அதிகம் – சிறுநீரக பாதிப்பு. மருத்துவரை அணுகவும்.",
    "Low Magnesium": "மெக்னீசியம் குறைவு – தசை பலவீனம். பால் 200 ml, பீன்ஸ் 50 g, வாழைப்பழம் 1.",
    "High Magnesium": "மெக்னீசியம் அதிகம் – சிறுநீரக பாதிப்பு. மருத்துவரை அணுகவும்.",
    "Low Tsh": "டிஎஸ்எச் குறைவு – ஹைப்பர்தைராய்டு. மருத்துவரை அணுகவும்.",
    "High Tsh": "டிஎஸ்எச் அதிகம் – ஹைப்போதைராய்டு. மருத்துவரை அணுகவும்.",
    "Low Free T4": "ஃப்ரீ டி4 குறைவு – ஹைப்போதைராய்டு. மருத்துவரை அணுகவும்.",
    "High Free T4": "ஃப்ரீ டி4 அதிகம் – ஹைப்பர்தைராய்டு. மருத்துவரை அணுகவும்.",
    "Low Free T3": "ஃப்ரீ டி3 குறைவு – ஹைப்போதைராய்டு. மருத்துவரை அணுகவும்.",
    "High Free T3": "ஃப்ரீ டி3 அதிகம் – ஹைப்பர்தைராய்டு. மருத்துவரை அணுகவும்.",
    "Low Vitamin D": "விட்டமின் D குறைவு – எலும்பு பலவீனம். சூரிய ஒளி 15 நிமிடம், முட்டை 1, பால் 200 ml, காரட் 100 g.",
    "High Vitamin D": "விட்டமின் D அதிகம் – மருத்துவரை அணுகவும். தண்ணீர் அதிகம்.",
    "Low Vitamin B12": "விட்டமின் B12 குறைவு – நரம்பு பலவீனம். முட்டை 1, பால் 200 ml, பீன்ஸ் 50 g, பச்சை கீரை 100 g.",
    "High Vitamin B12": "விட்டமின் B12 அதிகம் – சாதாரணம்.",
    "Low Ferritin": "இரும்புச்சத்து குறைவு – முருங்கைக்கீரை 75 g, பேரிச்சம்பழம் 2, சிவப்பு இறைச்சி 50 g, பீட்ரூட் 100 g.",
    "High Ferritin": "இரும்பு அதிகம் – மருத்துவரை அணுகவும்.",
    "Low Crp": "சிஆர்பி குறைவு – சாதாரணம்.",
    "High Crp": "சிஆர்பி அதிகம் – அழற்சி/தொற்று. எலுமிச்சை ஜூஸ் 200 ml, பூண்டு 2, இஞ்சி 10 g, நல்ல ஓய்வு.",
    "Low Esr": "ஈஎஸ்ஆர் குறைவு – சாதாரணம்.",
    "High Esr": "ஈஎஸ்ஆர் அதிகம் – அழற்சி/தொற்று. எலுமிச்சை ஜூஸ் 200 ml, பூண்டு 2, இஞ்சி 10 g, நல்ல ஓய்வு.",
    "Low Ph": "பிஎச் குறைவு – ஆசிடோசிஸ். தண்ணீர் 3 L, பப்பாளி 100 g, மருத்துவரை அணுகவும்.",
    "High Ph": "பிஎச் அதிகம் – அல்கலோசிஸ். எலுமிச்சை ஜூஸ் 200 ml, மருத்துவரை அணுகவும்.",
    "All parameters are within normal range.": "அனைத்து பரிசோதனைகளும் நன்றாக உள்ளன. சீரான உணவு, 30 நிமிடம் நடைப்பயிற்சி, 7–8 மணி நேரம் தூக்கம் தொடரவும்."
}

# ---------- ROUTES ----------

@app.route('/api/analyse', methods=['POST'])
def analyse():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    try:
        raw_text = robust_extract_text(file.read(), ext)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    values   = parse_values(raw_text)
    findings = analyse_report(values)
    advice   = [tamil_advice.get(f, f) for f in findings]

    return jsonify({'findings': findings, 'advice': advice, 'values': values})

@app.route('/')
def home():
    return render_template('index.html')

# ---------- RUN ----------
if __name__ == '__main__':
    app.run(debug=True)