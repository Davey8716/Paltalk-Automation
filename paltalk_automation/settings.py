"""Persistent application settings."""

import json
import os
from pathlib import Path


LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
LEGACY_APP_DATA_DIR = LOCAL_APP_DATA / "PaltalkRoomOpener"
APP_DATA_DIR = LOCAL_APP_DATA / "Paltalk_Automation"
SETTINGS_PATH = APP_DATA_DIR / "room_names.json"
CAMERA_SETTINGS_PATH = APP_DATA_DIR / "camera_names.json"
ADMIN_SETTINGS_PATH = APP_DATA_DIR / "admin_actions.json"
APP_STATE_PATH = APP_DATA_DIR / "app_state.json"
RECENT_ROOMS_PATH = APP_DATA_DIR / "recently visited.json"
TIMER_STATE_PATH = APP_DATA_DIR / "timer_state.json"


def migrate_app_data():
    """Move existing settings to the renamed folder without replacing a folder."""
    if LEGACY_APP_DATA_DIR.is_dir() and not APP_DATA_DIR.exists():
        LEGACY_APP_DATA_DIR.rename(APP_DATA_DIR)


def load_timer_state():
    try:
        data = json.loads(TIMER_STATE_PATH.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError('Timer state must be a JSON object.')
    return data


def save_timer_state(mic_time, post_interval, mic_restrict, mic_messages, post_messages,
                     selected_mic_message='', selected_post_message=''):
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    TIMER_STATE_PATH.write_text(json.dumps({'mic_time': mic_time, 'post_interval': post_interval,
                                            'mic_restrict': mic_restrict, 'mic_messages': mic_messages,
                                            'post_messages': post_messages,
                                            'selected_mic_message': selected_mic_message,
                                            'selected_post_message': selected_post_message}, indent=2, ensure_ascii=False), encoding='utf-8')


def load_recent_rooms():
    try:
        names = json.loads(RECENT_ROOMS_PATH.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise ValueError('Saved recent rooms must be a list of room names.')
    return names


def merge_recent_rooms(names):
    saved = load_recent_rooms()
    merged = []
    seen = set()
    for name in [*names, *saved]:
        if isinstance(name, str) and name.strip() and name not in seen:
            seen.add(name)
            merged.append(name)
    if load_app_state().get('recent_rooms_alphabetical', False):
        merged.sort(key=str.casefold)
    if merged != saved:
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        RECENT_ROOMS_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding='utf-8')
    return merged


def sort_recent_rooms():
    names = load_recent_rooms()
    sorted_names = sorted(names, key=str.casefold)
    if sorted_names != names:
        RECENT_ROOMS_PATH.write_text(json.dumps(sorted_names, indent=2, ensure_ascii=False), encoding='utf-8')
    return sorted_names


def load_app_state():
    try:
        return json.loads(APP_STATE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_app_state(selected_tab=None, start_in_tray=None, recent_rooms_alphabetical=None, advert_overlay_enabled=None, section_visibility=None):
    data = load_app_state()
    if selected_tab is not None:
        data['selected_tab'] = selected_tab
    if start_in_tray is not None:
        data['start_in_tray'] = start_in_tray
    if recent_rooms_alphabetical is not None:
        data['recent_rooms_alphabetical'] = recent_rooms_alphabetical
    if advert_overlay_enabled is not None:
        data['advert_overlay_enabled'] = advert_overlay_enabled
    if section_visibility is not None:
        data['section_visibility'] = section_visibility
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    APP_STATE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_camera_settings():
    try:
        return json.loads(CAMERA_SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def load_admin_phrases():
    try:
        data = json.loads(ADMIN_SETTINGS_PATH.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []
    phrases = data.get('banned_phrases') if isinstance(data, dict) else None
    if not isinstance(phrases, list) or any(not isinstance(phrase, str) for phrase in phrases):
        raise ValueError('Saved banned phrases must be a list of text phrases.')
    return phrases


def save_admin_phrases(phrases):
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    ADMIN_SETTINGS_PATH.write_text(json.dumps({'banned_phrases': phrases}, indent=2, ensure_ascii=False), encoding='utf-8')


def save_camera_settings(names, start_on_paltalk, alphabetical=False, username_numbers=None, next_username_number=None, portrait_adjustment=True, manual_camera_prompt=False):
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    data = {"usernames": names, "start_on_paltalk": start_on_paltalk, "alphabetical": alphabetical,
            "portrait_adjustment": bool(portrait_adjustment), "manual_camera_prompt": bool(manual_camera_prompt)}
    if username_numbers is not None:
        data['username_numbers'] = username_numbers
        data['next_username_number'] = next_username_number
    CAMERA_SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_settings():
    """Return saved settings, or an empty mapping when none have been saved."""
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_settings(rooms, delay, mode, open_on_paltalk_start):
    """Save the five room entries and opening preferences."""
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "rooms": {f"room_{index}": room for index, room in enumerate(rooms, start=1)},
        "delay": delay,
        "mode": mode,
        "open_on_paltalk_start": open_on_paltalk_start,
    }
    SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def save_room_mode(mode):
    """Persist the mode without saving other unsaved room settings."""
    data = load_settings()
    data['mode'] = mode
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
