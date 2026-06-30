#!/usr/bin/env python3
"""EyeCue — an offline, manual 2D eye-animation desktop application.

Run:  python app.py
Dependency: Pillow (pip install -r requirements.txt)

This project intentionally performs no AI face generation, redrawing, or asset
replacement. It only composites and transforms the transparent PNG artwork
provided by the user.
"""
from __future__ import annotations

import csv
import copy
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

try:
    from PIL import Image, ImageChops, ImageDraw, ImageTk
except ImportError as exc:  # pragma: no cover
    raise SystemExit("EyeCue requires Pillow. Run: pip install -r requirements.txt") from exc

APP_NAME = "EyeCue"
APP_VERSION = "0.2.0 MVP"
FPS_OPTIONS = (12, 15, 24, 25, 30, 60)
CANVAS_PRESETS = {
    "HD 1080p (1920 × 1080)": (1920, 1080),
    "QHD 1440p (2560 × 1440)": (2560, 1440),
    "UHD 4K (3840 × 2160)": (3840, 2160),
    "Square (1080 × 1080)": (1080, 1080),
    "Custom": (1920, 1080),
}

ASSET_ROLES = [
    "Left eye white", "Right eye white", "Left iris", "Right iris",
    "Left pupil", "Right pupil", "Left upper eyelid", "Right upper eyelid",
    "Left lower eyelid", "Right lower eyelid", "Left eyebrow", "Right eyebrow",
    "Eye highlights", "Eye shadows", "Tears", "Face reference image",
    "Full eye-expression PNG", "Other overlay",
]

TRACKS: List[Tuple[str, float]] = [
    ("Left pupil X", 0.0), ("Left pupil Y", 0.0),
    ("Right pupil X", 0.0), ("Right pupil Y", 0.0),
    ("Left pupil scale", 1.0), ("Right pupil scale", 1.0),
    ("Left upper lid", 0.0), ("Right upper lid", 0.0),
    ("Left lower lid", 0.0), ("Right lower lid", 0.0),
    ("Left brow X", 0.0), ("Right brow X", 0.0),
    ("Left brow Y", 0.0), ("Right brow Y", 0.0),
    ("Left brow rotation", 0.0), ("Right brow rotation", 0.0),
    ("Blink", 0.0), ("Expression preset", 0.0),
    ("Eye highlights", 1.0), ("Tears", 0.0),
]
TRACK_DEFAULTS = dict(TRACKS)

GAZE_PRESETS = {
    "Look Center": (0.0, 0.0), "Look Left": (-1.0, 0.0), "Look Right": (1.0, 0.0),
    "Look Up": (0.0, -1.0), "Look Down": (0.0, 1.0),
    "Look Up Left": (-0.85, -0.85), "Look Up Right": (0.85, -0.85),
    "Look Down Left": (-0.85, 0.85), "Look Down Right": (0.85, 0.85),
    "Glance Left": (-0.65, 0.05), "Glance Right": (0.65, 0.05),
    "Look Away": (-0.9, -0.2), "Look Back": (0.0, 0.0),
    "Eye Dart Left": (-1.0, 0.0), "Eye Dart Right": (1.0, 0.0),
    "Random Small Glance": (0.0, 0.0),
}

BLINK_PRESETS = {
    "Blink": {"duration": 0.18, "strength": 1.0},
    "Quick Blink": {"duration": 0.10, "strength": 1.0},
    "Slow Blink": {"duration": 0.45, "strength": 1.0},
    "Double Blink": {"duration": 0.36, "strength": 1.0, "double": True},
    "Half Blink": {"duration": 0.22, "strength": 0.5},
    "Long Blink": {"duration": 0.80, "strength": 1.0},
    "Tired Blink": {"duration": 0.55, "strength": 0.85},
    "Nervous Blink": {"duration": 0.30, "strength": 1.0, "double": True},
    "Wink Left": {"duration": 0.28, "strength": 1.0, "eyes": "left"},
    "Wink Right": {"duration": 0.28, "strength": 1.0, "eyes": "right"},
    "Close Eyes": {"duration": 0.30, "strength": 1.0, "close_only": True},
    "Open Eyes": {"duration": 0.25, "strength": 0.0, "open_only": True},
}

# Values are deliberately neutral, normalized motion controls rather than face art.
EXPRESSION_PRESETS: Dict[str, Dict[str, float]] = {
    "Neutral": {},
    "Happy": {"upper": 0.20, "lower": 0.22, "brow_y": 0.18, "scale": 1.06},
    "Excited": {"upper": -0.08, "lower": -0.04, "brow_y": 0.40, "scale": 1.16, "highlight": 1.15},
    "Curious": {"brow_y": 0.32, "brow_rot_l": -12, "brow_rot_r": 12, "scale": 1.06},
    "Thinking": {"gaze_y": -0.45, "brow_y": 0.22, "brow_rot_l": -10, "brow_rot_r": 8},
    "Focused": {"upper": 0.16, "brow_y": -0.06, "brow_x": -0.10, "scale": 0.94},
    "Confused": {"brow_y": 0.16, "brow_rot_l": -17, "brow_rot_r": 8, "gaze_x": 0.12},
    "Skeptical": {"upper": 0.14, "brow_y": 0.08, "brow_rot_l": -14, "brow_rot_r": 12, "gaze_x": 0.38},
    "Annoyed": {"upper": 0.24, "brow_y": -0.08, "brow_x": -0.18, "brow_rot_l": 15, "brow_rot_r": -15, "scale": 0.94},
    "Angry": {"upper": 0.34, "lower": 0.10, "brow_y": -0.16, "brow_x": -0.22, "brow_rot_l": 22, "brow_rot_r": -22, "scale": 0.90},
    "Worried": {"upper": 0.06, "brow_y": 0.22, "brow_rot_l": -20, "brow_rot_r": 20, "scale": 1.04},
    "Sad": {"upper": 0.14, "lower": 0.08, "brow_y": 0.04, "brow_rot_l": -22, "brow_rot_r": 22, "gaze_y": 0.30, "scale": 0.94},
    "Tired": {"upper": 0.44, "lower": 0.12, "brow_y": -0.04, "scale": 0.90, "highlight": 0.65},
    "Sleepy": {"upper": 0.62, "lower": 0.20, "brow_y": -0.04, "scale": 0.86, "highlight": 0.45},
    "Embarrassed": {"gaze_x": 0.34, "gaze_y": 0.20, "upper": 0.14, "scale": 1.02},
    "Nervous": {"gaze_x": 0.42, "upper": 0.18, "brow_y": 0.20, "brow_rot_l": -13, "brow_rot_r": 13, "scale": 0.98},
    "Scared": {"upper": -0.10, "lower": -0.08, "brow_y": 0.46, "scale": 1.20, "highlight": 1.25},
    "Surprised": {"upper": -0.16, "lower": -0.10, "brow_y": 0.52, "scale": 1.24, "highlight": 1.2},
    "Shocked": {"upper": -0.18, "lower": -0.12, "brow_y": 0.60, "scale": 1.30, "highlight": 1.25},
    "Determined": {"upper": 0.20, "brow_y": -0.16, "brow_x": -0.18, "brow_rot_l": 15, "brow_rot_r": -15, "scale": 0.95},
    "Mischievous": {"upper": 0.14, "lower": 0.08, "brow_y": 0.14, "brow_rot_l": -12, "brow_rot_r": 18, "gaze_x": 0.45},
    "Flirty": {"upper": 0.34, "lower": 0.08, "brow_y": 0.15, "gaze_x": 0.35, "scale": 1.03},
    "Disgusted": {"upper": 0.22, "lower": 0.18, "brow_y": -0.02, "brow_rot_l": 11, "brow_rot_r": -11, "gaze_x": -0.28},
    "Crying": {"upper": 0.18, "lower": 0.20, "brow_y": 0.04, "brow_rot_l": -20, "brow_rot_r": 20, "gaze_y": 0.25, "tear": 1.0},
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def norm_path(path: str) -> str:
    return str(Path(path).expanduser().resolve())


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def ease(t: float, curve: str) -> float:
    t = clamp(t, 0.0, 1.0)
    if curve == "Ease In":
        return t * t
    if curve == "Ease Out":
        return 1.0 - (1.0 - t) * (1.0 - t)
    if curve == "Ease In/Out":
        return t * t * (3.0 - 2.0 * t)
    if curve == "Step":
        return 0.0 if t < 1.0 else 1.0
    return t


@dataclass
class Keyframe:
    frame: int
    value: float
    easing: str = "Linear"
    source: str = "Manual"
    key_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Keyframe":
        return cls(
            frame=int(data.get("frame", 0)),
            value=safe_float(data.get("value", 0.0)),
            easing=str(data.get("easing", "Linear")),
            source=str(data.get("source", "Manual")),
            key_id=str(data.get("key_id", uuid.uuid4().hex[:12])),
        )


@dataclass
class Asset:
    asset_id: str
    role: str
    path: str
    x: float = 0.0
    y: float = 0.0
    anchor_x: float = 0.5
    anchor_y: float = 0.5
    z: int = 0
    visible: bool = True
    opacity: float = 1.0
    width: int = 0
    height: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Asset":
        return cls(
            asset_id=str(data.get("asset_id", uuid.uuid4().hex[:12])),
            role=str(data.get("role", "Other overlay")),
            path=str(data.get("path", "")),
            x=safe_float(data.get("x", 0)), y=safe_float(data.get("y", 0)),
            anchor_x=safe_float(data.get("anchor_x", 0.5)), anchor_y=safe_float(data.get("anchor_y", 0.5)),
            z=int(data.get("z", 0)), visible=bool(data.get("visible", True)),
            opacity=safe_float(data.get("opacity", 1.0)), width=int(data.get("width", 0)), height=int(data.get("height", 0)),
        )


@dataclass
class ActionEvent:
    name: str
    category: str
    start_frame: int
    end_frame: int
    eyes: str
    intensity: float
    return_to_neutral: bool
    source: str = "Action"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ActionEvent":
        return cls(
            name=str(data.get("name", "Action")), category=str(data.get("category", "Other")),
            start_frame=int(data.get("start_frame", 0)), end_frame=int(data.get("end_frame", 0)),
            eyes=str(data.get("eyes", "both")), intensity=safe_float(data.get("intensity", 1.0)),
            return_to_neutral=bool(data.get("return_to_neutral", False)), source=str(data.get("source", "Action")),
        )


class Project:
    """Serializable project model with frame-based interpolation."""

    def __init__(self, name: str = "Untitled EyeCue Project", width: int = 1920, height: int = 1080, fps: int = 24):
        self.name = name
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.duration_frames = self.fps * 10
        self.assets: Dict[str, Asset] = {}
        self.tracks: Dict[str, List[Keyframe]] = {track: [] for track, _ in TRACKS}
        self.track_settings: Dict[str, Dict[str, Any]] = {
            track: {"visible": True, "locked": False, "name": track} for track, _ in TRACKS
        }
        self.eye_config: Dict[str, Dict[str, Any]] = {
            "left": {"mask": [720, 400, 260, 150], "range_x": 60.0, "range_y": 35.0, "linked": True},
            "right": {"mask": [1000, 400, 260, 150], "range_x": 60.0, "range_y": 35.0, "linked": True},
        }
        self.markers: List[Dict[str, Any]] = []
        self.actions: List[ActionEvent] = []
        self.presets: Dict[str, Dict[str, Any]] = {}
        # Latest action recipe is serializable and can be saved as a reusable preset.
        self.last_action_recipe: Dict[str, Any] = {}
        self.audio_reference: str = ""
        self.video_reference: str = ""
        self.notes: List[Dict[str, Any]] = []
        self.project_path: str = ""
        self.dirty: bool = False

    def seconds_to_frame(self, seconds: float) -> int:
        return max(0, int(round(safe_float(seconds) * self.fps)))

    def frame_to_seconds(self, frame: int) -> float:
        return max(0, int(frame)) / float(self.fps)

    def timecode(self, frame: int) -> str:
        frame = max(0, int(frame))
        total_seconds = frame // self.fps
        ff = frame % self.fps
        hh = total_seconds // 3600
        mm = (total_seconds % 3600) // 60
        ss = total_seconds % 60
        return f"{hh:02}:{mm:02}:{ss:02}:{ff:02}"

    def track_default(self, track: str) -> float:
        return safe_float(TRACK_DEFAULTS.get(track, 0.0))

    def ensure_duration(self, frame: int) -> None:
        if frame > self.duration_frames:
            self.duration_frames = max(frame + self.fps, self.duration_frames)

    def sorted_keys(self, track: str) -> List[Keyframe]:
        self.tracks.setdefault(track, [])
        return sorted(self.tracks[track], key=lambda item: (item.frame, item.key_id))

    def evaluate(self, track: str, frame: int) -> float:
        keys = self.sorted_keys(track)
        default = self.track_default(track)
        if not keys:
            return default
        if frame < keys[0].frame:
            return default
        if frame >= keys[-1].frame:
            return keys[-1].value
        left = keys[0]
        right = keys[-1]
        for i in range(len(keys) - 1):
            if keys[i].frame <= frame <= keys[i + 1].frame:
                left, right = keys[i], keys[i + 1]
                break
        span = max(1, right.frame - left.frame)
        amount = (frame - left.frame) / span
        amount = ease(amount, left.easing)
        return left.value + (right.value - left.value) * amount

    def add_keyframe(self, track: str, frame: int, value: float, easing: str = "Linear", source: str = "Manual", replace_same_frame: bool = True) -> Keyframe:
        self.tracks.setdefault(track, [])
        setting = self.track_settings.setdefault(track, {"visible": True, "locked": False, "name": track})
        if setting.get("locked"):
            raise ValueError(f"Track is locked: {setting.get('name', track)}")
        frame = max(0, int(frame))
        value = safe_float(value)
        if replace_same_frame:
            for existing in self.tracks[track]:
                if existing.frame == frame:
                    existing.value, existing.easing, existing.source = value, easing, source
                    self.ensure_duration(frame)
                    self.dirty = True
                    return existing
        key = Keyframe(frame=frame, value=value, easing=easing, source=source)
        self.tracks[track].append(key)
        self.ensure_duration(frame)
        self.dirty = True
        return key

    def remove_range(self, tracks: Iterable[str], start: int, end: int) -> None:
        for track in tracks:
            if self.track_settings.get(track, {}).get("locked"):
                continue
            self.tracks[track] = [key for key in self.tracks.get(track, []) if not (start <= key.frame <= end)]
        self.dirty = True

    def delete_key(self, track: str, key_id: str) -> bool:
        original = self.tracks.get(track, [])
        filtered = [item for item in original if item.key_id != key_id]
        if len(filtered) != len(original):
            self.tracks[track] = filtered
            self.dirty = True
            return True
        return False

    def move_keyframe(self, track: str, key_id: str, frame: int) -> bool:
        """Move one key safely; dropping on another key replaces that frame's key."""
        if self.track_settings.get(track, {}).get("locked"):
            raise ValueError(f"Track is locked: {self.track_settings.get(track, {}).get('name', track)}")
        found_track, key = self.find_key(key_id)
        if found_track != track or key is None:
            return False
        frame = max(0, int(frame))
        self.tracks[track] = [item for item in self.tracks.get(track, []) if item.key_id == key_id or item.frame != frame]
        key.frame = frame
        self.ensure_duration(frame)
        self.dirty = True
        return True

    def find_key(self, key_id: str) -> Tuple[Optional[str], Optional[Keyframe]]:
        for track, keys in self.tracks.items():
            for key in keys:
                if key.key_id == key_id:
                    return track, key
        return None, None

    def nearest_action_name(self, frame: int) -> Tuple[str, str, str]:
        active = [item for item in self.actions if item.start_frame <= frame <= item.end_frame]
        if not active:
            return "neutral", "center", "none"
        latest_expression = [item for item in active if item.category == "Expression"]
        latest_gaze = [item for item in active if item.category == "Gaze"]
        expression = latest_expression[-1].name.lower().replace(" ", "_") if latest_expression else "neutral"
        gaze = latest_gaze[-1].name.lower().replace("look_", "").replace(" ", "_") if latest_gaze else "center"
        event = active[-1].name
        return expression, gaze, event

    def to_dict(self) -> Dict[str, Any]:
        return {
            "format": "EyeCue Project", "version": APP_VERSION, "name": self.name,
            "canvas": {"width": self.width, "height": self.height, "fps": self.fps, "duration_frames": self.duration_frames},
            "assets": [asset.to_dict() for asset in self.assets.values()],
            "tracks": {track: [key.to_dict() for key in keys] for track, keys in self.tracks.items()},
            "track_settings": self.track_settings, "eye_config": self.eye_config,
            "markers": self.markers, "actions": [action.to_dict() for action in self.actions],
            "presets": self.presets, "last_action_recipe": self.last_action_recipe,
            "audio_reference": self.audio_reference, "video_reference": self.video_reference,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], project_path: str = "") -> "Project":
        canvas = data.get("canvas", {})
        project = cls(data.get("name", "Untitled EyeCue Project"), canvas.get("width", 1920), canvas.get("height", 1080), canvas.get("fps", 24))
        project.duration_frames = int(canvas.get("duration_frames", project.fps * 10))
        project.assets = {asset.asset_id: asset for asset in (Asset.from_dict(item) for item in data.get("assets", []))}
        project.tracks = {track: [] for track, _ in TRACKS}
        for track, raw_keys in data.get("tracks", {}).items():
            project.tracks[track] = [Keyframe.from_dict(item) for item in raw_keys]
        for track, _default in TRACKS:
            project.tracks.setdefault(track, [])
        settings = data.get("track_settings", {})
        project.track_settings = {track: {"visible": True, "locked": False, "name": track} for track, _ in TRACKS}
        for track, value in settings.items():
            project.track_settings.setdefault(track, {"visible": True, "locked": False, "name": track}).update(value)
        project.eye_config = data.get("eye_config", project.eye_config)
        for side in ("left", "right"):
            project.eye_config.setdefault(side, {"mask": [0, 0, 200, 120], "range_x": 50, "range_y": 25, "linked": True})
            project.eye_config[side].setdefault("mask", [0, 0, 200, 120])
            project.eye_config[side].setdefault("range_x", 50)
            project.eye_config[side].setdefault("range_y", 25)
            project.eye_config[side].setdefault("linked", True)
        project.markers = list(data.get("markers", []))
        project.actions = [ActionEvent.from_dict(item) for item in data.get("actions", [])]
        project.presets = dict(data.get("presets", {}))
        project.last_action_recipe = dict(data.get("last_action_recipe", {}))
        project.audio_reference = str(data.get("audio_reference", ""))
        project.video_reference = str(data.get("video_reference", ""))
        project.notes = list(data.get("notes", []))
        project.project_path = project_path
        project.dirty = False
        return project


