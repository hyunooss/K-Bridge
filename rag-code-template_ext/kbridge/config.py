"""Environment configuration; teacher server remains the entry point."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')
DATA_DIR = Path(os.getenv('DATA_DIR', str(ROOT / 'runtime')))
DATA_DIR.mkdir(parents=True, exist_ok=True)
CATEGORIES = [
    {'id': 'culture', 'label': '문화 장소', 'label_en': 'Culture'},
    {'id': 'food', 'label': '음식', 'label_en': 'Food'},
    {'id': 'nature', 'label': '자연·산책', 'label_en': 'Nature'},
    {'id': 'experience', 'label': '체험·행사', 'label_en': 'Experiences'},
]
CATEGORY_IDS = {x['id'] for x in CATEGORIES}
LANGUAGES = {'ko': 'Korean', 'en': 'English'}

def feature(name):
    return os.getenv('FEATURE_' + name.upper(), 'true').lower() == 'true'

def llm_enabled():
    return os.getenv('RAG_OFFLINE', 'false').lower() != 'true'