class UndoManager:
    def __init__(self, limit: int = 50):
        self.limit = limit
        self.undo_stack: List[Dict[str, Any]] = []
        self.redo_stack: List[Dict[str, Any]] = []

    def capture(self, project: Project, label: str) -> None:
        snapshot = {"label": label, "project": copy.deepcopy(project.to_dict())}
        self.undo_stack.append(snapshot)
        if len(self.undo_stack) > self.limit:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self, current: Project) -> Optional[Tuple[Project, str]]:
        if not self.undo_stack:
            return None
        previous = self.undo_stack.pop()
        self.redo_stack.append({"label": previous["label"], "project": copy.deepcopy(current.to_dict())})
        project = Project.from_dict(previous["project"], current.project_path)
        return project, previous["label"]

    def redo(self, current: Project) -> Optional[Tuple[Project, str]]:
        if not self.redo_stack:
            return None
        next_snapshot = self.redo_stack.pop()
        self.undo_stack.append({"label": next_snapshot["label"], "project": copy.deepcopy(current.to_dict())})
        project = Project.from_dict(next_snapshot["project"], current.project_path)
        return project, next_snapshot["label"]


class AssetCache:
    """Lazy RGBA image cache. Missing linked files are non-fatal."""
    def __init__(self):
        self._items: Dict[str, Image.Image] = {}
        self._mtimes: Dict[str, float] = {}

    def clear(self) -> None:
        self._items.clear()
        self._mtimes.clear()

    def get(self, path: str) -> Optional[Image.Image]:
        if not path or not os.path.exists(path):
            return None
        try:
            mtime = os.path.getmtime(path)
            if path not in self._items or self._mtimes.get(path) != mtime:
                with Image.open(path) as opened:
                    self._items[path] = opened.convert("RGBA")
                self._mtimes[path] = mtime
            return self._items[path]
        except Exception:
            return None


class EyeRenderer:
    def __init__(self, project: Project, cache: AssetCache):
        self.project = project
        self.cache = cache

    @staticmethod
    def _side_from_role(role: str) -> Optional[str]:
        role_low = role.lower()
        if role_low.startswith("left "):
            return "left"
        if role_low.startswith("right "):
            return "right"
        return None

    @staticmethod
    def _kind(role: str) -> str:
        return role.lower().replace("left ", "").replace("right ", "")

    def _mask_for_side(self, side: str, size: Tuple[int, int]) -> Image.Image:
        mask_box = self.project.eye_config.get(side, {}).get("mask", [0, 0, 0, 0])
        x, y, width, height = [int(round(safe_float(item))) for item in mask_box]
        mask = Image.new("L", size, 0)
        if width > 0 and height > 0:
            draw = ImageDraw.Draw(mask)
            draw.ellipse((x, y, x + width, y + height), fill=255)
        return mask

    def _transform_asset(self, asset: Asset, image: Image.Image, frame: int) -> Tuple[Image.Image, int, int, Optional[str], str]:
        role = asset.role
        side = self._side_from_role(role)
        kind = self._kind(role)
        out = image
        x, y = asset.x, asset.y
        alpha = clamp(asset.opacity, 0.0, 1.0)
        if alpha < 1:
            out = out.copy()
            out.putalpha(out.getchannel("A").point(lambda value: int(value * alpha)))

        # These global asset roles are not prefixed left/right, but still need
        # their corresponding animation controls applied.
        if "highlight" in kind:
            highlight = clamp(self.project.evaluate("Eye highlights", frame), 0.0, 1.5)
            if abs(highlight - 1.0) > 0.0001:
                out = out.copy()
                out.putalpha(out.getchannel("A").point(lambda value: int(value * highlight)))
        if "tear" in kind:
            tears = clamp(self.project.evaluate("Tears", frame), 0.0, 1.0)
            out = out.copy()
            out.putalpha(out.getchannel("A").point(lambda value: int(value * tears)))

        if side:
            pupil_x = self.project.evaluate(f"{side.title()} pupil X", frame)
            pupil_y = self.project.evaluate(f"{side.title()} pupil Y", frame)
            pupil_scale = self.project.evaluate(f"{side.title()} pupil scale", frame)
            upper = clamp(self.project.evaluate(f"{side.title()} upper lid", frame), 0.0, 1.0)
            lower = clamp(self.project.evaluate(f"{side.title()} lower lid", frame), 0.0, 1.0)
            blink = clamp(self.project.evaluate("Blink", frame), 0.0, 1.0)
            config = self.project.eye_config.get(side, {})
            if "pupil" in kind or "iris" in kind:
                x += pupil_x * safe_float(config.get("range_x", 50))
                y += pupil_y * safe_float(config.get("range_y", 25))
                if abs(pupil_scale - 1.0) > 0.001:
                    new_w = max(1, int(round(out.width * pupil_scale)))
                    new_h = max(1, int(round(out.height * pupil_scale)))
                    out = out.resize((new_w, new_h), Image.Resampling.LANCZOS)
                    x -= (new_w - image.width) * asset.anchor_x
                    y -= (new_h - image.height) * asset.anchor_y
                # In the absence of eyelid PNGs, fading pupil/iris prevents visible spill during closure.
                all_lid = max(upper, lower, blink)
                if all_lid > 0 and not self._has_eyelid_assets(side):
                    out = out.copy()
                    out.putalpha(out.getchannel("A").point(lambda value: int(value * (1.0 - all_lid))))
            elif "upper eyelid" in kind:
                x += 0
                y += (max(upper, blink) * safe_float(config.get("mask", [0, 0, 0, 120])[3]) * 0.48)
            elif "lower eyelid" in kind:
                y -= (max(lower, blink) * safe_float(config.get("mask", [0, 0, 0, 120])[3]) * 0.36)
            elif "eyebrow" in kind:
                x += self.project.evaluate(f"{side.title()} brow X", frame) * safe_float(config.get("range_x", 50)) * 0.45
                y -= self.project.evaluate(f"{side.title()} brow Y", frame) * safe_float(config.get("mask", [0, 0, 0, 120])[3]) * 0.35
                rotation = self.project.evaluate(f"{side.title()} brow rotation", frame)
                if abs(rotation) > 0.1:
                    before_w, before_h = out.size
                    out = out.rotate(-rotation, resample=Image.Resampling.BICUBIC, expand=True)
                    # Keep the configured anchor stable as the rotated image expands.
                    x -= (out.width - before_w) * asset.anchor_x
                    y -= (out.height - before_h) * asset.anchor_y
        return out, int(round(x)), int(round(y)), side, kind

    def _has_eyelid_assets(self, side: str) -> bool:
        token = f"{side} "
        return any(asset.visible and asset.role.lower().startswith(token) and "eyelid" in asset.role.lower() for asset in self.project.assets.values())

    def render(self, frame: int, only_asset_id: Optional[str] = None) -> Image.Image:
        width, height = self.project.width, self.project.height
        composite = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        assets = sorted(self.project.assets.values(), key=lambda item: (item.z, item.asset_id))
        for asset in assets:
            if not asset.visible or (only_asset_id and asset.asset_id != only_asset_id):
                continue
            image = self.cache.get(asset.path)
            if image is None:
                continue
            transformed, x, y, side, kind = self._transform_asset(asset, image, frame)
            if side and ("pupil" in kind or "iris" in kind):
                # Composite first, then constrain the actual alpha to the configured eye mask.
                layer = Image.new("RGBA", composite.size, (0, 0, 0, 0))
                layer.alpha_composite(transformed, (x, y))
                alpha = layer.getchannel("A")
                mask = self._mask_for_side(side, composite.size)
                alpha = ImageChops.multiply(alpha, mask)
                layer.putalpha(alpha)
                composite.alpha_composite(layer)
            else:
                composite.alpha_composite(transformed, (x, y))
        return composite

    def overlay_guides(self, rendered: Image.Image, show_masks: bool, show_bounds: bool, show_anchors: bool) -> Image.Image:
        if not (show_masks or show_bounds or show_anchors):
            return rendered
        overlay = rendered.copy()
        draw = ImageDraw.Draw(overlay, "RGBA")
        for side in ("left", "right"):
            x, y, width, height = self.project.eye_config.get(side, {}).get("mask", [0, 0, 0, 0])
            if show_masks:
                draw.ellipse((x, y, x + width, y + height), outline=(80, 220, 255, 220), width=2)
            if show_bounds:
                rx = self.project.eye_config.get(side, {}).get("range_x", 0)
                ry = self.project.eye_config.get(side, {}).get("range_y", 0)
                cx, cy = x + width / 2, y + height / 2
                draw.rectangle((cx - rx, cy - ry, cx + rx, cy + ry), outline=(255, 190, 60, 180), width=1)
        if show_anchors:
            for asset in self.project.assets.values():
                if not asset.visible:
                    continue
                image = self.cache.get(asset.path)
                if image:
                    px = asset.x + image.width * asset.anchor_x
                    py = asset.y + image.height * asset.anchor_y
                    draw.line((px - 6, py, px + 6, py), fill=(255, 80, 160, 255), width=1)
                    draw.line((px, py - 6, px, py + 6), fill=(255, 80, 160, 255), width=1)
        return overlay


class TimingDialog(tk.Toplevel):
    """Shared timing panel used by every action button before keyframes are committed."""
    def __init__(self, parent: tk.Misc, title: str, project: Project, playhead: int, category: str, action_name: str, defaults: Optional[Dict[str, Any]], callback: Callable[[Dict[str, Any]], None]):
        super().__init__(parent)
        self.title(f"{APP_NAME} — {title}")
        self.transient(parent)
        self.grab_set()
        self.callback = callback
        self.project = project
        self.category = category
        self.action_name = action_name
        self._playhead = playhead
        defaults = copy.deepcopy(defaults or {})
        start_s = safe_float(defaults.get("start", project.frame_to_seconds(playhead)), project.frame_to_seconds(playhead))
        duration = safe_float(defaults.get("duration", 0.6), 0.6)
        if category == "Gaze":
            base_in, base_hold, base_out = 0.15, max(0.0, duration - 0.35), 0.20
        elif category == "Blink":
            base_in, base_hold, base_out = duration * 0.38, duration * 0.24, duration * 0.38
        else:
            base_in, base_hold, base_out = 0.18, max(0.0, duration - 0.38), 0.20
        transition_in = safe_float(defaults.get("transition_in", base_in), base_in)
        hold = safe_float(defaults.get("hold", base_hold), base_hold)
        transition_out = safe_float(defaults.get("transition_out", base_out), base_out)
        self.vars: Dict[str, tk.Variable] = {
            "start": tk.StringVar(value=f"{start_s:.3f}"),
            "transition_in": tk.StringVar(value=f"{transition_in:.3f}"),
            "hold": tk.StringVar(value=f"{hold:.3f}"),
            "transition_out": tk.StringVar(value=f"{transition_out:.3f}"),
            "intensity": tk.StringVar(value=f"{safe_float(defaults.get('intensity', 1.0), 1.0):.3f}"),
            "ease_in": tk.StringVar(value=str(defaults.get("ease_in", "Ease In/Out"))),
            "ease_out": tk.StringVar(value=str(defaults.get("ease_out", "Ease In/Out"))),
            "repeat": tk.StringVar(value=str(max(1, int(safe_float(defaults.get("repeat", 1), 1))))),
            "eyes": tk.StringVar(value=str(defaults.get("eyes", "both"))),
            "blend": tk.StringVar(value=str(defaults.get("blend", "Add as new animation layer"))),
            "return": tk.BooleanVar(value=bool(defaults.get("return", category == "Gaze"))),
            "loop": tk.BooleanVar(value=bool(defaults.get("loop", False))),
            "start_at_playhead": tk.BooleanVar(value=bool(defaults.get("start_at_playhead", True))),
        }
        body = ttk.Frame(self, padding=12)
        body.grid(sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        ttk.Label(body, text=action_name, style="DialogTitle.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))
        ttk.Label(body, text=f"Current playhead: {project.timecode(playhead)}  •  Frames are rounded at {project.fps} FPS").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 10))
        fields = [
            ("Start time (sec)", "start"), ("Transition in (sec)", "transition_in"),
            ("Hold (sec)", "hold"), ("Transition out (sec)", "transition_out"),
            ("Intensity", "intensity"), ("Repeat count", "repeat"),
        ]
        for index, (label, key) in enumerate(fields):
            row, col = 2 + index // 2, (index % 2) * 2
            ttk.Label(body, text=label).grid(row=row, column=col, sticky="w", padx=(0, 6), pady=4)
            ttk.Entry(body, width=13, textvariable=self.vars[key]).grid(row=row, column=col + 1, sticky="ew", pady=4)
        row = 5
        ttk.Label(body, text="Ease in").grid(row=row, column=0, sticky="w", pady=4)
        ttk.Combobox(body, textvariable=self.vars["ease_in"], values=["Linear", "Ease In", "Ease Out", "Ease In/Out", "Step"], width=15, state="readonly").grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Label(body, text="Ease out").grid(row=row, column=2, sticky="w", padx=(10, 6), pady=4)
        ttk.Combobox(body, textvariable=self.vars["ease_out"], values=["Linear", "Ease In", "Ease Out", "Ease In/Out", "Step"], width=15, state="readonly").grid(row=row, column=3, sticky="ew", pady=4)
        ttk.Label(body, text="Apply to").grid(row=6, column=0, sticky="w", pady=4)
        ttk.Combobox(body, textvariable=self.vars["eyes"], values=["both", "left", "right"], width=15, state="readonly").grid(row=6, column=1, sticky="ew", pady=4)
        ttk.Label(body, text="Edit mode").grid(row=6, column=2, sticky="w", padx=(10, 6), pady=4)
        ttk.Combobox(body, textvariable=self.vars["blend"], values=["Add as new animation layer", "Replace existing animation in selected range"], width=27, state="readonly").grid(row=6, column=3, sticky="ew", pady=4)
        ttk.Checkbutton(body, text="Start at current playhead", variable=self.vars["start_at_playhead"], command=self._set_playhead).grid(row=7, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Checkbutton(body, text="Return to neutral / prior pose", variable=self.vars["return"]).grid(row=7, column=2, columnspan=2, sticky="w", pady=4)
        ttk.Checkbutton(body, text="Loop repeated action", variable=self.vars["loop"]).grid(row=8, column=0, columnspan=2, sticky="w", pady=4)
        total_label = ttk.Label(body, text="")
        total_label.grid(row=8, column=2, columnspan=2, sticky="e", pady=4)
        def update_total(*_args: Any) -> None:
            total = sum(safe_float(self.vars[key].get()) for key in ("transition_in", "hold", "transition_out"))
            total_label.configure(text=f"Total: {total:.3f} sec  /  {max(1, round(total * project.fps))} frames")
        for key in ("transition_in", "hold", "transition_out"):
            self.vars[key].trace_add("write", update_total)
        update_total()
        buttons = ttk.Frame(body)
        buttons.grid(row=9, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Create editable keyframes", style="Accent.TButton", command=self._submit).pack(side="right")
        for col in range(4):
            body.columnconfigure(col, weight=1 if col in (1, 3) else 0)
        self.bind("<Return>", lambda event: self._submit())

    def _set_playhead(self) -> None:
        if bool(self.vars["start_at_playhead"].get()):
            self.vars["start"].set(f"{self.project.frame_to_seconds(self._playhead):.3f}")

    def _submit(self) -> None:
        try:
            start_value = self.project.frame_to_seconds(self._playhead) if bool(self.vars["start_at_playhead"].get()) else safe_float(self.vars["start"].get())
            config: Dict[str, Any] = {
                "start": max(0.0, start_value),
                "transition_in": max(0.0, safe_float(self.vars["transition_in"].get())),
                "hold": max(0.0, safe_float(self.vars["hold"].get())),
                "transition_out": max(0.0, safe_float(self.vars["transition_out"].get())),
                "intensity": clamp(safe_float(self.vars["intensity"].get(), 1.0), 0.0, 2.0),
                "repeat": max(1, int(safe_float(self.vars["repeat"].get(), 1))),
                "ease_in": self.vars["ease_in"].get(), "ease_out": self.vars["ease_out"].get(),
                "eyes": self.vars["eyes"].get(), "blend": self.vars["blend"].get(),
                "return": bool(self.vars["return"].get()), "loop": bool(self.vars["loop"].get()),
            }
            self.callback(config)
            self.destroy()
        except Exception as exc:
            messagebox.showerror("Check timing values", str(exc), parent=self)


class PreviewCanvas(ttk.Frame):
    def __init__(self, parent: tk.Misc, app: "EyeCueApp"):
        super().__init__(parent)
        self.app = app
        self.canvas = tk.Canvas(self, background="#26282c", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.last_drag: Optional[Tuple[int, int]] = None
        self.photo: Optional[ImageTk.PhotoImage] = None
        self.image_item: Optional[int] = None
        self.show_masks = tk.BooleanVar(value=False)
        self.show_bounds = tk.BooleanVar(value=False)
        self.show_anchors = tk.BooleanVar(value=False)
        self.onion = tk.BooleanVar(value=False)
        self.checker = tk.BooleanVar(value=True)
        self.canvas.bind("<Configure>", lambda _event: self.refresh())
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", lambda _event: self._zoom_at(1.12))
        self.canvas.bind("<Button-5>", lambda _event: self._zoom_at(1 / 1.12))
        self.canvas.bind("<ButtonPress-1>", self._left_down)
        self.canvas.bind("<B1-Motion>", self._left_move)
        self.canvas.bind("<ButtonRelease-1>", self._left_up)
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.bind("<ButtonPress-3>", self._pan_start)
        self.canvas.bind("<B3-Motion>", self._pan_move)
        self.draw_start: Optional[Tuple[float, float]] = None
        self.draw_item: Optional[int] = None
        self.display_left = 0.0
        self.display_top = 0.0
        self.display_scale = 1.0

    def _wheel(self, event: tk.Event) -> None:
        self._zoom_at(1.12 if event.delta > 0 else 1 / 1.12)

    def _zoom_at(self, multiplier: float) -> None:
        self.zoom = clamp(self.zoom * multiplier, 0.05, 8.0)
        self.refresh()

    def fit(self) -> None:
        cw, ch = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        project = self.app.project
        self.zoom = min((cw - 24) / max(1, project.width), (ch - 24) / max(1, project.height))
        self.zoom = clamp(self.zoom, 0.05, 4.0)
        self.pan_x = self.pan_y = 0.0
        self.refresh()

    def _pan_start(self, event: tk.Event) -> None:
        self.last_drag = (event.x, event.y)

    def _pan_move(self, event: tk.Event) -> None:
        if self.last_drag:
            self.pan_x += event.x - self.last_drag[0]
            self.pan_y += event.y - self.last_drag[1]
            self.last_drag = (event.x, event.y)
            self.refresh()

    def _is_mask_draw_target(self) -> bool:
        return bool(getattr(self.app, "mask_draw_mode", False)) and self is getattr(self.app, "setup_preview", None)

    def _left_down(self, event: tk.Event) -> None:
        if not self._is_mask_draw_target():
            return
        self.draw_start = (event.x, event.y)
        if self.draw_item is not None:
            self.canvas.delete(self.draw_item)
        self.draw_item = self.canvas.create_oval(event.x, event.y, event.x, event.y, outline="#5fe1ff", width=2, dash=(4, 2), tags="mask_draw")

    def _left_move(self, event: tk.Event) -> None:
        if not self._is_mask_draw_target() or self.draw_start is None or self.draw_item is None:
            return
        self.canvas.coords(self.draw_item, self.draw_start[0], self.draw_start[1], event.x, event.y)

    def _left_up(self, event: tk.Event) -> None:
        if not self._is_mask_draw_target() or self.draw_start is None:
            return
        x0, y0 = self.draw_start
        x1, y1 = event.x, event.y
        self.draw_start = None
        if self.draw_item is not None:
            self.canvas.delete(self.draw_item)
            self.draw_item = None
        sx = max(0.0001, self.display_scale)
        left = min(x0, x1)
        top = min(y0, y1)
        width = abs(x1 - x0)
        height = abs(y1 - y0)
        if width < 5 or height < 5:
            return
        self.app.apply_drawn_mask([
            (left - self.display_left) / sx,
            (top - self.display_top) / sx,
            width / sx,
            height / sx,
        ])

    @staticmethod
    def _checkerboard(size: Tuple[int, int], cell: int = 16) -> Image.Image:
        width, height = size
        image = Image.new("RGBA", size, (52, 54, 58, 255))
        draw = ImageDraw.Draw(image)
        for y in range(0, height, cell):
            for x in range(0, width, cell):
                if (x // cell + y // cell) % 2 == 0:
                    draw.rectangle((x, y, x + cell, y + cell), fill=(72, 74, 80, 255))
        return image

    def refresh(self) -> None:
        try:
            frame = self.app.playhead
            renderer = self.app.renderer
            base = renderer.render(frame)
            if self.onion.get():
                previous = renderer.render(max(0, frame - 1))
                upcoming = renderer.render(min(self.app.project.duration_frames, frame + 1))
                ghost = Image.new("RGBA", base.size, (0, 0, 0, 0))
                previous.putalpha(previous.getchannel("A").point(lambda value: int(value * 0.16)))
                upcoming.putalpha(upcoming.getchannel("A").point(lambda value: int(value * 0.16)))
                ghost.alpha_composite(previous)
                ghost.alpha_composite(upcoming)
                ghost.alpha_composite(base)
                base = ghost
            base = renderer.overlay_guides(base, self.show_masks.get(), self.show_bounds.get(), self.show_anchors.get())
            if self.checker.get():
                background = self._checkerboard(base.size)
                background.alpha_composite(base)
                base = background
            target_w = max(1, int(round(base.width * self.zoom)))
            target_h = max(1, int(round(base.height * self.zoom)))
            base = base.resize((target_w, target_h), Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(base)
            canvas_w, canvas_h = self.canvas.winfo_width(), self.canvas.winfo_height()
            x = canvas_w / 2 + self.pan_x
            y = canvas_h / 2 + self.pan_y
            self.display_scale = self.zoom
            self.display_left = x - target_w / 2
            self.display_top = y - target_h / 2
            if self.image_item is None:
                self.image_item = self.canvas.create_image(x, y, image=self.photo)
            else:
                self.canvas.itemconfigure(self.image_item, image=self.photo)
                self.canvas.coords(self.image_item, x, y)
        except tk.TclError:
            pass
        except Exception:
            traceback.print_exc()


class TimelineView(ttk.Frame):
    """Frame timeline with draggable keys, Shift multi-selection and clipboard shortcuts."""
    ROW_H = 25
    LABEL_W = 178
    HEADER_H = 24

    def __init__(self, parent: tk.Misc, app: "EyeCueApp"):
        super().__init__(parent)
        self.app = app
        self.zoom = 5.0  # pixels per frame
        self.selected: Optional[Tuple[str, str]] = None
        self.selected_keys: Set[Tuple[str, str]] = set()
        self.dragging: Optional[Tuple[str, str]] = None
        self.canvas = tk.Canvas(self, background="#17191d", highlightthickness=0, height=280)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.hbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar.grid(row=1, column=0, sticky="ew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        self.canvas.bind("<Button-1>", self._mouse_down)
        self.canvas.bind("<B1-Motion>", self._mouse_move)
        self.canvas.bind("<ButtonRelease-1>", self._mouse_up)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", lambda _event: self._zoom(1.18))
        self.canvas.bind("<Button-5>", lambda _event: self._zoom(1 / 1.18))
        self.canvas.bind("<Control-c>", lambda _event: self._shortcut(self.app.copy_selected_keys))
        self.canvas.bind("<Control-v>", lambda _event: self._shortcut(self.app.paste_keyframes))
        self.canvas.bind("<Delete>", lambda _event: self._shortcut(self.app.delete_selected_keys))
        self.canvas.bind("<BackSpace>", lambda _event: self._shortcut(self.app.delete_selected_keys))

    def _shortcut(self, command: Callable[[], None]) -> str:
        command()
        return "break"

    def visible_tracks(self) -> List[str]:
        return [track for track, _ in TRACKS if self.app.project.track_settings.get(track, {}).get("visible", True)]

    def frame_x(self, frame: int) -> float:
        return self.LABEL_W + frame * self.zoom

    def draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        project = self.app.project
        tracks = self.visible_tracks()
        rows_h = max(1, len(tracks) * self.ROW_H + self.HEADER_H)
        timeline_w = max(self.LABEL_W + project.duration_frames * self.zoom + 120, canvas.winfo_width())
        canvas.configure(scrollregion=(0, 0, timeline_w, rows_h))
        canvas.create_rectangle(0, 0, timeline_w, self.HEADER_H, fill="#24282e", outline="")
        canvas.create_rectangle(0, 0, self.LABEL_W, rows_h, fill="#202329", outline="")
        target = max(1, int(70 / max(0.5, self.zoom)))
        major = 1
        while major < target:
            major *= 2
        for frame in range(0, project.duration_frames + major, major):
            x = self.frame_x(frame)
            canvas.create_line(x, 0, x, rows_h, fill="#333840")
            canvas.create_text(x + 3, 4, anchor="nw", fill="#cbd4df", text=f"{frame / project.fps:.2f}s")
        for index, track in enumerate(tracks):
            y0 = self.HEADER_H + index * self.ROW_H
            y1 = y0 + self.ROW_H
            fill = "#1b1e23" if index % 2 == 0 else "#1f2228"
            canvas.create_rectangle(self.LABEL_W, y0, timeline_w, y1, fill=fill, outline="#2d323a")
            display_name = project.track_settings.get(track, {}).get("name", track)
            locked = project.track_settings.get(track, {}).get("locked", False)
            canvas.create_text(8, y0 + self.ROW_H / 2, anchor="w", fill="#b8c4d2" if not locked else "#78818d", text=("🔒 " if locked else "") + display_name)
            for key in project.sorted_keys(track):
                x, y = self.frame_x(key.frame), y0 + self.ROW_H / 2
                selected = (track, key.key_id) in self.selected_keys
                radius = 6 if selected else 4
                fill_key = "#efb64d" if selected else "#65b8e6"
                canvas.create_polygon(x, y - radius, x + radius, y, x, y + radius, x - radius, y,
                                      fill=fill_key, outline="#0e1115", tags=("key", f"key::{track}::{key.key_id}"))
        for marker in project.markers:
            frame = int(marker.get("frame", 0))
            x = self.frame_x(frame)
            canvas.create_line(x, 0, x, rows_h, fill="#ef8da9", width=2)
            canvas.create_text(x + 3, self.HEADER_H + 2, anchor="nw", fill="#f6a8bd", text=str(marker.get("label", "Marker")))
        play_x = self.frame_x(self.app.playhead)
        canvas.create_line(play_x, 0, play_x, rows_h, fill="#ff5d5d", width=2)
        canvas.create_polygon(play_x - 6, 0, play_x + 6, 0, play_x, 8, fill="#ff5d5d", outline="")

    def _track_at_y(self, y: float) -> Optional[str]:
        index = int((self.canvas.canvasy(y) - self.HEADER_H) // self.ROW_H)
        tracks = self.visible_tracks()
        return tracks[index] if 0 <= index < len(tracks) else None

    def _mouse_down(self, event: tk.Event) -> None:
        self.canvas.focus_set()
        x, _y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        clicked = self.canvas.find_withtag("current")
        tags = self.canvas.gettags(clicked[0]) if clicked else ()
        key_tag = next((tag for tag in tags if tag.startswith("key::")), "")
        shift = bool(event.state & 0x0001)
        if key_tag:
            _, track, key_id = key_tag.split("::", 2)
            item = (track, key_id)
            if shift:
                if item in self.selected_keys:
                    self.selected_keys.remove(item)
                    self.selected = next(iter(self.selected_keys), None)
                    if self.selected is None:
                        self.app.clear_key_selection()
                        self.draw()
                        return
                    self.app.select_key(*self.selected, preserve_timeline_selection=True)
                else:
                    self.selected_keys.add(item)
                    self.selected = item
                    self.app.select_key(track, key_id, preserve_timeline_selection=True)
                self.draw()
                return
            self.selected_keys = {item}
            self.selected = item
            if not self.app.project.track_settings.get(track, {}).get("locked"):
                self.app.undo_manager.capture(self.app.project, "Move keyframe")
                self.dragging = item
            self.app.select_key(track, key_id, preserve_timeline_selection=True)
            self.draw()
            return
        if x >= self.LABEL_W:
            frame = max(0, int(round((x - self.LABEL_W) / self.zoom)))
            self.app.set_playhead(frame)
        else:
            track = self._track_at_y(event.y)
            if track:
                self.app.select_track(track)

    def _mouse_move(self, event: tk.Event) -> None:
        if not self.dragging:
            return
        track, key_id = self.dragging
        if self.app.project.track_settings.get(track, {}).get("locked"):
            return
        frame = max(0, int(round((self.canvas.canvasx(event.x) - self.LABEL_W) / self.zoom)))
        try:
            if self.app.project.move_keyframe(track, key_id, frame):
                self.app.set_playhead(frame, redraw_timeline=False)
                self.draw()
        except ValueError:
            return

    def _mouse_up(self, _event: tk.Event) -> None:
        if self.dragging:
            self.dragging = None
            self.app.project_changed("Moved keyframe. Dropping on a key replaces that key's value.")

    def _wheel(self, event: tk.Event) -> None:
        self._zoom(1.12 if event.delta > 0 else 1 / 1.12)

    def _zoom(self, multiplier: float) -> None:
        self.zoom = clamp(self.zoom * multiplier, 1.0, 40.0)
        self.draw()


class EyeCueApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — {APP_VERSION}")
        self.geometry("1500x920")
        self.minsize(1120, 720)
        self._configure_style()
        self.project = Project()
        self.cache = AssetCache()
        self.renderer = EyeRenderer(self.project, self.cache)
        self.undo_manager = UndoManager()
        self.playhead = 0
        self.is_playing = False
        self.last_tick = time.perf_counter()
        self.selected_asset_id: Optional[str] = None
        self.selected_track: Optional[str] = None
        self.selected_key: Optional[Tuple[str, str]] = None
        self.key_clipboard: List[Dict[str, Any]] = []
        self._updating_ui = False
        self.mask_draw_mode = False
        self._autosave_after: Optional[str] = None
        self._build_menu()
        self._build_shell()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind_all("<Control-s>", lambda _event: self.save_project())
        self.bind_all("<Control-o>", lambda _event: self.open_project())
        self.bind_all("<Control-n>", lambda _event: self.new_project_dialog())
        self.bind_all("<Control-z>", lambda _event: self.undo())
        self.bind_all("<Control-y>", lambda _event: self.redo())
        self.bind_all("<space>", self._toggle_playback_shortcut)
        self.bind_all("<Left>", self._step_back_shortcut)
        self.bind_all("<Right>", self._step_forward_shortcut)
        self.after(250, self._playback_tick)
        self.after(60000, self._autosave_tick)
        self.after(250, lambda: self.setup_preview.fit())
        self.refresh_all()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))
        style.configure("Action.TButton", padding=(7, 5), wraplength=104)
        style.configure("DialogTitle.TLabel", font=("TkDefaultFont", 13, "bold"))
        style.configure("Header.TLabel", font=("TkDefaultFont", 11, "bold"))

    def _build_menu(self) -> None:
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="New Project…", accelerator="Ctrl+N", command=self.new_project_dialog)
        file_menu.add_command(label="Open Project…", accelerator="Ctrl+O", command=self.open_project)
        file_menu.add_command(label="Save Project", accelerator="Ctrl+S", command=self.save_project)
        file_menu.add_command(label="Save Project As…", command=lambda: self.save_project(save_as=True))
        file_menu.add_separator()
        file_menu.add_command(label="Import PNG Assets…", command=self.import_assets)
        file_menu.add_command(label="Import Audio / Video Reference…", command=self.import_reference)
        file_menu.add_separator()
        file_menu.add_command(label="Export PNG Sequence…", command=self.export_png_sequence)
        file_menu.add_command(label="Export Layer PNG Sequences…", command=self.export_layer_sequences)
        file_menu.add_command(label="Export JSON Cue Sheet…", command=self.export_json)
        file_menu.add_command(label="Export CSV Cue Sheet…", command=self.export_csv)
        file_menu.add_command(label="Export Alpha Video via FFmpeg…", command=self.export_alpha_video)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.on_close)
        menu.add_cascade(label="File", menu=file_menu)
        edit_menu = tk.Menu(menu, tearoff=False)
        edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit_menu.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit_menu.add_separator()
        edit_menu.add_command(label="Add Marker", command=self.add_marker)
        edit_menu.add_command(label="Add Manual Keyframe", command=self.add_manual_keyframe)
        edit_menu.add_separator()
        edit_menu.add_command(label="Copy Selected Keyframes", accelerator="Ctrl+C (timeline)", command=self.copy_selected_keys)
        edit_menu.add_command(label="Paste Keyframes at Playhead", accelerator="Ctrl+V (timeline)", command=self.paste_keyframes)
        edit_menu.add_command(label="Duplicate Selected Keyframes", command=self.duplicate_selected_keys)
        edit_menu.add_command(label="Delete Selected Keyframes", accelerator="Delete (timeline)", command=self.delete_selected_keys)
        menu.add_cascade(label="Edit", menu=edit_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="About EyeCue", command=lambda: messagebox.showinfo(APP_NAME, "EyeCue is a manual, offline 2D eye-animation rig.\n\nIt preserves imported PNG artwork and creates editable keyframes."))
        menu.add_cascade(label="Help", menu=help_menu)
        self.config(menu=menu)

    def _build_shell(self) -> None:
        toolbar = ttk.Frame(self, padding=(8, 6))
        toolbar.pack(fill="x")
        self.project_label = ttk.Label(toolbar, text="Untitled EyeCue Project", style="Header.TLabel")
        self.project_label.pack(side="left", padx=(0, 16))
        ttk.Button(toolbar, text="New", command=self.new_project_dialog).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Open", command=self.open_project).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Save", command=self.save_project).pack(side="left", padx=2)
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(toolbar, text="◀ Frame", command=lambda: self.set_playhead(self.playhead - 1)).pack(side="left", padx=2)
        self.play_button = ttk.Button(toolbar, text="▶ Play", command=self.toggle_playback)
        self.play_button.pack(side="left", padx=2)
        ttk.Button(toolbar, text="Frame ▶", command=lambda: self.set_playhead(self.playhead + 1)).pack(side="left", padx=2)
        self.loop_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(toolbar, text="Loop", variable=self.loop_var).pack(side="left", padx=(8, 2))
        self.time_label = ttk.Label(toolbar, text="00:00:00:00 / 0")
        self.time_label.pack(side="right")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.setup_tab = ttk.Frame(self.notebook)
        self.animate_tab = ttk.Frame(self.notebook)
        self.export_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.setup_tab, text="1. Asset Setup")
        self.notebook.add(self.animate_tab, text="2. Animate")
        self.notebook.add(self.export_tab, text="3. Export")
        self._build_setup_tab()
        self._build_animate_tab()
        self._build_export_tab()
        self.status = ttk.Label(self, text="Ready — import transparent PNG eye assets, then rig and animate them.", anchor="w", padding=(8, 4))
        self.status.pack(fill="x", side="bottom")

    # ---------- Setup UI ----------
    def _build_setup_tab(self) -> None:
        pane = ttk.PanedWindow(self.setup_tab, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(pane, padding=6)
        center = ttk.Frame(pane, padding=6)
        right = ttk.Frame(pane, padding=6)
        pane.add(left, weight=1)
        pane.add(center, weight=4)
        pane.add(right, weight=1)

        ttk.Label(left, text="Imported eye assets", style="Header.TLabel").pack(anchor="w")
        self.asset_tree = ttk.Treeview(left, columns=("role", "visible"), show="headings", height=18, selectmode="browse")
        self.asset_tree.heading("role", text="Role")
        self.asset_tree.heading("visible", text="Visible")
        self.asset_tree.column("role", width=145)
        self.asset_tree.column("visible", width=50, anchor="center")
        self.asset_tree.pack(fill="both", expand=True, pady=(5, 5))
        self.asset_tree.bind("<<TreeviewSelect>>", self._on_asset_selected)
        asset_buttons = ttk.Frame(left)
        asset_buttons.pack(fill="x")
        ttk.Button(asset_buttons, text="Import PNG…", command=self.import_assets).pack(side="left", padx=(0, 4))
        ttk.Button(asset_buttons, text="Remove", command=self.remove_asset).pack(side="left")

        preview_holder = ttk.Frame(center)
        preview_holder.pack(fill="both", expand=True)
        preview_tools = ttk.Frame(preview_holder)
        preview_tools.pack(fill="x", pady=(0, 4))
        ttk.Label(preview_tools, text="Rig preview", style="Header.TLabel").pack(side="left")
        ttk.Button(preview_tools, text="Fit", command=lambda: self.setup_preview.fit()).pack(side="right", padx=2)
        self.setup_preview = PreviewCanvas(preview_holder, self)
        self.setup_preview.pack(fill="both", expand=True)
        guide_bar = ttk.Frame(preview_holder)
        guide_bar.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(guide_bar, text="Checkerboard", variable=self.setup_preview.checker, command=self.setup_preview.refresh).pack(side="left")
        ttk.Checkbutton(guide_bar, text="Eye masks", variable=self.setup_preview.show_masks, command=self.setup_preview.refresh).pack(side="left", padx=8)
        ttk.Checkbutton(guide_bar, text="Movement boundaries", variable=self.setup_preview.show_bounds, command=self.setup_preview.refresh).pack(side="left")
        ttk.Checkbutton(guide_bar, text="Anchors", variable=self.setup_preview.show_anchors, command=self.setup_preview.refresh).pack(side="left", padx=8)

        ttk.Label(right, text="Selected layer", style="Header.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.asset_fields: Dict[str, tk.StringVar] = {key: tk.StringVar(value="") for key in ("role", "x", "y", "anchor_x", "anchor_y", "z", "opacity")}
        labels = [("Role", "role"), ("X", "x"), ("Y", "y"), ("Anchor X", "anchor_x"), ("Anchor Y", "anchor_y"), ("Layer order", "z"), ("Opacity", "opacity")]
        for row, (label, key) in enumerate(labels, start=1):
            ttk.Label(right, text=label).grid(row=row, column=0, sticky="w", pady=3)
            if key == "role":
                widget = ttk.Combobox(right, textvariable=self.asset_fields[key], values=ASSET_ROLES, width=22, state="readonly")
            else:
                widget = ttk.Entry(right, textvariable=self.asset_fields[key], width=14)
            widget.grid(row=row, column=1, sticky="ew", pady=3)
        self.asset_visible = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="Layer visible", variable=self.asset_visible).grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 4))
        ttk.Button(right, text="Apply layer settings", style="Accent.TButton", command=self.apply_asset_settings).grid(row=9, column=0, columnspan=2, sticky="ew", pady=(2, 12))
        ttk.Separator(right, orient="horizontal").grid(row=10, column=0, columnspan=2, sticky="ew", pady=6)
        ttk.Label(right, text="Eye safe movement areas", style="Header.TLabel").grid(row=11, column=0, columnspan=2, sticky="w")
        self.mask_side = tk.StringVar(value="left")
        ttk.Combobox(right, textvariable=self.mask_side, values=["left", "right"], state="readonly", width=9).grid(row=12, column=0, sticky="w", pady=4)
        ttk.Button(right, text="Load", command=self.load_mask_fields).grid(row=12, column=1, sticky="e")
        self.mask_fields = {key: tk.StringVar() for key in ("x", "y", "width", "height", "range_x", "range_y")}
        for row, key in enumerate(("x", "y", "width", "height", "range_x", "range_y"), start=13):
            ttk.Label(right, text=key.replace("_", " ").title()).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Entry(right, textvariable=self.mask_fields[key], width=14).grid(row=row, column=1, sticky="ew", pady=2)
        self.default_link = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="Link eyes by default", variable=self.default_link).grid(row=19, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Button(right, text="Apply safe area", command=self.apply_mask_settings).grid(row=20, column=0, columnspan=2, sticky="ew")
        self.mask_draw_button = ttk.Button(right, text="Draw ellipse mask in preview", command=self.toggle_mask_draw)
        self.mask_draw_button.grid(row=21, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        ttk.Label(right, text="Tip: use transparent PNGs in their original art style. EyeCue only moves, masks, composites, and keys those files.", wraplength=220, foreground="#5f6874").grid(row=22, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        right.columnconfigure(1, weight=1)
        self.load_mask_fields()

    # ---------- Animate UI ----------
    def _build_animate_tab(self) -> None:
        outer = ttk.PanedWindow(self.animate_tab, orient="vertical")
        outer.pack(fill="both", expand=True, padx=8, pady=8)
        top = ttk.PanedWindow(outer, orient="horizontal")
        bottom = ttk.Frame(outer, padding=(0, 6, 0, 0))
        outer.add(top, weight=5)
        outer.add(bottom, weight=2)
        action_panel = ttk.Frame(top, padding=6)
        preview_panel = ttk.Frame(top, padding=6)
        inspector = ttk.Frame(top, padding=6)
        top.add(action_panel, weight=2)
        top.add(preview_panel, weight=5)
        top.add(inspector, weight=2)
        self._build_action_panel(action_panel)
        self._build_animation_preview(preview_panel)
        self._build_inspector(inspector)
        self._build_timeline(bottom)

    def _build_action_panel(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text="Manual eye actions", style="Header.TLabel").pack(anchor="w")
        ttk.Label(parent, text="Every action opens timing controls, then writes editable keyframes.", wraplength=285, foreground="#626b75").pack(anchor="w", pady=(2, 7))
        tabs = ttk.Notebook(parent)
        tabs.pack(fill="both", expand=True)
        gaze = ttk.Frame(tabs, padding=5)
        blink = ttk.Frame(tabs, padding=5)
        expression = ttk.Frame(tabs, padding=5)
        tabs.add(gaze, text="Gaze")
        tabs.add(blink, text="Blink")
        tabs.add(expression, text="Expression")
        self._add_action_grid(gaze, list(GAZE_PRESETS), "Gaze")
        self._add_action_grid(blink, list(BLINK_PRESETS), "Blink")
        self._add_action_grid(expression, list(EXPRESSION_PRESETS), "Expression")
        buttons = ttk.Frame(parent)
        buttons.pack(fill="x", pady=(7, 0))
        ttk.Button(buttons, text="Reset to Neutral", command=lambda: self.open_action_dialog("Expression", "Neutral")).pack(side="left")
        ttk.Button(buttons, text="Use Saved Preset", command=self.apply_saved_preset).pack(side="right")
        ttk.Button(buttons, text="Save Last Action", command=self.save_last_action_preset).pack(side="right", padx=(0, 4))
        ttk.Button(buttons, text="Save Pose Snapshot", command=self.save_current_preset).pack(side="right", padx=(0, 4))

    def _add_action_grid(self, frame: ttk.Frame, names: List[str], category: str) -> None:
        for index, name in enumerate(names):
            button = ttk.Button(frame, text=name, style="Action.TButton", command=lambda value=name, group=category: self.open_action_dialog(group, value))
            button.grid(row=index // 3, column=index % 3, sticky="nsew", padx=3, pady=3)
        for col in range(3):
            frame.columnconfigure(col, weight=1)

    def _build_animation_preview(self, parent: ttk.Frame) -> None:
        bar = ttk.Frame(parent)
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, text="Frame-accurate preview", style="Header.TLabel").pack(side="left")
        ttk.Button(bar, text="Fit", command=lambda: self.animate_preview.fit()).pack(side="right")
        self.animate_preview = PreviewCanvas(parent, self)
        self.animate_preview.pack(fill="both", expand=True)
        tools = ttk.Frame(parent)
        tools.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(tools, text="Checkerboard", variable=self.animate_preview.checker, command=self.animate_preview.refresh).pack(side="left")
        ttk.Checkbutton(tools, text="Masks", variable=self.animate_preview.show_masks, command=self.animate_preview.refresh).pack(side="left", padx=6)
        ttk.Checkbutton(tools, text="Bounds", variable=self.animate_preview.show_bounds, command=self.animate_preview.refresh).pack(side="left")
        ttk.Checkbutton(tools, text="Anchors", variable=self.animate_preview.show_anchors, command=self.animate_preview.refresh).pack(side="left", padx=6)
        ttk.Checkbutton(tools, text="Onion skin", variable=self.animate_preview.onion, command=self.animate_preview.refresh).pack(side="left")
        ttk.Label(tools, text="  Preview FPS:").pack(side="left", padx=(14, 3))
        self.preview_fps = tk.StringVar(value=str(self.project.fps))
        ttk.Combobox(tools, textvariable=self.preview_fps, values=[str(item) for item in FPS_OPTIONS], width=4, state="readonly").pack(side="left")

    def _build_inspector(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text="Keyframe inspector", style="Header.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.inspector_info = ttk.Label(parent, text="Select a keyframe in the timeline.", wraplength=245, foreground="#626b75")
        self.inspector_info.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 8))
        self.key_frame_var = tk.StringVar()
        self.key_value_var = tk.StringVar()
        self.key_ease_var = tk.StringVar(value="Linear")
        for row, (label, variable) in enumerate((("Frame", self.key_frame_var), ("Value", self.key_value_var)), start=2):
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Entry(parent, textvariable=variable, width=15).grid(row=row, column=1, sticky="ew", pady=3)
        ttk.Label(parent, text="Outgoing ease").grid(row=4, column=0, sticky="w", pady=3)
        ttk.Combobox(parent, textvariable=self.key_ease_var, values=["Linear", "Ease In", "Ease Out", "Ease In/Out", "Step"], state="readonly", width=14).grid(row=4, column=1, sticky="ew", pady=3)
        ttk.Button(parent, text="Apply keyframe edit", style="Accent.TButton", command=self.apply_key_edit).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        ttk.Button(parent, text="Delete selected key", command=self.delete_selected_key).grid(row=6, column=0, columnspan=2, sticky="ew", pady=2)
        ttk.Separator(parent, orient="horizontal").grid(row=7, column=0, columnspan=2, sticky="ew", pady=10)
        ttk.Label(parent, text="Track controls", style="Header.TLabel").grid(row=8, column=0, columnspan=2, sticky="w")
        self.track_list = tk.Listbox(parent, height=12, exportselection=False)
        self.track_list.grid(row=9, column=0, columnspan=2, sticky="nsew", pady=(4, 5))
        self.track_list.bind("<<ListboxSelect>>", self._on_track_selected)
        track_btns = ttk.Frame(parent)
        track_btns.grid(row=10, column=0, columnspan=2, sticky="ew")
        ttk.Button(track_btns, text="Lock / Unlock", command=self.toggle_track_lock).pack(side="left", padx=(0, 4))
        ttk.Button(track_btns, text="Hide / Show", command=self.toggle_track_visible).pack(side="left")
        ttk.Button(parent, text="Rename selected track", command=self.rename_track).grid(row=11, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(9, weight=1)

    def _build_timeline(self, parent: ttk.Frame) -> None:
        timeline_bar = ttk.Frame(parent)
        timeline_bar.pack(fill="x")
        ttk.Label(timeline_bar, text="Timeline", style="Header.TLabel").pack(side="left")
        ttk.Button(timeline_bar, text="− Zoom", command=lambda: self.timeline._zoom(1 / 1.2)).pack(side="right", padx=2)
        ttk.Button(timeline_bar, text="+ Zoom", command=lambda: self.timeline._zoom(1.2)).pack(side="right", padx=2)
        ttk.Button(timeline_bar, text="Delete", command=self.delete_selected_keys).pack(side="right", padx=2)
        ttk.Button(timeline_bar, text="Paste", command=self.paste_keyframes).pack(side="right", padx=2)
        ttk.Button(timeline_bar, text="Copy", command=self.copy_selected_keys).pack(side="right", padx=2)
        ttk.Button(timeline_bar, text="Add Marker", command=self.add_marker).pack(side="right", padx=8)
        ttk.Button(timeline_bar, text="Add Key", command=self.add_manual_keyframe).pack(side="right", padx=2)
        self.timeline = TimelineView(parent, self)
        self.timeline.pack(fill="both", expand=True)

    # ---------- Export UI ----------
    def _build_export_tab(self) -> None:
        holder = ttk.Frame(self.export_tab, padding=20)
        holder.pack(fill="both", expand=True)
        ttk.Label(holder, text="Export transparent animation", style="Header.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(holder, text="EyeCue renders the original PNG artwork with its alpha channel. JSON and CSV provide frame-accurate cue data for custom tools.", wraplength=760).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))
        self.export_summary = ttk.Label(holder, text="", justify="left")
        self.export_summary.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 14))
        actions = [
            ("Transparent PNG sequence", self.export_png_sequence, "One RGBA PNG per frame."),
            ("Separate layer sequences", self.export_layer_sequences, "Optional RGBA PNG sequence for every imported layer."),
            ("JSON cue sheet", self.export_json, "Normalized per-frame animation values."),
            ("CSV cue sheet", self.export_csv, "Spreadsheet-friendly per-frame values."),
            ("Alpha WebM / ProRes 4444", self.export_alpha_video, "Uses local FFmpeg when available."),
            ("Save project file", self.save_project, "Linked asset paths, rig data, keyframes, markers and presets."),
        ]
        for row, (label, command, note) in enumerate(actions, start=3):
            ttk.Button(holder, text=label, command=command, style="Accent.TButton" if row in (3, 5) else "TButton").grid(row=row, column=0, sticky="ew", padx=(0, 12), pady=5)
            ttk.Label(holder, text=note).grid(row=row, column=1, sticky="w", pady=5)
        ttk.Separator(holder, orient="horizontal").grid(row=10, column=0, columnspan=2, sticky="ew", pady=16)
        ttk.Label(holder, text="Offline promise", style="Header.TLabel").grid(row=11, column=0, columnspan=2, sticky="w")
        ttk.Label(holder, text="No account, plug-in, cloud rendering, face replacement, or AI talking-head generation is required. The application never redraws or changes your character art.", wraplength=760).grid(row=12, column=0, columnspan=2, sticky="w", pady=4)
        holder.columnconfigure(0, weight=0)
        holder.columnconfigure(1, weight=1)

    # ---------- Project / UI refresh ----------
    def project_changed(self, message: str = "Project updated") -> None:
        self.project.dirty = True
        self.status.configure(text=message)
        self.refresh_all()

    def refresh_all(self) -> None:
        self.renderer = EyeRenderer(self.project, self.cache)
        title_marker = " *" if self.project.dirty else ""
        self.title(f"{APP_NAME} — {self.project.name}{title_marker}")
        self.project_label.configure(text=f"{self.project.name}  •  {self.project.width}×{self.project.height} @ {self.project.fps} FPS")
        self.time_label.configure(text=f"{self.project.timecode(self.playhead)}  •  frame {self.playhead}/{self.project.duration_frames}")
        if hasattr(self, "asset_tree"):
            self.refresh_asset_tree()
            self.refresh_track_list()
        if hasattr(self, "setup_preview"):
            self.setup_preview.refresh()
            self.animate_preview.refresh()
        if hasattr(self, "timeline"):
            self.timeline.draw()
        if hasattr(self, "export_summary"):
            assets = len(self.project.assets)
            duration = self.project.frame_to_seconds(self.project.duration_frames)
            self.export_summary.configure(text=f"Project: {self.project.name}\nCanvas: {self.project.width} × {self.project.height} px  •  {self.project.fps} FPS\nTimeline: {self.project.duration_frames} frames  •  {duration:.2f} sec\nImported assets: {assets}  •  Linked assets are not duplicated in the project file.")

    def set_playhead(self, frame: int, redraw_timeline: bool = True) -> None:
        self.playhead = max(0, min(int(frame), self.project.duration_frames))
        self.time_label.configure(text=f"{self.project.timecode(self.playhead)}  •  frame {self.playhead}/{self.project.duration_frames}")
        self.setup_preview.refresh()
        self.animate_preview.refresh()
        if redraw_timeline and hasattr(self, "timeline"):
            self.timeline.draw()

    def _timeline_focus(self) -> bool:
        focus = self.focus_get()
        return bool(hasattr(self, "timeline") and focus is self.timeline.canvas)

    def _toggle_playback_shortcut(self, _event: tk.Event) -> Optional[str]:
        if isinstance(self.focus_get(), (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
            return None
        self.toggle_playback()
        return "break"

    def _step_back_shortcut(self, _event: tk.Event) -> Optional[str]:
        if self._timeline_focus():
            self.set_playhead(self.playhead - 1)
            return "break"
        return None

    def _step_forward_shortcut(self, _event: tk.Event) -> Optional[str]:
        if self._timeline_focus():
            self.set_playhead(self.playhead + 1)
            return "break"
        return None

    def push_undo(self, label: str) -> None:
        self.undo_manager.capture(self.project, label)

    def undo(self) -> None:
        result = self.undo_manager.undo(self.project)
        if result is None:
            self.status.configure(text="Nothing to undo.")
            return
        self.project, label = result
        self.cache.clear()
        self.playhead = min(self.playhead, self.project.duration_frames)
        self.status.configure(text=f"Undid: {label}")
        self.refresh_all()

    def redo(self) -> None:
        result = self.undo_manager.redo(self.project)
        if result is None:
            self.status.configure(text="Nothing to redo.")
            return
        self.project, label = result
        self.cache.clear()
        self.playhead = min(self.playhead, self.project.duration_frames)
        self.status.configure(text=f"Redid: {label}")
        self.refresh_all()

    def new_project_dialog(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title(f"{APP_NAME} — New Project")
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)
        name = tk.StringVar(value="Untitled EyeCue Project")
        preset = tk.StringVar(value="HD 1080p (1920 × 1080)")
        width = tk.StringVar(value="1920")
        height = tk.StringVar(value="1080")
        fps = tk.StringVar(value="24")
        for row, (label, variable) in enumerate((("Project name", name), ("Canvas preset", preset), ("Width", width), ("Height", height), ("Frame rate", fps))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
            if label == "Canvas preset":
                widget = ttk.Combobox(frame, textvariable=variable, values=list(CANVAS_PRESETS), state="readonly", width=27)
                widget.bind("<<ComboboxSelected>>", lambda _event: update_preset())
            elif label == "Frame rate":
                widget = ttk.Combobox(frame, textvariable=variable, values=[str(item) for item in FPS_OPTIONS], state="readonly", width=12)
            else:
                widget = ttk.Entry(frame, textvariable=variable, width=30)
            widget.grid(row=row, column=1, sticky="ew", pady=4)
        def update_preset() -> None:
            w, h = CANVAS_PRESETS[preset.get()]
            width.set(str(w)); height.set(str(h))
        def create() -> None:
            try:
                if self.project.dirty and not messagebox.askyesno(APP_NAME, "Start a new project without saving current changes?", parent=dialog):
                    return
                self.project = Project(name.get().strip() or "Untitled EyeCue Project", int(width.get()), int(height.get()), int(fps.get()))
                self.cache.clear(); self.playhead = 0; self.undo_manager = UndoManager(); self.selected_asset_id = None
                self.load_mask_fields()
                self.status.configure(text="New project created. Import transparent PNG eye assets to begin.")
                self.refresh_all(); dialog.destroy()
            except Exception as exc:
                messagebox.showerror("Could not create project", str(exc), parent=dialog)
        buttons = ttk.Frame(frame); buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Create project", style="Accent.TButton", command=create).pack(side="right")
        frame.columnconfigure(1, weight=1)
        dialog.bind("<Return>", lambda _event: create())

    def open_project(self) -> None:
        path = filedialog.askopenfilename(title="Open EyeCue Project", filetypes=[("EyeCue project", "*.eyecue.json *.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            self.project = Project.from_dict(data, norm_path(path))
            self.cache.clear()
            self.playhead = 0
            self.undo_manager = UndoManager()
            self.load_mask_fields()
            missing = [asset.path for asset in self.project.assets.values() if asset.path and not os.path.exists(asset.path)]
            self.status.configure(text=f"Opened {Path(path).name}." + (f" {len(missing)} linked asset(s) are missing." if missing else ""))
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("Could not open project", f"{exc}")

    def save_project(self, save_as: bool = False) -> None:
        path = self.project.project_path
        if save_as or not path:
            initial = f"{self.project.name.replace(' ', '_') or 'eyecue_project'}.eyecue.json"
            path = filedialog.asksaveasfilename(title="Save EyeCue Project", defaultextension=".eyecue.json", initialfile=initial, filetypes=[("EyeCue Project", "*.eyecue.json"), ("JSON", "*.json")])
        if not path:
            return
        try:
            self.project.project_path = norm_path(path)
            temp_path = self.project.project_path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(self.project.to_dict(), handle, indent=2)
            os.replace(temp_path, self.project.project_path)
            self.project.dirty = False
            auto_path = self.project.project_path + ".autosave"
            if os.path.exists(auto_path):
                try: os.remove(auto_path)
                except OSError: pass
            self.status.configure(text=f"Saved project: {Path(path).name}")
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("Could not save project", str(exc))

    def _autosave_tick(self) -> None:
        try:
            if self.project.dirty:
                if self.project.project_path:
                    auto_path = self.project.project_path + ".autosave"
                else:
                    home = Path.home() / ".eyecue_recovery"
                    home.mkdir(exist_ok=True)
                    auto_path = str(home / "unsaved_project.autosave.eyecue.json")
                with open(auto_path, "w", encoding="utf-8") as handle:
                    json.dump(self.project.to_dict(), handle, indent=2)
                self.status.configure(text=f"Autosaved crash-recovery copy at {time.strftime('%H:%M:%S')}")
        except Exception:
            pass
        self.after(60000, self._autosave_tick)

    def on_close(self) -> None:
        if self.project.dirty:
            choice = messagebox.askyesnocancel(APP_NAME, "Save changes before closing?")
            if choice is None:
                return
            if choice:
                self.save_project()
                if self.project.dirty:
                    return
        self.destroy()

    # ---------- Asset import / setup ----------
    def import_assets(self) -> None:
        paths = filedialog.askopenfilenames(title="Import transparent PNG eye assets", filetypes=[("PNG images", "*.png"), ("All supported images", "*.png *.webp"), ("All files", "*.*")])
        if not paths:
            return
        self.undo_manager.capture(self.project, "Import assets")
        imported = 0
        role_default = "Other overlay"
        for path in paths:
            try:
                with Image.open(path) as image:
                    width, height = image.size
                role = self._choose_asset_role(Path(path).name, role_default)
                if role is None:
                    continue
                z = len(self.project.assets)
                x = (self.project.width - width) / 2
                y = (self.project.height - height) / 2
                asset = Asset(asset_id=uuid.uuid4().hex[:12], role=role, path=norm_path(path), x=x, y=y, z=z, width=width, height=height)
                self.project.assets[asset.asset_id] = asset
                role_default = role
                imported += 1
            except Exception as exc:
                messagebox.showwarning("Asset skipped", f"Could not import {Path(path).name}:\n{exc}")
        if imported:
            self.project_changed(f"Imported {imported} PNG asset(s). Select each layer to position anchors and configure eye safe areas.")
            self.notebook.select(self.setup_tab)

    def _choose_asset_role(self, filename: str, default: str) -> Optional[str]:
        dialog = tk.Toplevel(self)
        dialog.title("Classify imported asset")
        dialog.transient(self)
        dialog.grab_set()
        chosen = tk.StringVar(value=default)
        result: Dict[str, Optional[str]] = {"value": None}
        body = ttk.Frame(dialog, padding=12); body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Assign a role to: {filename}", style="Header.TLabel").pack(anchor="w")
        ttk.Label(body, text="The role tells EyeCue which editable controls can transform this PNG. The PNG pixels themselves are never redrawn.", wraplength=350).pack(anchor="w", pady=(4, 10))
        ttk.Combobox(body, values=ASSET_ROLES, textvariable=chosen, state="readonly", width=34).pack(fill="x")
        buttons = ttk.Frame(body); buttons.pack(fill="x", pady=(12, 0))
        def accept() -> None:
            result["value"] = chosen.get(); dialog.destroy()
        ttk.Button(buttons, text="Skip", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Use role", style="Accent.TButton", command=accept).pack(side="right", padx=(0, 8))
        dialog.wait_window()
        return result["value"]

    def refresh_asset_tree(self) -> None:
        if not hasattr(self, "asset_tree"):
            return
        selected = self.selected_asset_id
        self.asset_tree.delete(*self.asset_tree.get_children())
        for asset in sorted(self.project.assets.values(), key=lambda item: (item.z, item.asset_id)):
            item = self.asset_tree.insert("", "end", iid=asset.asset_id, values=(asset.role, "✓" if asset.visible else "—"), text=Path(asset.path).name)
            if asset.asset_id == selected:
                self.asset_tree.selection_set(item)

    def _on_asset_selected(self, _event: tk.Event) -> None:
        selection = self.asset_tree.selection()
        if not selection:
            return
        self.selected_asset_id = selection[0]
        asset = self.project.assets.get(self.selected_asset_id)
        if not asset:
            return
        self.asset_fields["role"].set(asset.role)
        self.asset_fields["x"].set(f"{asset.x:.2f}")
        self.asset_fields["y"].set(f"{asset.y:.2f}")
        self.asset_fields["anchor_x"].set(f"{asset.anchor_x:.3f}")
        self.asset_fields["anchor_y"].set(f"{asset.anchor_y:.3f}")
        self.asset_fields["z"].set(str(asset.z))
        self.asset_fields["opacity"].set(f"{asset.opacity:.3f}")
        self.asset_visible.set(asset.visible)

    def apply_asset_settings(self) -> None:
        asset = self.project.assets.get(self.selected_asset_id or "")
        if not asset:
            messagebox.showinfo(APP_NAME, "Select an imported layer first.")
            return
        self.undo_manager.capture(self.project, "Edit asset setup")
        try:
            asset.role = self.asset_fields["role"].get() or asset.role
            asset.x = safe_float(self.asset_fields["x"].get(), asset.x)
            asset.y = safe_float(self.asset_fields["y"].get(), asset.y)
            asset.anchor_x = clamp(safe_float(self.asset_fields["anchor_x"].get(), asset.anchor_x), 0.0, 1.0)
            asset.anchor_y = clamp(safe_float(self.asset_fields["anchor_y"].get(), asset.anchor_y), 0.0, 1.0)
            asset.z = int(safe_float(self.asset_fields["z"].get(), asset.z))
            asset.opacity = clamp(safe_float(self.asset_fields["opacity"].get(), asset.opacity), 0.0, 1.0)
            asset.visible = bool(self.asset_visible.get())
            self.project_changed(f"Updated {asset.role} setup.")
        except Exception as exc:
            messagebox.showerror("Could not apply layer settings", str(exc))

    def remove_asset(self) -> None:
        asset = self.project.assets.get(self.selected_asset_id or "")
        if not asset:
            return
        if not messagebox.askyesno(APP_NAME, f"Remove linked asset '{Path(asset.path).name}' from this project?\nThe source PNG file will not be deleted."):
            return
        self.undo_manager.capture(self.project, "Remove asset")
        self.project.assets.pop(asset.asset_id, None)
        self.selected_asset_id = None
        self.project_changed("Removed asset link from project.")

    def load_mask_fields(self) -> None:
        if not hasattr(self, "mask_fields"):
            return
        side = self.mask_side.get() if hasattr(self, "mask_side") else "left"
        config = self.project.eye_config.get(side, {})
        mask = config.get("mask", [0, 0, 200, 120])
        for key, value in zip(("x", "y", "width", "height"), mask):
            self.mask_fields[key].set(str(value))
        self.mask_fields["range_x"].set(str(config.get("range_x", 50)))
        self.mask_fields["range_y"].set(str(config.get("range_y", 25)))
        if hasattr(self, "default_link"):
            self.default_link.set(bool(config.get("linked", True)))

    def apply_mask_settings(self) -> None:
        side = self.mask_side.get()
        self.undo_manager.capture(self.project, "Adjust eye safe area")
        try:
            x = safe_float(self.mask_fields["x"].get())
            y = safe_float(self.mask_fields["y"].get())
            width = max(1, safe_float(self.mask_fields["width"].get()))
            height = max(1, safe_float(self.mask_fields["height"].get()))
            self.project.eye_config[side] = {
                "mask": [x, y, width, height],
                "range_x": max(0, safe_float(self.mask_fields["range_x"].get())),
                "range_y": max(0, safe_float(self.mask_fields["range_y"].get())),
                "linked": bool(self.default_link.get()),
            }
            self.project_changed(f"Applied {side} eye mask and safe pupil movement range.")
        except Exception as exc:
            messagebox.showerror("Could not apply mask", str(exc))

    def toggle_mask_draw(self) -> None:
        self.mask_draw_mode = not self.mask_draw_mode
        self.mask_draw_button.configure(text="Finish drawing mask" if self.mask_draw_mode else "Draw ellipse mask in preview")
        self.status.configure(text=("Drag an ellipse over the selected eye in the setup preview. It becomes the pupil-safe mask." if self.mask_draw_mode else "Mask drawing mode off."))

    def apply_drawn_mask(self, mask: List[float]) -> None:
        side = self.mask_side.get()
        self.undo_manager.capture(self.project, "Draw eye safe area")
        config = self.project.eye_config.setdefault(side, {})
        config["mask"] = [round(item, 2) for item in mask]
        config.setdefault("range_x", max(0.0, mask[2] * 0.23))
        config.setdefault("range_y", max(0.0, mask[3] * 0.20))
        config["linked"] = bool(self.default_link.get())
        self.load_mask_fields()
        self.project_changed(f"Drew {side} eye mask. Pupil and iris alpha are clipped inside this safe area.")

    def import_reference(self) -> None:
        path = filedialog.askopenfilename(title="Import optional audio or video reference", filetypes=[("Reference media", "*.wav *.mp3 *.m4a *.mp4 *.mov *.webm"), ("All files", "*.*")])
        if not path:
            return
        ext = Path(path).suffix.lower()
        if ext in {".wav", ".mp3", ".m4a", ".aac", ".ogg"}:
            self.project.audio_reference = norm_path(path)
            message = "Audio reference linked. It can be used for manual beat markers; gaze is never inferred automatically."
        else:
            self.project.video_reference = norm_path(path)
            message = "Video reference linked. It remains a visual timing reference only."
        self.project_changed(message)

    # ---------- Action generation ----------
    def open_action_dialog(self, category: str, action_name: str, defaults_override: Optional[Dict[str, Any]] = None) -> None:
        defaults: Dict[str, Any] = {}
        if category == "Blink":
            defaults.update(BLINK_PRESETS.get(action_name, {}))
        if category == "Gaze" and action_name in ("Eye Dart Left", "Eye Dart Right"):
            defaults["duration"] = 0.16
        if category == "Gaze" and action_name == "Random Small Glance":
            defaults["duration"] = 0.38
        if defaults_override:
            defaults.update(copy.deepcopy(defaults_override))
        # Presets are normally placed at the current scene position, not their old time.
        defaults["start_at_playhead"] = True
        TimingDialog(self, f"{category}: {action_name}", self.project, self.playhead, category, action_name, defaults, lambda config: self.commit_action(category, action_name, config))

    def _selected_eye_sides(self, eyes: str) -> List[str]:
        return ["left", "right"] if eyes == "both" else [eyes]

    def _apply_segment(self, track: str, start: int, in_frames: int, hold_frames: int, out_frames: int, target: float, returning: bool, ease_in: str, ease_out: str, source: str) -> int:
        project = self.project
        current = project.evaluate(track, start)
        target_frame = start + in_frames
        project.add_keyframe(track, start, current, ease_in, source)
        project.add_keyframe(track, target_frame, target, ease_in, source)
        hold_end = target_frame + hold_frames
        project.add_keyframe(track, hold_end, target, ease_out, source)
        end = hold_end + out_frames
        if returning:
            project.add_keyframe(track, end, current, ease_out, source)
        elif out_frames > 0:
            project.add_keyframe(track, end, target, ease_out, source)
        return end

    def commit_action(self, category: str, action_name: str, config: Dict[str, Any]) -> None:
        self.undo_manager.capture(self.project, f"{category}: {action_name}")
        start = self.project.seconds_to_frame(config["start"])
        in_frames = self.project.seconds_to_frame(config["transition_in"])
        hold_frames = self.project.seconds_to_frame(config["hold"])
        out_frames = self.project.seconds_to_frame(config["transition_out"])
        in_frames = max(0, in_frames); hold_frames = max(0, hold_frames); out_frames = max(0, out_frames)
        if in_frames + hold_frames + out_frames < 1:
            hold_frames = 1
        repeat = config["repeat"]
        source = f"{category}: {action_name}"
        original_start = start
        for iteration in range(repeat):
            end = self._commit_single_action(category, action_name, start, in_frames, hold_frames, out_frames, config, source)
            if config["loop"]:
                start = end
            else:
                start = end + 1
        self.project.last_action_recipe = {
            "category": category,
            "action_name": action_name,
            "config": copy.deepcopy(config),
            "saved_from_fps": self.project.fps,
        }
        self.set_playhead(original_start)
        self.project_changed(f"Created editable keyframes for {action_name}. Drag keys in the timeline or edit values in the inspector.")

    def _commit_single_action(self, category: str, action_name: str, start: int, in_frames: int, hold_frames: int, out_frames: int, config: Dict[str, Any], source: str) -> int:
        eyes = config["eyes"]
        sides = self._selected_eye_sides(eyes)
        total_end = start + in_frames + hold_frames + out_frames
        affected: List[str] = []
        if category == "Gaze":
            affected = [f"{side.title()} pupil {axis}" for side in sides for axis in ("X", "Y")]
        elif category == "Blink":
            affected = [f"{side.title()} upper lid" for side in sides] + [f"{side.title()} lower lid" for side in sides]
            if eyes == "both": affected.append("Blink")
        else:
            affected = [f"{side.title()} pupil {axis}" for side in sides for axis in ("X", "Y", "scale")] + [f"{side.title()} upper lid" for side in sides] + [f"{side.title()} lower lid" for side in sides] + [f"{side.title()} brow {axis}" for side in sides for axis in ("X", "Y", "rotation")] + ["Eye highlights", "Tears", "Expression preset"]
        if config["blend"].startswith("Replace"):
            self.project.remove_range(affected, start, total_end)

        if category == "Gaze":
            gx, gy = GAZE_PRESETS[action_name]
            if action_name == "Random Small Glance":
                gx, gy = random.uniform(-0.45, 0.45), random.uniform(-0.25, 0.25)
            intensity = config["intensity"]
            for index, side in enumerate(sides):
                # A small user-editable asymmetry makes linked gaze feel less mechanical.
                asymmetry = 0.025 * index if len(sides) == 2 else 0.0
                self._apply_segment(f"{side.title()} pupil X", start, in_frames, hold_frames, out_frames, clamp(gx * intensity + asymmetry, -1.0, 1.0), config["return"], config["ease_in"], config["ease_out"], source)
                self._apply_segment(f"{side.title()} pupil Y", start, in_frames, hold_frames, out_frames, clamp(gy * intensity, -1.0, 1.0), config["return"], config["ease_in"], config["ease_out"], source)
        elif category == "Blink":
            data = BLINK_PRESETS.get(action_name, {})
            strength = clamp(safe_float(data.get("strength", 1.0)) * config["intensity"], 0.0, 1.0)
            if data.get("eyes"):
                sides = [data["eyes"]]
            if data.get("open_only"):
                for side in sides:
                    self._apply_segment(f"{side.title()} upper lid", start, in_frames, hold_frames, out_frames, 0.0, False, config["ease_in"], config["ease_out"], source)
                    self._apply_segment(f"{side.title()} lower lid", start, in_frames, hold_frames, out_frames, 0.0, False, config["ease_in"], config["ease_out"], source)
                self.project.actions.append(ActionEvent(action_name, category, start, total_end, eyes, config["intensity"], False))
                self.project.ensure_duration(total_end)
                return total_end
            if data.get("close_only"):
                for side in sides:
                    self._apply_segment(f"{side.title()} upper lid", start, in_frames, hold_frames, out_frames, strength, False, config["ease_in"], config["ease_out"], source)
                    self._apply_segment(f"{side.title()} lower lid", start, in_frames, hold_frames, out_frames, strength, False, config["ease_in"], config["ease_out"], source)
                self.project.actions.append(ActionEvent(action_name, category, start, total_end, eyes, config["intensity"], False))
                self.project.ensure_duration(total_end)
                return total_end
            # Natural Open → partly closed → closed → partly closed → open sequence.
            def blink_one(offset_start: int, duration: int) -> int:
                close = max(1, int(duration * 0.36))
                shut = max(0, int(duration * 0.18))
                open_ = max(1, duration - close - shut)
                end_here = offset_start + close + shut + open_
                for side in sides:
                    for suffix in ("upper lid", "lower lid"):
                        track = f"{side.title()} {suffix}"
                        current = self.project.evaluate(track, offset_start)
                        self.project.add_keyframe(track, offset_start, current, config["ease_in"], source)
                        self.project.add_keyframe(track, offset_start + max(1, close // 2), current + (strength - current) * 0.48, config["ease_in"], source)
                        self.project.add_keyframe(track, offset_start + close, strength, config["ease_in"], source)
                        self.project.add_keyframe(track, offset_start + close + shut, strength, config["ease_out"], source)
                        self.project.add_keyframe(track, end_here, current, config["ease_out"], source)
                if sides == ["left", "right"]:
                    current = self.project.evaluate("Blink", offset_start)
                    self.project.add_keyframe("Blink", offset_start, current, config["ease_in"], source)
                    self.project.add_keyframe("Blink", offset_start + close, strength, config["ease_in"], source)
                    self.project.add_keyframe("Blink", offset_start + close + shut, strength, config["ease_out"], source)
                    self.project.add_keyframe("Blink", end_here, current, config["ease_out"], source)
                return end_here
            if data.get("double"):
                first_duration = max(2, int((in_frames + hold_frames + out_frames) * 0.43))
                first_end = blink_one(start, first_duration)
                total_end = blink_one(first_end + max(1, int(self.project.fps * 0.05)), max(2, in_frames + hold_frames + out_frames - first_duration))
            else:
                total_end = blink_one(start, max(2, in_frames + hold_frames + out_frames))
        else:
            values = EXPRESSION_PRESETS.get(action_name, {})
            intensity = config["intensity"]
            if action_name == "Neutral":
                values = {"upper": 0, "lower": 0, "brow_y": 0, "brow_x": 0, "brow_rot_l": 0, "brow_rot_r": 0, "scale": 1, "gaze_x": 0, "gaze_y": 0, "highlight": 1, "tear": 0}
            expression_index = list(EXPRESSION_PRESETS).index(action_name) if action_name in EXPRESSION_PRESETS else 0
            self._apply_segment("Expression preset", start, in_frames, hold_frames, out_frames, float(expression_index), False, config["ease_in"], config["ease_out"], source)
            target_highlight = values.get("highlight", 1.0)
            target_tear = values.get("tear", 0.0)
            self._apply_segment("Eye highlights", start, in_frames, hold_frames, out_frames, target_highlight, config["return"], config["ease_in"], config["ease_out"], source)
            self._apply_segment("Tears", start, in_frames, hold_frames, out_frames, target_tear, config["return"], config["ease_in"], config["ease_out"], source)
            for side in sides:
                upper = clamp(values.get("upper", 0.0) * intensity, -0.25, 1.0)
                lower = clamp(values.get("lower", 0.0) * intensity, -0.25, 1.0)
                scale = clamp(1.0 + (values.get("scale", 1.0) - 1.0) * intensity, 0.5, 1.5)
                gaze_x = clamp(values.get("gaze_x", 0.0) * intensity, -1.0, 1.0)
                gaze_y = clamp(values.get("gaze_y", 0.0) * intensity, -1.0, 1.0)
                brow_x = values.get("brow_x", 0.0) * intensity
                brow_y = values.get("brow_y", 0.0) * intensity
                rotation_key = "brow_rot_l" if side == "left" else "brow_rot_r"
                brow_rot = values.get(rotation_key, 0.0) * intensity
                controls = {
                    f"{side.title()} upper lid": upper,
                    f"{side.title()} lower lid": lower,
                    f"{side.title()} pupil scale": scale,
                    f"{side.title()} pupil X": gaze_x,
                    f"{side.title()} pupil Y": gaze_y,
                    f"{side.title()} brow X": brow_x,
                    f"{side.title()} brow Y": brow_y,
                    f"{side.title()} brow rotation": brow_rot,
                }
                for track, target in controls.items():
                    self._apply_segment(track, start, in_frames, hold_frames, out_frames, target, config["return"], config["ease_in"], config["ease_out"], source)
        self.project.actions.append(ActionEvent(action_name, category, start, total_end, eyes, config["intensity"], bool(config["return"])))
        self.project.ensure_duration(total_end)
        return total_end

    def save_current_preset(self) -> None:
        name = simpledialog.askstring(APP_NAME, "Name this pose snapshot:", parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        frame = self.playhead
        values = {track: self.project.evaluate(track, frame) for track, _ in TRACKS}
        self.project.presets[name] = {"type": "pose", "frame": frame, "values": values, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.project_changed(f"Saved pose snapshot: {name}")

    def save_last_action_preset(self) -> None:
        recipe = self.project.last_action_recipe
        if not recipe:
            messagebox.showinfo(APP_NAME, "Create an action first. EyeCue will save its timing, easing, eye selection, and intensity as a reusable preset.")
            return
        name = simpledialog.askstring(APP_NAME, "Name this reusable action preset:", parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        self.project.presets[name] = {
            "type": "action", "category": recipe.get("category", "Gaze"),
            "action_name": recipe.get("action_name", "Look Center"),
            "config": copy.deepcopy(recipe.get("config", {})),
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self.project_changed(f"Saved reusable action preset: {name}")

    def apply_saved_preset(self) -> None:
        if not self.project.presets:
            messagebox.showinfo(APP_NAME, "No saved presets yet. Save a pose snapshot or an action after creating one.")
            return
        dialog = tk.Toplevel(self)
        dialog.title(f"{APP_NAME} — Saved Presets")
        dialog.transient(self); dialog.grab_set()
        body = ttk.Frame(dialog, padding=12); body.pack(fill="both", expand=True)
        ttk.Label(body, text="Choose a saved preset", style="DialogTitle.TLabel").pack(anchor="w")
        names = sorted(self.project.presets)
        choice = tk.StringVar(value=names[0])
        combo = ttk.Combobox(body, textvariable=choice, values=names, state="readonly", width=34)
        combo.pack(fill="x", pady=(8, 6))
        detail = ttk.Label(body, text="", wraplength=360, foreground="#626b75"); detail.pack(anchor="w", pady=(0, 10))
        def describe(*_args: Any) -> None:
            data = self.project.presets.get(choice.get(), {})
            if data.get("type") == "action":
                detail.configure(text=f"Action: {data.get('category', 'Action')} — {data.get('action_name', '')}. Its timing opens for review before it writes editable keyframes.")
            else:
                detail.configure(text="Pose snapshot: writes the stored rig values as editable keyframes at the current playhead.")
        def apply() -> None:
            data = self.project.presets.get(choice.get(), {})
            dialog.destroy()
            if data.get("type") == "action":
                self.open_action_dialog(str(data.get("category", "Gaze")), str(data.get("action_name", "Look Center")), data.get("config", {}))
            else:
                self.apply_pose_preset(choice.get(), data)
        combo.bind("<<ComboboxSelected>>", describe); describe()
        buttons = ttk.Frame(body); buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Review / Apply", style="Accent.TButton", command=apply).pack(side="right", padx=(0, 6))
        dialog.bind("<Return>", lambda _event: apply())

    def apply_pose_preset(self, name: str, data: Dict[str, Any]) -> None:
        values = data.get("values", {})
        if not isinstance(values, dict):
            messagebox.showwarning(APP_NAME, "This saved pose is invalid.")
            return
        self.undo_manager.capture(self.project, f"Apply preset: {name}")
        applied = 0
        for track, value in values.items():
            if track in self.project.tracks and not self.project.track_settings.get(track, {}).get("locked"):
                self.project.add_keyframe(track, self.playhead, safe_float(value), "Linear", f"Preset: {name}")
                applied += 1
        self.project_changed(f"Applied pose preset '{name}' as {applied} editable keyframes at the playhead.")

    # ---------- Timeline / inspector ----------
    def refresh_track_list(self) -> None:
        if not hasattr(self, "track_list"):
            return
        selected_name = self.selected_track
        self.track_list.delete(0, tk.END)
        for track, _ in TRACKS:
            setting = self.project.track_settings.get(track, {})
            display = setting.get("name", track)
            flag = ("🔒 " if setting.get("locked") else "") + ("◉ " if setting.get("visible", True) else "○ ")
            self.track_list.insert(tk.END, flag + display)
        if selected_name:
            for index, (track, _default) in enumerate(TRACKS):
                if track == selected_name:
                    self.track_list.selection_set(index)
                    break

    def select_track(self, track: str) -> None:
        self.selected_track = track
        self.refresh_track_list()
        self.status.configure(text=f"Selected track: {self.project.track_settings.get(track, {}).get('name', track)}")

    def _on_track_selected(self, _event: tk.Event) -> None:
        selection = self.track_list.curselection()
        if selection:
            self.selected_track = TRACKS[selection[0]][0]

    def toggle_track_lock(self) -> None:
        if not self.selected_track:
            messagebox.showinfo(APP_NAME, "Select a track first.")
            return
        setting = self.project.track_settings.setdefault(self.selected_track, {"visible": True, "locked": False, "name": self.selected_track})
        setting["locked"] = not setting.get("locked", False)
        self.project_changed(f"{'Locked' if setting['locked'] else 'Unlocked'} track: {setting.get('name', self.selected_track)}")

    def toggle_track_visible(self) -> None:
        if not self.selected_track:
            messagebox.showinfo(APP_NAME, "Select a track first.")
            return
        setting = self.project.track_settings.setdefault(self.selected_track, {"visible": True, "locked": False, "name": self.selected_track})
        setting["visible"] = not setting.get("visible", True)
        self.project_changed(f"{'Hid' if not setting['visible'] else 'Showed'} track: {setting.get('name', self.selected_track)}")

    def rename_track(self) -> None:
        if not self.selected_track:
            return
        setting = self.project.track_settings.setdefault(self.selected_track, {"visible": True, "locked": False, "name": self.selected_track})
        new_name = simpledialog.askstring(APP_NAME, "Track name", initialvalue=setting.get("name", self.selected_track), parent=self)
        if new_name:
            setting["name"] = new_name.strip() or self.selected_track
            self.project_changed("Track renamed.")

    def clear_key_selection(self) -> None:
        self.selected_key = None
        if hasattr(self, "timeline"):
            self.timeline.selected = None
            self.timeline.selected_keys.clear()
        self.inspector_info.configure(text="Select a keyframe in the timeline.")

    def select_key(self, track: str, key_id: str, preserve_timeline_selection: bool = False) -> None:
        self.selected_track, self.selected_key = track, (track, key_id)
        if hasattr(self, "timeline"):
            self.timeline.selected = self.selected_key
            if not preserve_timeline_selection:
                self.timeline.selected_keys = {self.selected_key}
        _track, key = self.project.find_key(key_id)
        if key:
            self.key_frame_var.set(str(key.frame))
            self.key_value_var.set(f"{key.value:.5g}")
            self.key_ease_var.set(key.easing)
            count = len(self.timeline.selected_keys) if hasattr(self, "timeline") else 1
            extra = f"  •  {count} selected" if count > 1 else ""
            self.inspector_info.configure(text=f"{self.project.track_settings.get(track, {}).get('name', track)}\nSource: {key.source}{extra}")
        self.refresh_track_list()

    def apply_key_edit(self) -> None:
        if not self.selected_key:
            messagebox.showinfo(APP_NAME, "Select a keyframe first.")
            return
        track, key_id = self.selected_key
        found_track, key = self.project.find_key(key_id)
        if not key or found_track != track:
            return
        if self.project.track_settings.get(track, {}).get("locked"):
            messagebox.showwarning(APP_NAME, "Unlock this track before editing it.")
            return
        self.undo_manager.capture(self.project, "Edit keyframe")
        try:
            new_frame = max(0, int(safe_float(self.key_frame_var.get())))
            key.value = safe_float(self.key_value_var.get())
            key.easing = self.key_ease_var.get()
            self.project.move_keyframe(track, key_id, new_frame)
            self.project_changed("Edited keyframe.")
            self.select_key(track, key_id, preserve_timeline_selection=True)
        except Exception as exc:
            messagebox.showerror("Could not edit keyframe", str(exc))

    def _selected_key_items(self) -> List[Tuple[str, str]]:
        if hasattr(self, "timeline") and self.timeline.selected_keys:
            return sorted(self.timeline.selected_keys)
        return [self.selected_key] if self.selected_key else []

    def copy_selected_keys(self) -> None:
        items = self._selected_key_items()
        if not items:
            self.status.configure(text="Select one or more timeline keyframes first.")
            return
        keys: List[Tuple[str, Keyframe]] = []
        for track, key_id in items:
            found_track, key = self.project.find_key(key_id)
            if key and found_track == track:
                keys.append((track, key))
        if not keys:
            return
        origin = min(key.frame for _track, key in keys)
        self.key_clipboard = [
            {"track": track, "offset": key.frame - origin, "value": key.value, "easing": key.easing, "source": key.source}
            for track, key in keys
        ]
        self.status.configure(text=f"Copied {len(self.key_clipboard)} keyframe(s). Paste at the playhead with Ctrl+V in the timeline.")

    def paste_keyframes(self) -> None:
        if not self.key_clipboard:
            self.status.configure(text="Copy keyframes first.")
            return
        self.undo_manager.capture(self.project, "Paste keyframes")
        pasted: Set[Tuple[str, str]] = set()
        skipped = 0
        for item in self.key_clipboard:
            track = str(item.get("track", ""))
            if track not in self.project.tracks or self.project.track_settings.get(track, {}).get("locked"):
                skipped += 1
                continue
            key = self.project.add_keyframe(
                track, self.playhead + int(item.get("offset", 0)), safe_float(item.get("value")),
                str(item.get("easing", "Linear")), f"Paste: {item.get('source', 'Keyframe')}"
            )
            pasted.add((track, key.key_id))
        if not pasted:
            self.status.configure(text="No keys were pasted; their tracks may be locked.")
            return
        self.timeline.selected_keys = pasted
        self.timeline.selected = next(iter(pasted))
        selected_track, selected_key = self.timeline.selected
        self.select_key(selected_track, selected_key, preserve_timeline_selection=True)
        note = f"Pasted {len(pasted)} keyframe(s)." + (f" Skipped {skipped} locked key(s)." if skipped else "")
        self.project_changed(note)

    def duplicate_selected_keys(self) -> None:
        self.copy_selected_keys()
        if self.key_clipboard:
            self.paste_keyframes()

    def delete_selected_keys(self) -> None:
        items = self._selected_key_items()
        if not items:
            return
        deletable = [(track, key_id) for track, key_id in items if not self.project.track_settings.get(track, {}).get("locked")]
        if not deletable:
            messagebox.showwarning(APP_NAME, "Unlock the selected track(s) before deleting keys.")
            return
        self.undo_manager.capture(self.project, "Delete keyframes")
        deleted = sum(1 for track, key_id in deletable if self.project.delete_key(track, key_id))
        self.clear_key_selection()
        self.project_changed(f"Deleted {deleted} selected keyframe(s).")

    def delete_selected_key(self) -> None:
        self.delete_selected_keys()

    def add_manual_keyframe(self) -> None:
        track = self.selected_track
        if not track:
            messagebox.showinfo(APP_NAME, "Select a timeline track first.")
            return
        value = simpledialog.askfloat(APP_NAME, f"Value for {track} at frame {self.playhead}:", initialvalue=self.project.evaluate(track, self.playhead), parent=self)
        if value is None:
            return
        self.undo_manager.capture(self.project, "Add manual keyframe")
        try:
            self.project.add_keyframe(track, self.playhead, value, "Linear", "Manual")
            self.project_changed(f"Added keyframe on {track}.")
        except Exception as exc:
            messagebox.showwarning(APP_NAME, str(exc))

    def add_marker(self) -> None:
        label = simpledialog.askstring(APP_NAME, f"Marker at {self.project.timecode(self.playhead)}:", parent=self)
        if label:
            self.undo_manager.capture(self.project, "Add marker")
            self.project.markers.append({"frame": self.playhead, "label": label})
            self.project_changed(f"Added marker: {label}")

    # ---------- Playback ----------
    def toggle_playback(self) -> None:
        self.is_playing = not self.is_playing
        self.play_button.configure(text="❚❚ Pause" if self.is_playing else "▶ Play")
        self.last_tick = time.perf_counter()

    def _playback_tick(self) -> None:
        try:
            if self.is_playing:
                now = time.perf_counter()
                elapsed = now - self.last_tick
                preview_rate = int(safe_float(self.preview_fps.get(), self.project.fps)) if hasattr(self, "preview_fps") else self.project.fps
                advance = max(1, int(elapsed * preview_rate))
                if elapsed >= 1.0 / max(1, preview_rate):
                    new_frame = self.playhead + advance
                    if new_frame > self.project.duration_frames:
                        if self.loop_var.get():
                            new_frame = 0
                        else:
                            new_frame = self.project.duration_frames
                            self.is_playing = False
                            self.play_button.configure(text="▶ Play")
                    self.set_playhead(new_frame)
                    self.last_tick = now
        finally:
            self.after(25, self._playback_tick)

    # ---------- Export ----------
    def _choose_export_dir(self, title: str) -> Optional[str]:
        folder = filedialog.askdirectory(title=title)
        return folder or None

    def export_png_sequence(self) -> None:
        folder = self._choose_export_dir("Choose a folder for the transparent PNG sequence")
        if not folder:
            return
        prefix = simpledialog.askstring(APP_NAME, "Frame filename prefix:", initialvalue="eyecue_", parent=self) or "eyecue_"
        try:
            self._render_progress(folder, prefix)
            messagebox.showinfo(APP_NAME, f"Exported {self.project.duration_frames + 1} transparent PNG frames to:\n{folder}")
        except Exception as exc:
            messagebox.showerror("PNG export failed", str(exc))

    def _render_progress(self, folder: str, prefix: str, only_asset_id: Optional[str] = None) -> None:
        total = self.project.duration_frames + 1
        dialog = tk.Toplevel(self)
        dialog.title("Rendering PNG Sequence")
        dialog.transient(self); dialog.grab_set()
        body = ttk.Frame(dialog, padding=14); body.pack(fill="both", expand=True)
        label = ttk.Label(body, text="Preparing transparent frames…"); label.pack(anchor="w")
        progress = ttk.Progressbar(body, length=350, maximum=total); progress.pack(fill="x", pady=(8, 0))
        dialog.update_idletasks()
        try:
            for frame in range(total):
                image = self.renderer.render(frame, only_asset_id=only_asset_id)
                image.save(os.path.join(folder, f"{prefix}{frame:06d}.png"), "PNG")
                progress["value"] = frame + 1
                label.configure(text=f"Rendering frame {frame + 1}/{total} — {self.project.timecode(frame)}")
                if frame % 2 == 0:
                    dialog.update_idletasks()
            dialog.destroy()
        except Exception:
            dialog.destroy()
            raise

    def export_layer_sequences(self) -> None:
        if not self.project.assets:
            messagebox.showinfo(APP_NAME, "Import assets first.")
            return
        folder = self._choose_export_dir("Choose a parent folder for separate layer PNG sequences")
        if not folder:
            return
        try:
            for asset in sorted(self.project.assets.values(), key=lambda item: (item.z, item.asset_id)):
                safe_name = "".join(char if char.isalnum() or char in "-_" else "_" for char in asset.role.lower().replace(" ", "_"))
                layer_dir = os.path.join(folder, f"{asset.z:02}_{safe_name}")
                os.makedirs(layer_dir, exist_ok=True)
                self._render_progress(layer_dir, "frame_", only_asset_id=asset.asset_id)
            messagebox.showinfo(APP_NAME, f"Exported separate transparent PNG sequences by layer to:\n{folder}")
        except Exception as exc:
            messagebox.showerror("Layer export failed", str(exc))

    def frame_cue(self, frame: int) -> Dict[str, Any]:
        p = self.project
        expression, gaze, event = p.nearest_action_name(frame)
        return {
            "time": round(p.frame_to_seconds(frame), 6), "frame": frame,
            "left_eye": {
                "pupil_x": round(clamp(p.evaluate("Left pupil X", frame), -1, 1), 6),
                "pupil_y": round(clamp(p.evaluate("Left pupil Y", frame), -1, 1), 6),
                "pupil_scale": round(clamp(p.evaluate("Left pupil scale", frame), 0.5, 1.5), 6),
                "upper_lid": round(clamp(p.evaluate("Left upper lid", frame), 0, 1), 6),
                "lower_lid": round(clamp(p.evaluate("Left lower lid", frame), 0, 1), 6),
                "blink": round(clamp(p.evaluate("Blink", frame), 0, 1), 6),
                "brow_x": round(p.evaluate("Left brow X", frame), 6),
                "brow_y": round(p.evaluate("Left brow Y", frame), 6),
                "brow_rotation": round(p.evaluate("Left brow rotation", frame), 6),
            },
            "right_eye": {
                "pupil_x": round(clamp(p.evaluate("Right pupil X", frame), -1, 1), 6),
                "pupil_y": round(clamp(p.evaluate("Right pupil Y", frame), -1, 1), 6),
                "pupil_scale": round(clamp(p.evaluate("Right pupil scale", frame), 0.5, 1.5), 6),
                "upper_lid": round(clamp(p.evaluate("Right upper lid", frame), 0, 1), 6),
                "lower_lid": round(clamp(p.evaluate("Right lower lid", frame), 0, 1), 6),
                "blink": round(clamp(p.evaluate("Blink", frame), 0, 1), 6),
                "brow_x": round(p.evaluate("Right brow X", frame), 6),
                "brow_y": round(p.evaluate("Right brow Y", frame), 6),
                "brow_rotation": round(p.evaluate("Right brow rotation", frame), 6),
            },
            "expression": expression, "gaze": gaze, "event": event,
        }

    def export_json(self) -> None:
        path = filedialog.asksaveasfilename(title="Export JSON Cue Sheet", defaultextension=".json", initialfile=f"{self.project.name.replace(' ', '_')}_cues.json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            cues = [self.frame_cue(frame) for frame in range(self.project.duration_frames + 1)]
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(cues, handle, indent=2)
            self.status.configure(text=f"Exported frame-accurate JSON cue sheet: {Path(path).name}")
            messagebox.showinfo(APP_NAME, f"Exported JSON cue sheet with {len(cues)} frames.")
        except Exception as exc:
            messagebox.showerror("JSON export failed", str(exc))

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(title="Export CSV Cue Sheet", defaultextension=".csv", initialfile=f"{self.project.name.replace(' ', '_')}_cues.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            rows = [self.frame_cue(frame) for frame in range(self.project.duration_frames + 1)]
            headers = ["time", "frame", "expression", "gaze", "event"] + [
                f"{eye}_{field}" for eye in ("left", "right") for field in ("pupil_x", "pupil_y", "pupil_scale", "upper_lid", "lower_lid", "blink", "brow_x", "brow_y", "brow_rotation")
            ]
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=headers)
                writer.writeheader()
                for row in rows:
                    flat = {key: row[key] for key in ("time", "frame", "expression", "gaze", "event")}
                    for eye in ("left", "right"):
                        for field, value in row[f"{eye}_eye"].items():
                            flat[f"{eye}_{field}"] = value
                    writer.writerow(flat)
            self.status.configure(text=f"Exported CSV cue sheet: {Path(path).name}")
            messagebox.showinfo(APP_NAME, f"Exported CSV cue sheet with {len(rows)} frames.")
        except Exception as exc:
            messagebox.showerror("CSV export failed", str(exc))

    def export_alpha_video(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            messagebox.showwarning(APP_NAME, "FFmpeg was not found on this computer. PNG/JSON/CSV export remains available. Install FFmpeg locally to enable transparent WebM or ProRes 4444 encoding.")
            return
        path = filedialog.asksaveasfilename(title="Export alpha video", defaultextension=".webm", initialfile=f"{self.project.name.replace(' ', '_')}.webm", filetypes=[("Transparent WebM", "*.webm"), ("ProRes 4444 MOV", "*.mov")])
        if not path:
            return
        suffix = Path(path).suffix.lower()
        if suffix not in {".webm", ".mov"}:
            path += ".webm"; suffix = ".webm"
        temp_dir = tempfile.mkdtemp(prefix="eyecue_render_")
        try:
            self._render_progress(temp_dir, "frame_")
            pattern = os.path.join(temp_dir, "frame_%06d.png")
            if suffix == ".mov":
                command = [ffmpeg, "-y", "-framerate", str(self.project.fps), "-start_number", "0", "-i", pattern, "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le", path]
            else:
                command = [ffmpeg, "-y", "-framerate", str(self.project.fps), "-start_number", "0", "-i", pattern, "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", path]
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if completed.returncode != 0:
                raise RuntimeError(completed.stderr[-1600:])
            self.status.configure(text=f"Exported alpha video: {Path(path).name}")
            messagebox.showinfo(APP_NAME, f"Exported transparent alpha video:\n{path}")
        except Exception as exc:
            messagebox.showerror("Alpha video export failed", str(exc))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


# Lightweight non-GUI smoke test for CI / terminal environments.
def smoke_test() -> None:
    project = Project("Smoke", 320, 240, 24)
    project.add_keyframe("Left pupil X", 0, 0.0)
    project.add_keyframe("Left pupil X", 12, -1.0, "Ease In/Out")
    project.add_keyframe("Left pupil X", 24, 0.0, "Ease In/Out")
    assert abs(project.evaluate("Left pupil X", 12) + 1.0) < 0.0001
    assert project.timecode(24) == "00:00:01:00"
    data = project.to_dict()
    restored = Project.from_dict(data)
    assert restored.fps == 24 and restored.width == 320
    print("EyeCue smoke test passed")


if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        smoke_test()
    else:
        app = EyeCueApp()
        app.mainloop()
