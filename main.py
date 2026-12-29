#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NEBULA RUNNER: QUANTUM EDITION v2
Fullscreen vertical, 15 ships shop, bigger player ship (4x),
shooting enemies as mini-ships, new surround-fire powerup,
5 upgrade types. Optimized for Pydroid 3.
"""

import pygame
import math
import random
import sys
import os
import json
import time
import array

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

# ==============================================================================
# CONFIG
# ==============================================================================

class Config:
    # Will be set to real screen size at runtime for fullscreen
    WIDTH = 480
    HEIGHT = 800
    FPS = 60
    TITLE = "NEBULA RUNNER QUANTUM"
    ADAPTIVE_QUALITY = True  # drop particle load if frame time spikes

    BLACK = (5, 3, 15)
    DARK = (12, 8, 28)
    WHITE = (240, 248, 255)
    CYAN = (0, 255, 255)
    MAGENTA = (255, 20, 180)
    YELLOW = (255, 230, 40)
    LIME = (80, 255, 120)
    ORANGE = (255, 140, 30)
    PURPLE = (160, 60, 255)
    RED = (255, 50, 70)
    BLUE = (40, 140, 255)
    PINK = (255, 100, 200)
    GRAY = (90, 90, 120)

    SHIP_BASE_SPEED = 20.0            # fast left/right
    SHIP_BOOST_MULT = 1.55
    SHIP_VERT_SPEED = 15.0          # forward / backward speed
    MAX_PARTICLES = 200
    MAX_ASTEROIDS = 16
    MAX_ENEMIES = 14
    MAX_BULLETS = 55
    MAX_POWERUPS = 6
    STAR_LAYERS = 5
    STAR_BASE = 28
    FX_GLOW = True
    FX_TWINKLE = True

    FRICTION = 0.84
    ACCEL = 0.52
    SAVE_FILE = "nebula_quantum_save.json"
    SAMPLE_RATE = 22050

    # Filled at load time from device benchmark
    QUALITY_NAME = "MED"
    QUALITY_SCORE = 0.5

# ==============================================================================
# AUDIO - procedural SFX + simple music (no external files needed)
# ==============================================================================

class AudioManager:
    def __init__(self):
        self.enabled = False
        self.sfx_vol = 0.7
        self.music_vol = 0.45
        self.sounds = {}
        self.music_channel = None
        self.current_music = None
        try:
            self._init_mixer()
            if self.enabled:
                self._build_sounds()
        except Exception:
            self.enabled = False
            self.sounds = {}

    def _init_mixer(self):
        try:
            # mono 16-bit - more compatible on Android/Pydroid
            if not pygame.mixer.get_init():
                pygame.mixer.init(Config.SAMPLE_RATE, -16, 1, 1024)
            pygame.mixer.set_num_channels(12)
            self.enabled = True
        except Exception:
            self.enabled = False

    def _make_sound_from_samples(self, samples):
        """Create Sound from array.array('h') - works without sndarray"""
        try:
            return pygame.mixer.Sound(buffer=samples)
        except Exception:
            # last resort: write temp raw and load (some builds need this)
            try:
                raw = samples.tobytes()
                return pygame.mixer.Sound(buffer=raw)
            except Exception:
                return None

    def _tone(self, freq, duration, volume=0.4, wave="sine", decay=True):
        """Generate mono 16-bit PCM without pygame.sndarray (Pydroid-safe)"""
        # Cap length so startup never stalls on slow devices
        duration = min(duration, 0.35)
        n = max(1, int(Config.SAMPLE_RATE * duration))
        samples = array.array("h")
        amp = volume * 30000
        inv_n = 1.0 / float(n)
        step = 2 * math.pi * freq / float(Config.SAMPLE_RATE)
        phase = 0.0
        for i in range(n):
            if wave == "noise":
                val = random.random() * 2.0 - 1.0
            elif wave == "square":
                val = 1.0 if math.sin(phase) >= 0 else -1.0
            elif wave == "saw":
                val = 2.0 * ((i * freq / float(Config.SAMPLE_RATE)) % 1.0) - 1.0
            else:
                val = math.sin(phase)
            phase += step
            if decay:
                val *= (1.0 - i * inv_n) ** 1.5
            if val > 1.0:
                val = 1.0
            elif val < -1.0:
                val = -1.0
            samples.append(int(val * amp))
        return self._make_sound_from_samples(samples)

    def _chord(self, freqs, duration, volume=0.3, wave="sine"):
        duration = min(duration, 0.45)
        n = max(1, int(Config.SAMPLE_RATE * duration))
        samples = array.array("h")
        inv = 1.0 / max(len(freqs), 1)
        amp = volume * 30000
        inv_n = 1.0 / float(n)
        for i in range(n):
            t = i / float(Config.SAMPLE_RATE)
            val = 0.0
            for f in freqs:
                val += math.sin(2 * math.pi * f * t)
            val *= inv
            val *= (1.0 - i * inv_n) ** 1.2
            if val > 1.0:
                val = 1.0
            elif val < -1.0:
                val = -1.0
            samples.append(int(val * amp))
        return self._make_sound_from_samples(samples)

    def _sweep(self, f0, f1, duration, volume=0.4, wave="sine"):
        """Frequency sweep tone (for whoosh / danger / gameover)"""
        duration = min(duration, 0.5)
        n = max(1, int(Config.SAMPLE_RATE * duration))
        samples = array.array("h")
        amp = volume * 30000
        inv_n = 1.0 / float(n)
        for i in range(n):
            frac = i * inv_n
            freq = f0 + (f1 - f0) * frac
            t = i / float(Config.SAMPLE_RATE)
            if wave == "saw":
                val = 2.0 * ((t * freq) % 1.0) - 1.0
            else:
                val = math.sin(2 * math.pi * freq * t)
            val *= (1.0 - frac) ** 1.1
            if val > 1.0:
                val = 1.0
            elif val < -1.0:
                val = -1.0
            samples.append(int(val * amp))
        return self._make_sound_from_samples(samples)

    def _music_track(self, kind="menu"):
        """
        Longer ambient track with changing chords + soft melody.
        Avoids a short identical loop feeling.
        """
        sr = Config.SAMPLE_RATE
        if kind == "menu":
            # dreamy space pad — 10s, 4 chord sections + shifting arpeggio
            duration = 10.0
            # Am – F – C – G (relative, in Hz for soft sine pads)
            chords = [
                [110.00, 130.81, 164.81, 220.00],   # A minor-ish
                [87.31, 130.81, 174.61, 220.00],    # F
                [130.81, 164.81, 196.00, 261.63],   # C
                [98.00, 123.47, 146.83, 196.00],    # G
            ]
            melody = [329.63, 293.66, 261.63, 246.94, 220.00, 246.94, 261.63, 293.66,
                      349.23, 329.63, 293.66, 261.63, 246.94, 220.00, 196.00, 220.00]
            volume = 0.16
            tempo = 0.62  # seconds per melody step
        else:
            # darker in-game pulse — 8s
            duration = 8.0
            chords = [
                [82.41, 98.00, 123.47],
                [87.31, 110.00, 130.81],
                [73.42, 92.50, 110.00],
                [98.00, 123.47, 146.83],
            ]
            melody = [196.00, 220.00, 246.94, 220.00, 174.61, 196.00, 164.81, 146.83]
            volume = 0.12
            tempo = 0.5

        n = max(1, int(sr * duration))
        samples = array.array("h")
        amp = volume * 28000
        sec_len = n / float(len(chords))
        fade = int(sr * 0.25)  # crossfade edges for smoother loop

        for i in range(n):
            t = i / float(sr)
            # which chord section
            sec = min(len(chords) - 1, int(i / sec_len))
            # blend to next chord near section boundary
            local = (i % max(1, int(sec_len))) / float(sec_len)
            ch_a = chords[sec]
            ch_b = chords[(sec + 1) % len(chords)]
            blend = max(0.0, (local - 0.75) / 0.25)  # last 25% of section morphs

            val = 0.0
            inv = 1.0 / max(len(ch_a), 1)
            for fi, f in enumerate(ch_a):
                f2 = ch_b[min(fi, len(ch_b) - 1)]
                freq = f * (1.0 - blend) + f2 * blend
                # soft pad + slight detune octave
                val += math.sin(2 * math.pi * freq * t) * 0.7
                val += math.sin(2 * math.pi * freq * 2.0 * t) * 0.15
            val *= inv

            # melody arpeggio (not locked to same pattern every bar)
            step = int(t / tempo) % len(melody)
            # stagger: every other phrase offset
            phrase = int(t / (tempo * len(melody)))
            m_idx = (step + phrase * 3) % len(melody)
            mf = melody[m_idx]
            # envelope per note
            note_pos = (t / tempo) % 1.0
            env = math.sin(note_pos * math.pi) ** 1.2
            val += math.sin(2 * math.pi * mf * t) * 0.28 * env
            # quiet high sparkle occasionally
            if phrase % 2 == 1:
                val += math.sin(2 * math.pi * mf * 1.5 * t) * 0.08 * env

            # slow amplitude breathe so it doesn't feel static
            breathe = 0.85 + 0.15 * math.sin(2 * math.pi * t / duration)
            val *= breathe

            # loop-friendly edge fade
            if i < fade:
                val *= i / float(fade)
            elif i > n - fade:
                val *= (n - i) / float(fade)

            if val > 1.0:
                val = 1.0
            elif val < -1.0:
                val = -1.0
            samples.append(int(val * amp))

        return self._make_sound_from_samples(samples)

    def _build_sounds(self):
        try:
            # combat
            self.sounds["rock"] = self._tone(80, 0.18, 0.55, "noise", True)
            self.sounds["enemy"] = self._tone(220, 0.22, 0.5, "saw", True)
            self.sounds["hit"] = self._tone(120, 0.25, 0.55, "noise", True)
            self.sounds["shoot"] = self._tone(880, 0.045, 0.22, "square", True)
            self.sounds["bomb"] = self._chord([60, 90, 40], 0.55, 0.55, "saw")
            self.sounds["boss"] = self._chord([180, 140, 100, 70], 0.7, 0.5, "saw")
            # pickups / UI
            self.sounds["power"] = self._tone(660, 0.12, 0.4, "sine", True)
            self.sounds["coin"] = self._chord([880, 1175], 0.14, 0.35, "sine")
            self.sounds["click"] = self._tone(980, 0.05, 0.3, "square", True)
            self.sounds["pop"] = self._tone(440, 0.08, 0.35, "square", True)
            # progress
            self.sounds["wave"] = self._chord([330, 440, 554], 0.35, 0.35, "sine")
            self.sounds["danger"] = self._sweep(200, 520, 0.45, 0.4, "saw")
            self.sounds["beep"] = self._tone(720, 0.08, 0.35, "sine", True)
            self.sounds["gameover"] = self._sweep(400, 80, 0.8, 0.45, "saw")
            self.sounds["boost"] = self._tone(180, 0.12, 0.25, "noise", True)
            # music — longer evolving tracks (not a 1s chord spam)
            self.sounds["menu_loop"] = self._music_track("menu")
            self.sounds["play_loop"] = self._music_track("play")
            # drop any that failed
            self.sounds = {k: v for k, v in self.sounds.items() if v is not None}
            if not self.sounds:
                self.enabled = False
        except Exception:
            self.sounds = {}
            self.enabled = False

    def set_sfx_vol(self, v):
        self.sfx_vol = clamp(v, 0.0, 1.0)

    def set_music_vol(self, v):
        self.music_vol = clamp(v, 0.0, 1.0)
        if self.music_channel and self.enabled:
            self.music_channel.set_volume(self.music_vol)

    def play_sfx(self, name):
        if not self.enabled or name not in self.sounds:
            return
        try:
            s = self.sounds[name]
            s.set_volume(self.sfx_vol)
            s.play()
        except Exception:
            pass

    def play_music(self, name, loops=-1):
        if not self.enabled or name not in self.sounds:
            return
        if self.current_music == name:
            return
        self.stop_music()
        try:
            self.music_channel = self.sounds[name].play(loops=loops)
            if self.music_channel:
                self.music_channel.set_volume(self.music_vol)
            self.current_music = name
        except Exception:
            pass

    def stop_music(self):
        if self.music_channel:
            try:
                self.music_channel.stop()
            except Exception:
                pass
        self.current_music = None

# ==============================================================================
# 15 SHIPS DATA  (price higher = better stats)
# ==============================================================================

SHIPS = [
    # id, name, price, color, engine, weapon, armor, energy, special, scale
    {"id": 0,  "name": "Scout",       "price": 0,      "color": (0, 220, 255),   "engine": 1, "weapon": 1, "armor": 1, "energy": 1, "special": 0, "desc": "Starter ship"},
    {"id": 1,  "name": "Dart",        "price": 1200,   "color": (80, 255, 180),  "engine": 2, "weapon": 1, "armor": 1, "energy": 1, "special": 0, "desc": "Fast & light"},
    {"id": 2,  "name": "Falcon",      "price": 3500,   "color": (255, 200, 40),  "engine": 2, "weapon": 2, "armor": 1, "energy": 2, "special": 1, "desc": "Balanced fighter"},
    {"id": 3,  "name": "Viper",       "price": 7000,   "color": (255, 80, 120),  "engine": 3, "weapon": 2, "armor": 2, "energy": 1, "special": 1, "desc": "Aggressive"},
    {"id": 4,  "name": "Phantom",     "price": 12000,  "color": (180, 100, 255), "engine": 2, "weapon": 3, "armor": 2, "energy": 2, "special": 1, "desc": "Stealth firepower"},
    {"id": 5,  "name": "Titan",       "price": 20000,  "color": (100, 140, 255), "engine": 1, "weapon": 2, "armor": 4, "energy": 2, "special": 1, "desc": "Heavy armor"},
    {"id": 6,  "name": "Nova",        "price": 32000,  "color": (255, 140, 0),   "engine": 3, "weapon": 3, "armor": 2, "energy": 3, "special": 2, "desc": "Energy beast"},
    {"id": 7,  "name": "Spectre",     "price": 48000,  "color": (200, 50, 255),  "engine": 3, "weapon": 3, "armor": 3, "energy": 2, "special": 2, "desc": "Elite interceptor"},
    {"id": 8,  "name": "Destroyer",   "price": 70000,  "color": (255, 60, 60),   "engine": 2, "weapon": 4, "armor": 3, "energy": 3, "special": 2, "desc": "High damage"},
    {"id": 9,  "name": "Aurora",      "price": 100000, "color": (0, 255, 200),   "engine": 4, "weapon": 3, "armor": 3, "energy": 3, "special": 3, "desc": "Speed demon"},
    {"id": 10, "name": "Obsidian",    "price": 140000, "color": (80, 60, 140),   "engine": 3, "weapon": 4, "armor": 4, "energy": 3, "special": 3, "desc": "Dark tank"},
    {"id": 11, "name": "Quantum",     "price": 200000, "color": (0, 255, 255),   "engine": 4, "weapon": 4, "armor": 3, "energy": 4, "special": 3, "desc": "Advanced tech"},
    {"id": 12, "name": "Eclipse",     "price": 280000, "color": (255, 20, 180),  "engine": 4, "weapon": 5, "armor": 4, "energy": 3, "special": 4, "desc": "Boss killer"},
    {"id": 13, "name": "Celestial",   "price": 400000, "color": (255, 255, 120), "engine": 5, "weapon": 5, "armor": 4, "energy": 4, "special": 4, "desc": "Near god-tier"},
    {"id": 14, "name": "Omega",       "price": 600000, "color": (255, 255, 255), "engine": 5, "weapon": 5, "armor": 5, "energy": 5, "special": 5, "desc": "Ultimate ship"},
]

# ==============================================================================
# UTILS
# ==============================================================================

def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def length(x, y):
    return math.sqrt(x * x + y * y)

def angle_to(x1, y1, x2, y2):
    return math.atan2(y2 - y1, x2 - x1)

def soft(c, f=0.5):
    return tuple(int(x * f) for x in c)

def bright(c, a=40):
    return tuple(min(255, x + a) for x in c)

# ==============================================================================
# PARTICLES
# ==============================================================================

class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "size", "color", "gravity")
    def __init__(self, x, y, vx, vy, life, size, color, gravity=0.05):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.life = self.max_life = life
        self.size = size
        self.color = color
        self.gravity = gravity

class ParticleSystem:
    def __init__(self, limit=Config.MAX_PARTICLES):
        self.parts = []
        self.limit = limit

    def emit(self, x, y, color, n=8, speed=3.5, life=0.55, size=3.0, angle=None, spread=math.tau, gravity=0.05):
        for _ in range(n):
            if len(self.parts) >= self.limit:
                self.parts.pop(0)
            a = random.uniform(0, math.tau) if angle is None else angle + random.uniform(-spread/2, spread/2)
            spd = random.uniform(speed * 0.4, speed)
            self.parts.append(Particle(x, y, math.cos(a)*spd, math.sin(a)*spd,
                                       life * random.uniform(0.7, 1.1),
                                       size * random.uniform(0.6, 1.2), color, gravity))

    def explosion(self, x, y, color, intensity=1.0):
        self.emit(x, y, color, int(12*intensity), 6.0*intensity, 0.65, 4.2, gravity=0.07)
        self.emit(x, y, Config.WHITE, int(5*intensity), 7.5, 0.3, 2.0, gravity=0.02)

    def trail(self, x, y, color, boost=False):
        self.emit(x, y, color, 3 if boost else 2, 4.2 if boost else 2.6, 0.25,
                  3.0 if boost else 2.2, angle=math.pi/2, spread=0.55, gravity=0.01)

    def update(self, dt):
        alive = []
        for p in self.parts:
            p.life -= dt
            if p.life > 0:
                p.x += p.vx * dt * 60
                p.y += p.vy * dt * 60
                p.vy += p.gravity * dt * 60
                p.vx *= 0.99
                alive.append(p)
        self.parts = alive

    def draw(self, surf):
        for p in self.parts:
            a = p.life / p.max_life
            s = max(1, int(p.size * a))
            col = tuple(int(c * a) for c in p.color)
            pygame.draw.circle(surf, col, (int(p.x), int(p.y)), s)

    def clear(self):
        self.parts.clear()

# ==============================================================================
# STARFIELD
# ==============================================================================

class StarField:
    def __init__(self):
        self.stars = []
        self.t = 0.0
        layers = max(2, int(Config.STAR_LAYERS))
        base = max(12, int(Config.STAR_BASE))
        for layer in range(layers):
            count = base + layer * max(10, base // 2)
            for _ in range(count):
                tint = random.choice([
                    (1.0, 1.0, 1.15),
                    (1.0, 0.95, 1.1),
                    (1.05, 0.9, 1.0),
                    (0.9, 1.0, 1.1),
                ])
                self.stars.append({
                    "x": random.uniform(0, Config.WIDTH),
                    "y": random.uniform(0, Config.HEIGHT),
                    "spd": (0.35 + layer * 0.95) * random.uniform(0.7, 1.35),
                    "sz": random.uniform(0.6, 1.6) * (0.45 + layer * 0.28),
                    "b": random.randint(min(230, 70 + layer * 28), min(255, 170 + layer * 15)),
                    "tw": random.uniform(0, math.tau),
                    "tw_spd": random.uniform(1.5, 4.0),
                    "tint": tint,
                    "bright": Config.FX_TWINKLE and random.random() < 0.08,
                })

    def update(self, dt, mult=1.0):
        self.t += dt
        for s in self.stars:
            s["y"] += s["spd"] * mult * dt * 60
            s["tw"] += s["tw_spd"] * dt
            if s["y"] > Config.HEIGHT + 4:
                s["y"] = -4
                s["x"] = random.uniform(0, Config.WIDTH)

    def draw(self, surf):
        for s in self.stars:
            twinkle = 0.65 + 0.35 * abs(math.sin(s["tw"]))
            b = max(0, min(255, int(s["b"] * twinkle)))
            tr, tg, tb = s["tint"]
            col = (
                max(0, min(255, int(b * tr))),
                max(0, min(255, int(b * tg))),
                max(0, min(255, int(b * tb))),
            )
            sz = max(1, int(s["sz"]))
            pygame.draw.circle(surf, col, (int(s["x"]), int(s["y"])), sz)
            if s["bright"] and twinkle > 0.85:
                pygame.draw.circle(surf, (255, 255, 255), (int(s["x"]), int(s["y"])), max(1, sz - 1))
                # tiny cross sparkle
                pygame.draw.line(surf, soft(col, 0.7),
                                 (int(s["x"]) - sz - 2, int(s["y"])),
                                 (int(s["x"]) + sz + 2, int(s["y"])), 1)
                pygame.draw.line(surf, soft(col, 0.7),
                                 (int(s["x"]), int(s["y"]) - sz - 2),
                                 (int(s["x"]), int(s["y"]) + sz + 2), 1)

# ==============================================================================
# BULLET
# ==============================================================================

class Bullet:
    __slots__ = ("x", "y", "vx", "vy", "dmg", "life", "color", "size", "player")
    def __init__(self, x, y, vx, vy, dmg=10, color=Config.CYAN, size=3, player=True, life=2.4):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.dmg, self.life, self.color, self.size, self.player = dmg, life, color, size, player

    def update(self, dt):
        self.x += self.vx * dt * 60
        self.y += self.vy * dt * 60
        self.life -= dt
        return self.life > 0 and -40 < self.x < Config.WIDTH+40 and -40 < self.y < Config.HEIGHT+40

    def draw(self, surf):
        pygame.draw.circle(surf, self.color, (int(self.x), int(self.y)), self.size)
        pygame.draw.circle(surf, Config.WHITE, (int(self.x), int(self.y)), max(1, self.size-1))

    def rect(self):
        s = self.size + 2
        return pygame.Rect(self.x-s, self.y-s, s*2, s*2)

# ==============================================================================
# POWERUPS  (including new SURROUND fire)
# ==============================================================================

class PowerUp:
    TYPES = ["shield", "rapid", "magnet", "slowmo", "bomb", "heal", "surround", "coin"]
    COLORS = {
        "shield": Config.CYAN, "rapid": Config.YELLOW, "magnet": Config.MAGENTA,
        "slowmo": Config.PURPLE, "bomb": Config.ORANGE, "heal": Config.LIME,
        "surround": (255, 180, 255),
        "coin": (255, 215, 60),  # bonus credits pickup
    }
    def __init__(self, x, y, ptype=None):
        self.x, self.y = x, y
        self.vy = random.uniform(1.7, 3.0)
        self.vx = random.uniform(-0.5, 0.5)
        self.type = ptype or random.choice(PowerUp.TYPES)
        self.r = 15
        self.phase = random.uniform(0, math.tau)
        self.life = 11.0

    def update(self, dt):
        self.y += self.vy * dt * 60
        self.x += self.vx * dt * 60
        self.phase += dt * 5
        self.life -= dt
        if self.x < 20 or self.x > Config.WIDTH-20:
            self.vx *= -1
        return self.life > 0 and self.y < Config.HEIGHT + 40

    def draw(self, surf):
        pulse = 0.75 + 0.25 * math.sin(self.phase)
        col = PowerUp.COLORS.get(self.type, Config.WHITE)
        r = int(self.r * pulse)
        pygame.draw.circle(surf, soft(col, 0.35), (int(self.x), int(self.y)), r+5, 2)
        pygame.draw.circle(surf, col, (int(self.x), int(self.y)), r)
        pygame.draw.circle(surf, Config.WHITE, (int(self.x), int(self.y)), max(3, r//2))

    def rect(self):
        return pygame.Rect(self.x-self.r, self.y-self.r, self.r*2, self.r*2)

# ==============================================================================
# ENEMIES  (shooting ones look like mini ships)
# ==============================================================================

class Asteroid:
    def __init__(self, diff=1.0, tier=0, big=False):
        # tier rises every 5 waves up to wave 200 → much harder
        t = max(0, min(39, tier))  # wave 200 ≈ tier 39
        # aggressive curve: early mild, mid steep, late brutal
        size_mult = 1.0 + t * 0.08 + (t ** 1.15) * 0.02
        spd_mult = 1.0 + t * 0.11 + (t ** 1.1) * 0.015
        hp_mult = 1.0 + t * 0.28 + (t ** 1.2) * 0.04
        if big:
            size_mult *= 1.55
            hp_mult *= 1.85
            spd_mult *= 0.88
        self.x = random.uniform(40, Config.WIDTH-40)
        self.y = random.uniform(-70, -25)
        self.r = min(78, random.uniform(18, 36) * size_mult)
        self.vy = random.uniform(2.3, 5.0) * (0.85 + diff * 0.22) * spd_mult
        self.vx = random.uniform(-1.3, 1.3) * (1.0 + t * 0.10)
        self.rot = random.uniform(0, math.tau)
        self.spin = random.uniform(-0.08, 0.08) * (1.0 + t * 0.06)
        self.hp = int((self.r * 0.85 + 8) * hp_mult)
        self.max_hp = self.hp
        self.alive = True
        self.points = int(self.r * 1.8 * (1.0 + t * 0.2))
        self.tier = t
        self.big = big
        self.gold = (not big) and random.random() < max(0.02, 0.06 - t * 0.001)
        self.verts = []
        n = random.randint(6, 9)
        for i in range(n):
            a = i * math.tau / n + random.uniform(-0.2, 0.2)
            rad = self.r * random.uniform(0.7, 1.15)
            self.verts.append((math.cos(a)*rad, math.sin(a)*rad))
        if self.gold:
            self.color = (220, 180, 40)
            self.points = int(self.points * 2.2)
        else:
            self.color = random.choice([(140,90,60), (100,100,130), (80,60,100), (120,70,50)])
            if t >= 2:
                self.color = soft(self.color, 0.85)

    def update(self, dt, mult=1.0):
        if not self.alive: return False
        self.y += self.vy * mult * dt * 60
        self.x += self.vx * dt * 60
        self.rot += self.spin
        if self.x < -40 or self.x > Config.WIDTH+40: self.vx *= -1
        return self.y < Config.HEIGHT + 60

    def damage(self, d):
        self.hp -= d
        if self.hp <= 0:
            self.alive = False
            return True
        return False

    def draw(self, surf):
        if not self.alive: return
        pts = []
        cr, sr = math.cos(self.rot), math.sin(self.rot)
        for vx, vy in self.verts:
            pts.append((self.x + vx*cr - vy*sr, self.y + vx*sr + vy*cr))
        # outer glow for gold / big rocks
        if self.gold:
            pygame.draw.polygon(surf, soft((255, 215, 60), 0.35), pts)
        elif self.big:
            pygame.draw.polygon(surf, soft(self.color, 0.4),
                                [(p[0] + (p[0]-self.x)*0.08, p[1] + (p[1]-self.y)*0.08) for p in pts])
        # body
        pygame.draw.polygon(surf, soft(self.color, 0.75), pts)
        pygame.draw.polygon(surf, self.color, pts)
        # rim highlight
        pygame.draw.polygon(surf, soft(Config.WHITE, 0.55), pts, 2 if self.big else 1)
        # crater dots (rotated with rock)
        for i, (vx, vy) in enumerate(self.verts[::2]):
            cx = self.x + (vx * 0.45) * cr - (vy * 0.45) * sr
            cy = self.y + (vx * 0.45) * sr + (vy * 0.45) * cr
            pygame.draw.circle(surf, soft(self.color, 0.45), (int(cx), int(cy)), max(2, int(self.r * 0.12)))
        # gold shine
        if self.gold:
            pygame.draw.circle(surf, (255, 240, 150), (int(self.x - self.r * 0.2), int(self.y - self.r * 0.25)), max(3, int(self.r * 0.18)))
        if self.hp < self.max_hp:
            ratio = self.hp / self.max_hp
            bw = self.r * 1.35
            pygame.draw.rect(surf, (40, 15, 15), (self.x - bw/2, self.y - self.r - 10, bw, 4), border_radius=2)
            pygame.draw.rect(surf, Config.LIME if ratio > 0.35 else Config.ORANGE,
                             (self.x - bw/2, self.y - self.r - 10, bw * ratio, 4), border_radius=2)

    def rect(self):
        r = self.r * 0.72
        return pygame.Rect(self.x-r, self.y-r, r*2, r*2)


class MiniShip:
    """Shooting enemies now look like small ships"""
    def __init__(self, diff=1.0, kind="drone", tier=0):
        # every 5 waves until wave 200 → much harder (HP, speed, damage, fire rate)
        t = max(0, min(39, tier))
        hp_mult = 1.0 + t * 0.32 + (t ** 1.15) * 0.05
        spd_mult = 1.0 + t * 0.14 + (t ** 1.1) * 0.02
        dmg_mult = 1.0 + t * 0.22 + (t ** 1.1) * 0.03
        fire_rate_mult = max(0.28, 1.0 - t * 0.018)  # shoots a lot faster at high tiers
        pts_mult = 1.0 + t * 0.22

        self.kind = kind
        self.tier = t
        self.x = random.uniform(45, Config.WIDTH-45)
        self.y = random.uniform(-55, -15)
        self.vx = random.uniform(-1.6, 1.6) * (1.0 + t * 0.12)
        self.vy = random.uniform(1.5, 3.0) * (0.9 + diff * 0.18) * spd_mult
        self.alive = True
        self.phase = random.uniform(0, math.tau)
        self.shoot_cd = random.uniform(0.7, 1.6) * fire_rate_mult

        if kind == "drone":
            self.hp = int((18 + int(diff * 6)) * hp_mult)
            self.points = int(35 * pts_mult)
            self.w, self.h = 40, 48
            self.color = Config.MAGENTA
            self.fire_dmg = max(7, int(7 * dmg_mult))
            self.fire_spd = 5.2 * (1.0 + t * 0.08)
        elif kind == "heavy":
            self.hp = int((42 + int(diff * 10)) * hp_mult)
            self.points = int(70 * pts_mult)
            self.w, self.h = 56 + min(16, t * 2), 52 + min(14, t * 2)
            self.color = (200, 70, 90)
            self.fire_dmg = max(12, int(12 * dmg_mult))
            self.fire_spd = 4.3 * (1.0 + t * 0.07)
            self.vy *= 0.78
        elif kind == "seeker":
            self.hp = int((14 + int(diff * 5)) * hp_mult)
            self.points = int(50 * pts_mult)
            self.w, self.h = 32, 36
            self.color = Config.LIME
            self.fire_dmg = max(6, int(6 * dmg_mult))
            self.fire_spd = 6.0 * (1.0 + t * 0.10)
            side = random.choice([-1, 1])
            self.x = -30 if side < 0 else Config.WIDTH + 30
            self.y = random.uniform(90, Config.HEIGHT * 0.5)
            self.vx = side * random.uniform(2.8, 4.2) * (1.0 + t * 0.12)
        else:  # elite
            self.hp = int((55 + int(diff * 12)) * hp_mult)
            self.points = int(110 * pts_mult)
            self.w, self.h = 48 + min(14, t * 2), 56 + min(14, t * 2)
            self.color = Config.PURPLE
            self.fire_dmg = max(9, int(9 * dmg_mult))
            self.fire_spd = 5.8 * (1.0 + t * 0.09)
            self.shoot_cd = 0.55 * fire_rate_mult

        self.max_hp = self.hp
        self.fire_rate_mult = fire_rate_mult

    def update(self, dt, px, py, bullets, mult=1.0):
        if not self.alive: return False
        self.phase += dt * 3

        if self.kind == "seeker":
            dx, dy = px - self.x, py - self.y
            dist = length(dx, dy) + 0.01
            self.vx += (dx/dist) * 0.17
            self.vy += (dy/dist) * 0.17
            spd = length(self.vx, self.vy)
            maxs = 5.3 + getattr(self, "tier", 0) * 0.35
            if spd > maxs:
                self.vx = self.vx/spd * maxs
                self.vy = self.vy/spd * maxs
        else:
            if abs(self.x - px) > 12:
                self.vx += (0.035 + getattr(self, "tier", 0) * 0.006) * (1 if px > self.x else -1)
                self.vx = clamp(self.vx, -2.6 - self.tier * 0.25, 2.6 + self.tier * 0.25)
            if self.x < 20 or self.x > Config.WIDTH-20:
                self.vx *= -1

        self.y += self.vy * mult * dt * 60
        self.x += self.vx * dt * 60

        self.shoot_cd -= dt
        if self.shoot_cd <= 0 and 25 < self.y < Config.HEIGHT - 90:
            ang = angle_to(self.x, self.y, px, py)
            bullets.append(Bullet(self.x, self.y + 8,
                                  math.cos(ang)*self.fire_spd, math.sin(ang)*self.fire_spd,
                                  self.fire_dmg, Config.ORANGE, 3, False, 2.3))
            if self.kind == "elite":
                for off in (-0.28, 0.28):
                    a2 = ang + off
                    bullets.append(Bullet(self.x, self.y + 6,
                                          math.cos(a2)*self.fire_spd*0.9, math.sin(a2)*self.fire_spd*0.9,
                                          self.fire_dmg-2, Config.PINK, 2, False, 2.1))
            base_cd = random.uniform(0.9, 1.7) if self.kind != "elite" else random.uniform(0.5, 0.85)
            self.shoot_cd = base_cd * getattr(self, "fire_rate_mult", 1.0)

        return -50 < self.x < Config.WIDTH+50 and -50 < self.y < Config.HEIGHT+50

    def damage(self, d):
        self.hp -= d
        if self.hp <= 0:
            self.alive = False
            return True
        return False

    def draw(self, surf):
        if not self.alive: return
        x, y, w, h = self.x, self.y, self.w, self.h
        pulse = 0.7 + 0.3 * abs(math.sin(self.phase))
        # soft glow behind ship
        pygame.draw.circle(surf, soft(self.color, 0.25), (int(x), int(y)), int(max(w, h) * 0.42))
        # body
        body = [
            (x, y + h//2),
            (x - w*0.45, y - h*0.15),
            (x - w*0.2, y - h*0.35),
            (x - w*0.12, y - h//2),
            (x + w*0.12, y - h//2),
            (x + w*0.2, y - h*0.35),
            (x + w*0.45, y - h*0.15),
        ]
        pygame.draw.polygon(surf, soft(self.color, 0.7), body)
        pygame.draw.polygon(surf, self.color, body)
        pygame.draw.polygon(surf, Config.WHITE, body, 2)
        # wing accents
        pygame.draw.line(surf, soft(Config.WHITE, 0.5),
                         (x - w*0.18, y - h*0.1), (x - w*0.38, y + h*0.05), 2)
        pygame.draw.line(surf, soft(Config.WHITE, 0.5),
                         (x + w*0.18, y - h*0.1), (x + w*0.38, y + h*0.05), 2)
        # cockpit glass
        pygame.draw.circle(surf, soft(Config.YELLOW, 0.9), (int(x), int(y + 2)), max(3, w//8))
        pygame.draw.circle(surf, soft(Config.WHITE, 0.7), (int(x), int(y)), max(2, w//12))
        # engine glow (rear / top)
        eg = int(4 + 2 * pulse)
        pygame.draw.circle(surf, Config.ORANGE, (int(x - w*0.12), int(y - h//2 - 2)), eg)
        pygame.draw.circle(surf, Config.ORANGE, (int(x + w*0.12), int(y - h//2 - 2)), eg)
        pygame.draw.circle(surf, Config.YELLOW, (int(x - w*0.12), int(y - h//2 - 2)), max(2, eg - 2))
        pygame.draw.circle(surf, Config.YELLOW, (int(x + w*0.12), int(y - h//2 - 2)), max(2, eg - 2))
        # elite extra stripe
        if self.kind == "elite":
            pygame.draw.line(surf, Config.PINK, (x - w*0.15, y), (x + w*0.15, y), 2)
        # small HP bar when damaged
        if self.hp < self.max_hp:
            ratio = self.hp / self.max_hp
            bw = w * 0.7
            pygame.draw.rect(surf, (40, 15, 15), (x - bw/2, y - h//2 - 10, bw, 3), border_radius=1)
            pygame.draw.rect(surf, Config.LIME if ratio > 0.4 else Config.RED,
                             (x - bw/2, y - h//2 - 10, bw * ratio, 3), border_radius=1)

    def rect(self):
        return pygame.Rect(self.x - self.w//2, self.y - self.h//2, self.w, self.h)


class Boss:
    def __init__(self, wave):
        self.x = Config.WIDTH // 2
        self.y = -90
        self.target_y = 150
        # brutal boss curve toward wave 200
        w = max(1, min(200, wave))
        self.hp = int(180 + w * 55 + (w ** 1.25) * 8)
        self.max_hp = self.hp
        self.alive = True
        self.phase = 1
        self.timer = 0
        self.shoot_cd = 0
        self.points = 500 + w * 110
        self.w, self.h = 100 + min(40, w // 5), 75 + min(30, w // 6)
        self.entered = False
        self.color = Config.PURPLE
        self.wave = w

    def update(self, dt, px, py, bullets, mult=1.0):
        if not self.alive: return False
        self.timer += dt
        if not self.entered:
            self.y += 2.0 * dt * 60
            if self.y >= self.target_y:
                self.y = self.target_y
                self.entered = True
            return True
        self.x += math.sin(self.timer * 1.25) * 3.2 * dt * 60
        self.x = clamp(self.x, 70, Config.WIDTH-70)
        self.shoot_cd -= dt
        if self.shoot_cd <= 0:
            if self.phase == 1:
                for off in (-0.4, 0, 0.4):
                    a = math.pi/2 + off
                    bullets.append(Bullet(self.x, self.y+35, math.cos(a)*4.6, math.sin(a)*4.6,
                                          11, Config.MAGENTA, 4, False, 3.0))
                self.shoot_cd = 1.05
            else:
                for i in range(5):
                    a = angle_to(self.x, self.y, px, py) + (i-2)*0.2
                    bullets.append(Bullet(self.x, self.y+28, math.cos(a)*5.4, math.sin(a)*5.4,
                                          9, Config.RED, 3, False, 2.7))
                self.shoot_cd = 0.7
        if self.hp < self.max_hp * 0.4:
            self.phase = 2
        return True

    def damage(self, d):
        self.hp -= d
        if self.hp <= 0:
            self.alive = False
            return True
        return False

    def draw(self, surf):
        if not self.alive: return
        x, y, w, h = self.x, self.y, self.w, self.h
        pulse = 0.75 + 0.25 * abs(math.sin(self.timer * 3))
        phase_col = Config.RED if self.phase == 2 else Config.PURPLE
        # outer threat glow
        pygame.draw.circle(surf, soft(phase_col, 0.2), (int(x), int(y)), int(w * 0.7 * pulse))
        # main hull
        pts = [
            (x, y + h//2 + 8),
            (x - w*0.55, y + 5),
            (x - w*0.4, y - h*0.35),
            (x - w*0.15, y - h//2),
            (x + w*0.15, y - h//2),
            (x + w*0.4, y - h*0.35),
            (x + w*0.55, y + 5),
        ]
        pygame.draw.polygon(surf, soft(phase_col, 0.65), pts)
        pygame.draw.polygon(surf, phase_col, pts)
        pygame.draw.polygon(surf, Config.WHITE, pts, 2)
        # side wings
        wing_l = [(x - w*0.35, y), (x - w*0.75, y + 10), (x - w*0.4, y + 22)]
        wing_r = [(x + w*0.35, y), (x + w*0.75, y + 10), (x + w*0.4, y + 22)]
        pygame.draw.polygon(surf, soft(phase_col, 0.8), wing_l)
        pygame.draw.polygon(surf, soft(phase_col, 0.8), wing_r)
        pygame.draw.polygon(surf, Config.WHITE, wing_l, 1)
        pygame.draw.polygon(surf, Config.WHITE, wing_r, 1)
        # core reactor
        core = Config.RED if self.phase == 2 else Config.CYAN
        pygame.draw.circle(surf, soft(core, 0.4), (int(x), int(y)), int(22 * pulse))
        pygame.draw.circle(surf, core, (int(x), int(y)), 16)
        pygame.draw.circle(surf, Config.WHITE, (int(x), int(y)), 7)
        # engine exhausts
        for ox in (-w*0.2, 0, w*0.2):
            pygame.draw.circle(surf, Config.ORANGE, (int(x + ox), int(y - h//2 - 4)), int(5 + 2 * pulse))
            pygame.draw.circle(surf, Config.YELLOW, (int(x + ox), int(y - h//2 - 4)), 3)
        # phase 2 warning ring
        if self.phase == 2:
            pygame.draw.circle(surf, soft(Config.RED, 0.5), (int(x), int(y)), int(40 + 6 * pulse), 2)
        # HP bar (top, clear)
        bw = min(220, Config.WIDTH - 80)
        ratio = max(0, self.hp / self.max_hp)
        bx = Config.WIDTH // 2 - bw // 2
        by = 58
        pygame.draw.rect(surf, (30, 10, 30), (bx - 2, by - 2, bw + 4, 16), border_radius=5)
        pygame.draw.rect(surf, (50, 20, 50), (bx, by, bw, 12), border_radius=4)
        bar_col = Config.MAGENTA if self.phase == 1 else Config.RED
        pygame.draw.rect(surf, bar_col, (bx, by, int(bw * ratio), 12), border_radius=4)
        pygame.draw.rect(surf, Config.WHITE, (bx, by, bw, 12), 1, border_radius=4)

    def rect(self):
        return pygame.Rect(self.x - self.w//2 + 10, self.y - self.h//2 + 8, self.w-20, self.h-16)

# ==============================================================================
# PLAYER  (4x larger ship)
# ==============================================================================

class Player:
    def __init__(self, ship_data, upgrades):
        self.ship = ship_data
        self.upgrades = upgrades  # dict of 5 types
        self.x = Config.WIDTH // 2
        self.y = Config.HEIGHT - 180
        self.vx = 0.0
        self.vy = 0.0

        # Reasonable size for mobile (was too big before)
        self.w = 56
        self.h = 70

        # base from ship + upgrades
        eng = ship_data["engine"] + upgrades.get("engine", 0)
        wep = ship_data["weapon"] + upgrades.get("weapon", 0)
        arm = ship_data["armor"] + upgrades.get("armor", 0)
        ene = ship_data["energy"] + upgrades.get("energy", 0)
        spe = ship_data["special"] + upgrades.get("special", 0)

        self.speed_mult = 1.0 + eng * 0.11
        self.base_fire = max(0.06, 0.20 - wep * 0.015)
        self.bullet_dmg = 10 + wep * 3 + spe
        self.bullet_spd = 10.5 + wep * 0.4
        self.max_hp = 90 + arm * 18
        self.hp = self.max_hp
        self.max_energy = 90 + ene * 16
        self.energy = self.max_energy
        self.special_level = spe

        self.invuln = 0.0
        self.boosting = False
        self.fire_cd = 0.0
        self.shield_t = 0.0
        self.rapid_t = 0.0
        self.magnet_t = 0.0
        self.slowmo_t = 0.0
        self.surround_t = 0.0   # NEW powerup
        self.combo = 0
        self.combo_t = 0.0
        self.score_mult = 1.0
        self.color = ship_data["color"]

    def update(self, dt, keys, touch_x, particles, touch_y=None):
        # Horizontal
        target_x = 0.0
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            target_x = -Config.SHIP_BASE_SPEED * self.speed_mult
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            target_x = Config.SHIP_BASE_SPEED * self.speed_mult

        # Vertical (forward / backward)
        target_y = 0.0
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            target_y = -Config.SHIP_VERT_SPEED * self.speed_mult   # move up (forward)
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            target_y = Config.SHIP_VERT_SPEED * self.speed_mult    # move down (backward)

        # Touch: horizontal follow + vertical follow
        if touch_x is not None:
            dx = touch_x - self.x
            target_x = clamp(dx * 0.22, -Config.SHIP_BASE_SPEED*1.35*self.speed_mult,
                             Config.SHIP_BASE_SPEED*1.35*self.speed_mult)
        if touch_y is not None:
            dy = touch_y - self.y
            target_y = clamp(dy * 0.18, -Config.SHIP_VERT_SPEED*1.3*self.speed_mult,
                             Config.SHIP_VERT_SPEED*1.3*self.speed_mult)

        # Boost (Space only now)
        self.boosting = keys[pygame.K_SPACE] and self.energy > 3
        if self.boosting:
            self.energy -= 24 * dt
            target_x *= Config.SHIP_BOOST_MULT
            target_y *= Config.SHIP_BOOST_MULT
            particles.trail(self.x, self.y + self.h//2 + 6, Config.YELLOW, True)
        else:
            self.energy = min(self.max_energy, self.energy + 13 * dt)
            if abs(self.vx) > 1.2 or abs(self.vy) > 1.2:
                particles.trail(self.x, self.y + self.h//2 + 6, self.color, False)

        # Apply horizontal
        self.vx += (target_x - self.vx) * Config.ACCEL
        self.vx *= Config.FRICTION if abs(target_x) < 0.1 else 0.95
        self.x += self.vx * dt * 60
        self.x = clamp(self.x, self.w//2 + 8, Config.WIDTH - self.w//2 - 8)

        # Apply vertical
        self.vy += (target_y - self.vy) * Config.ACCEL
        self.vy *= Config.FRICTION if abs(target_y) < 0.1 else 0.95
        self.y += self.vy * dt * 60
        # keep ship in playable area (not too high, not below bottom)
        self.y = clamp(self.y, self.h//2 + 40, Config.HEIGHT - self.h//2 - 20)

        for t in ("invuln", "shield_t", "rapid_t", "magnet_t", "slowmo_t", "surround_t", "fire_cd", "combo_t"):
            setattr(self, t, max(0.0, getattr(self, t) - dt))
        if self.combo_t <= 0:
            self.combo = 0
            self.score_mult = 1.0

    def try_shoot(self, bullets):
        rate = self.base_fire * (0.42 if self.rapid_t > 0 else 1.0)
        if self.fire_cd > 0:
            return False
        self.fire_cd = rate
        dmg = self.bullet_dmg
        spd = self.bullet_spd
        col = self.color

        # main forward
        bullets.append(Bullet(self.x, self.y - self.h//2, 0, -spd, dmg, col, 4))

        # side shots based on weapon/special
        if self.ship["weapon"] + self.upgrades.get("weapon", 0) >= 2:
            bullets.append(Bullet(self.x-18, self.y - self.h//3, -1.5, -spd*0.95, dmg*0.7, col, 3))
            bullets.append(Bullet(self.x+18, self.y - self.h//3, 1.5, -spd*0.95, dmg*0.7, col, 3))

        # SURROUND powerup: fire in all directions
        if self.surround_t > 0:
            for i in range(8):
                a = i * math.tau / 8
                bullets.append(Bullet(self.x, self.y,
                                      math.cos(a)*spd*0.85, math.sin(a)*spd*0.85,
                                      dmg*0.65, (255,180,255), 3, True, 1.6))

        # high special ships get rear/diagonal shots
        if self.special_level >= 3 and self.surround_t <= 0:
            bullets.append(Bullet(self.x-22, self.y, -3.5, -spd*0.6, dmg*0.5, col, 2))
            bullets.append(Bullet(self.x+22, self.y, 3.5, -spd*0.6, dmg*0.5, col, 2))
        return True

    def hit(self, dmg, particles):
        """Returns: 0 blocked, 1 damaged, 2 dead"""
        if self.invuln > 0 or self.shield_t > 0:
            if self.shield_t > 0:
                particles.emit(self.x, self.y, Config.CYAN, 6, 4, 0.35, 2.5)
            return 0
        self.hp -= dmg
        self.invuln = 1.0
        particles.explosion(self.x, self.y, Config.MAGENTA, 0.7)
        self.combo = 0
        self.score_mult = 1.0
        return 2 if self.hp <= 0 else 1

    def add_combo(self, pts):
        self.combo += 1
        self.combo_t = 2.1
        self.score_mult = 1.0 + min(2.8, self.combo * 0.09)
        return int(pts * self.score_mult)

    def power(self, ptype, particles):
        if ptype == "shield":
            self.shield_t = 6.5
            particles.emit(self.x, self.y, Config.CYAN, 14, 3.5, 0.45)
        elif ptype == "rapid":
            self.rapid_t = 7.0
        elif ptype == "magnet":
            self.magnet_t = 8.0
        elif ptype == "slowmo":
            self.slowmo_t = 5.0
        elif ptype == "heal":
            self.hp = min(self.max_hp, self.hp + 40)
            particles.emit(self.x, self.y, Config.LIME, 12, 3, 0.4)
        elif ptype == "bomb":
            return "bomb"
        elif ptype == "surround":
            self.surround_t = 8.5
            particles.emit(self.x, self.y, (255,180,255), 16, 4, 0.5)
        elif ptype == "coin":
            particles.emit(self.x, self.y, (255, 215, 60), 10, 3, 0.4)
            return "coin"
        return None

    def draw(self, surf):
        if self.invuln > 0 and int(self.invuln * 10) % 2 == 0:
            return
        col = bright(self.color, 35) if self.shield_t > 0 else self.color
        x, y, w, h = self.x, self.y, self.w, self.h

        # Main body (sleek fighter shape)
        body = [
            (x, y - h//2),                    # nose
            (x - w*0.18, y - h*0.15),
            (x - w*0.42, y + h*0.35),          # left wing tip
            (x - w*0.22, y + h*0.15),
            (x - w*0.12, y + h//2),            # left rear
            (x + w*0.12, y + h//2),            # right rear
            (x + w*0.22, y + h*0.15),
            (x + w*0.42, y + h*0.35),          # right wing tip
            (x + w*0.18, y - h*0.15),
        ]
        pygame.draw.polygon(surf, col, body)
        pygame.draw.polygon(surf, Config.WHITE, body, 2)

        # Inner body / fuselage
        inner = [
            (x, y - h*0.35),
            (x - w*0.12, y + h*0.25),
            (x + w*0.12, y + h*0.25),
        ]
        pygame.draw.polygon(surf, soft(col, 0.65), inner)

        # Cockpit glass
        pygame.draw.ellipse(surf, soft(Config.WHITE, 0.85),
                            (x - 8, y - h*0.28, 16, 18))
        pygame.draw.ellipse(surf, soft(col, 0.5),
                            (x - 5, y - h*0.24, 10, 12))

        # Wing stripes
        pygame.draw.line(surf, soft(Config.WHITE, 0.5),
                         (x - w*0.15, y - 5), (x - w*0.35, y + h*0.25), 2)
        pygame.draw.line(surf, soft(Config.WHITE, 0.5),
                         (x + w*0.15, y - 5), (x + w*0.35, y + h*0.25), 2)

        # Engine nozzles
        pygame.draw.rect(surf, soft(col, 0.4), (x - 14, y + h//2 - 4, 10, 8), border_radius=2)
        pygame.draw.rect(surf, soft(col, 0.4), (x + 4, y + h//2 - 4, 10, 8), border_radius=2)

        # Engine glow
        if self.boosting:
            pygame.draw.circle(surf, Config.YELLOW, (int(x - 9), int(y + h//2 + 8)), 7)
            pygame.draw.circle(surf, Config.ORANGE, (int(x + 9), int(y + h//2 + 8)), 7)
            pygame.draw.circle(surf, Config.WHITE, (int(x - 9), int(y + h//2 + 8)), 3)
            pygame.draw.circle(surf, Config.WHITE, (int(x + 9), int(y + h//2 + 8)), 3)
        else:
            pygame.draw.circle(surf, soft(Config.CYAN, 0.6), (int(x - 9), int(y + h//2 + 5)), 4)
            pygame.draw.circle(surf, soft(Config.CYAN, 0.6), (int(x + 9), int(y + h//2 + 5)), 4)

        # Shield ring
        if self.shield_t > 0:
            pulse = 0.75 + 0.25 * math.sin(pygame.time.get_ticks() * 0.012)
            pygame.draw.circle(surf, soft(Config.CYAN, 0.35), (int(x), int(y)), int(42 * pulse), 2)

        # Surround ring
        if self.surround_t > 0:
            pygame.draw.circle(surf, soft((255, 180, 255), 0.45), (int(x), int(y)), 38, 2)

    def rect(self):
        return pygame.Rect(self.x - self.w*0.3, self.y - self.h*0.32, self.w*0.6, self.h*0.68)

# ==============================================================================
# SAVE
# ==============================================================================

class Save:
    def __init__(self):
        self.path = Config.SAVE_FILE
        self.data = {
            "high_score": 0,
            "credits": 0,
            "owned_ships": [0],
            "selected_ship": 0,
            "upgrades": {"engine": 0, "weapon": 0, "armor": 0, "energy": 0, "special": 0},
            "total_kills": 0,
            "total_runs": 0,
            "sfx_vol": 0.7,
            "music_vol": 0.45,
            "gfx_quality": "AUTO",  # AUTO | LOW | MED | HIGH | ULTRA
        }
        self.load()

    def load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, "r") as f:
                    d = json.load(f)
                    self.data.update(d)
        except Exception:
            pass

    def save(self):
        try:
            with open(self.path, "w") as f:
                json.dump(self.data, f)
        except Exception:
            pass

    def add_run(self, score, kills):
        self.data["total_runs"] += 1
        self.data["total_kills"] += kills
        if score > self.data["high_score"]:
            self.data["high_score"] = score
        # leaner rewards — ships/upgrades stay a long-term goal
        earned = score // 6 + kills * 1
        self.data["credits"] += earned
        self.save()
        return earned

# ==============================================================================
# UI
# ==============================================================================

class UI:
    def __init__(self):
        self.xl = pygame.font.SysFont("Arial", 48, bold=True)
        self.lg = pygame.font.SysFont("Arial", 36, bold=True)
        self.md = pygame.font.SysFont("Arial", 28, bold=True)
        self.sm = pygame.font.SysFont("Arial", 22)
        self.xs = pygame.font.SysFont("Arial", 18)

    def text(self, surf, t, font, col, x, y, center=False):
        img = font.render(str(t), True, col)
        r = img.get_rect()
        if center: r.center = (x, y)
        else: r.topleft = (x, y)
        surf.blit(img, r)
        return r

    def bar(self, surf, x, y, w, h, ratio, col, bg=(35,35,55)):
        ratio = clamp(ratio, 0, 1)
        pygame.draw.rect(surf, bg, (x, y, w, h), border_radius=4)
        if ratio > 0:
            pygame.draw.rect(surf, col, (x, y, int(w*ratio), h), border_radius=4)
        pygame.draw.rect(surf, soft(Config.WHITE, 0.25), (x, y, w, h), 1, border_radius=4)

    def button(self, surf, label, x, y, w, h, color=Config.CYAN, text_col=Config.WHITE):
        """Large touch-friendly button. Returns the rect for hit testing."""
        pygame.draw.rect(surf, soft(color, 0.22), (x, y, w, h), border_radius=14)
        pygame.draw.rect(surf, color, (x, y, w, h), 3, border_radius=14)
        self.text(surf, label, self.md, text_col, x + w // 2, y + h // 2, center=True)
        return pygame.Rect(x, y, w, h)

# ==============================================================================
# GAME
# ==============================================================================

class Game:
    def __init__(self):
        pygame.init()
        # Pydroid-safe display
        info = pygame.display.Info()
        w = int(getattr(info, "current_w", 0) or 0)
        h = int(getattr(info, "current_h", 0) or 0)
        if w < 300 or h < 400:
            w, h = 480, 800
        self.screen = None
        for args in (
            ((w, h), pygame.FULLSCREEN),
            ((w, h), 0),
            ((480, 800), 0),
        ):
            try:
                self.screen = pygame.display.set_mode(*args)
                if self.screen is not None:
                    break
            except Exception:
                self.screen = None
        if self.screen is None:
            self.screen = pygame.display.set_mode((480, 800))

        Config.WIDTH, Config.HEIGHT = self.screen.get_size()
        if Config.WIDTH < 300 or Config.HEIGHT < 400:
            Config.WIDTH, Config.HEIGHT = 480, 800
            try:
                self.screen = pygame.display.set_mode((Config.WIDTH, Config.HEIGHT))
            except Exception:
                pass

        pygame.display.set_caption(Config.TITLE)
        self.clock = pygame.time.Clock()
        self.running = True
        self.frame_ms = 16.0
        self.quality = 1.0
        self.device_tier = "MED"

        # --- Loading screen: detect power + load assets step by step ---
        self._run_loading_screen()

        self.state = "menu"  # menu, shop, hangar, play, pause, over, settings, stop_confirm, countdown
        self.player = None
        self.asteroids = []
        self.enemies = []
        self.bullets = []
        self.powerups = []
        self.boss = None
        self.score = 0
        self.kills = 0
        self.wave = 1
        self.diff = 1.0
        self.spawn_t = 0.4
        self.wave_t = 0.0
        self.touch_x = None
        self.touch_y = None
        self.shake = 0.0
        self.flash = 0.0
        self.msg = ""
        self.msg_t = 0.0
        self.credits_earned = 0
        self.run_credits = 0  # credits collected during this run (coins)
        self.event_t = 0.0
        self.event_name = ""
        self.shop_index = 0
        self.hangar_index = 0
        # STOP button rect (set in draw_hud) — top of screen
        self.stop_rect = pygame.Rect(0, 0, 1, 1)
        self.continue_rect = pygame.Rect(0, 0, 1, 1)
        self.exit_rect = pygame.Rect(0, 0, 1, 1)
        self.countdown_end = 0.0  # wall-clock end time for exact 3s countdown
        self.countdown_last_beep = 0
        try:
            self.audio.play_music("menu_loop")
        except Exception:
            pass

    def _draw_loading(self, progress, title, detail=""):
        """progress: 0.0 .. 1.0"""
        sc = self.screen
        W, H = Config.WIDTH, Config.HEIGHT
        sc.fill(Config.BLACK)
        # soft top glow
        for i in range(8):
            pygame.draw.rect(sc, soft(Config.CYAN, 0.03 + i * 0.01),
                             (0, i * 6, W, 90 - i * 6))
        # title
        try:
            font_lg = pygame.font.SysFont("Arial", 36, bold=True)
            font_md = pygame.font.SysFont("Arial", 22, bold=True)
            font_sm = pygame.font.SysFont("Arial", 18)
        except Exception:
            font_lg = font_md = font_sm = pygame.font.Font(None, 28)

        t1 = font_lg.render("NEBULA RUNNER", True, Config.CYAN)
        sc.blit(t1, t1.get_rect(center=(W // 2, H * 0.28)))
        t2 = font_md.render("QUANTUM EDITION", True, Config.MAGENTA)
        sc.blit(t2, t2.get_rect(center=(W // 2, H * 0.28 + 42)))

        # spinning ring
        cx, cy = W // 2, int(H * 0.48)
        ang = time.time() * 4.0
        for i in range(12):
            a = ang + i * (math.tau / 12)
            r = 28 + (i % 3) * 2
            x = int(cx + math.cos(a) * r)
            y = int(cy + math.sin(a) * r)
            col = Config.CYAN if i % 2 == 0 else Config.MAGENTA
            pygame.draw.circle(sc, col, (x, y), 3 if i % 3 else 4)

        # progress bar
        bw = min(320, W - 60)
        bx = (W - bw) // 2
        by = int(H * 0.62)
        pygame.draw.rect(sc, (30, 30, 50), (bx, by, bw, 18), border_radius=9)
        fill = int(bw * clamp(progress, 0, 1))
        if fill > 0:
            pygame.draw.rect(sc, Config.CYAN, (bx, by, fill, 18), border_radius=9)
        pygame.draw.rect(sc, soft(Config.WHITE, 0.4), (bx, by, bw, 18), 2, border_radius=9)

        pct = font_sm.render(f"{int(clamp(progress, 0, 1) * 100)}%", True, Config.WHITE)
        sc.blit(pct, pct.get_rect(center=(W // 2, by + 36)))

        st = font_sm.render(str(title), True, Config.YELLOW)
        sc.blit(st, st.get_rect(center=(W // 2, by + 60)))
        if detail:
            d = font_sm.render(str(detail), True, Config.GRAY)
            sc.blit(d, d.get_rect(center=(W // 2, by + 84)))

        pygame.display.flip()
        # pump events so Android doesn't think we froze
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)

    def _benchmark_device(self):
        """Quick CPU/draw test → score 0..1 (higher = stronger phone)."""
        self._draw_loading(0.05, "Detecting device...", "Running speed test")
        t0 = time.time()
        # CPU math loop
        x = 0.0
        n = 80000
        for i in range(n):
            x += math.sin(i * 0.001) * math.cos(i * 0.0007)
        cpu_ms = (time.time() - t0) * 1000.0

        self._draw_loading(0.15, "Detecting device...", "Graphics test")
        t1 = time.time()
        # simple draw stress (small, fixed iterations)
        surf = self.screen
        for i in range(40):
            for j in range(30):
                pygame.draw.circle(surf, (20 + j * 4, 10, 40 + i), (20 + j * 12, 40 + i * 8), 3)
            if i % 8 == 0:
                pygame.display.flip()
        draw_ms = (time.time() - t1) * 1000.0

        # Normalize: strong phone ~ low ms
        # cpu: 15ms great, 120ms weak | draw: 20ms great, 200ms weak
        cpu_score = clamp(1.0 - (cpu_ms - 15) / 120.0, 0.0, 1.0)
        draw_score = clamp(1.0 - (draw_ms - 20) / 200.0, 0.0, 1.0)
        # slight boost for higher resolution (usually stronger SoC)
        res_bonus = clamp((Config.WIDTH * Config.HEIGHT) / (1080 * 1920), 0.0, 0.15)
        score = clamp(cpu_score * 0.45 + draw_score * 0.45 + res_bonus, 0.0, 1.0)
        return score, cpu_ms, draw_ms

    def _tier_from_score(self, score):
        if score >= 0.78:
            return "ULTRA"
        if score >= 0.55:
            return "HIGH"
        if score >= 0.32:
            return "MED"
        return "LOW"

    def _apply_quality(self, score, force_name=None):
        """Apply quality tier. force_name overrides auto score (LOW/MED/HIGH/ULTRA)."""
        name = force_name if force_name in ("LOW", "MED", "HIGH", "ULTRA") else self._tier_from_score(score)

        if name == "ULTRA":
            fps = 60
            particles, asteroids, enemies, bullets = 280, 20, 16, 70
            star_layers, star_base = 5, 32
            glow, twinkle = True, True
        elif name == "HIGH":
            fps = 60
            particles, asteroids, enemies, bullets = 200, 16, 14, 55
            star_layers, star_base = 5, 26
            glow, twinkle = True, True
        elif name == "MED":
            fps = 55
            particles, asteroids, enemies, bullets = 120, 12, 11, 40
            star_layers, star_base = 4, 18
            glow, twinkle = True, False
        else:
            name = "LOW"
            fps = 45
            particles, asteroids, enemies, bullets = 60, 9, 8, 28
            star_layers, star_base = 3, 12
            glow, twinkle = False, False

        Config.QUALITY_NAME = name
        Config.QUALITY_SCORE = score
        Config.FPS = fps
        Config.MAX_PARTICLES = particles
        Config.MAX_ASTEROIDS = asteroids
        Config.MAX_ENEMIES = enemies
        Config.MAX_BULLETS = bullets
        Config.STAR_LAYERS = star_layers
        Config.STAR_BASE = star_base
        Config.FX_GLOW = glow
        Config.FX_TWINKLE = twinkle
        self.device_tier = name
        self.quality = 1.0 if name in ("HIGH", "ULTRA") else (0.75 if name == "MED" else 0.5)
        return name

    def _set_gfx_quality(self, choice):
        """choice: AUTO | LOW | MED | HIGH | ULTRA — save and apply live."""
        choice = str(choice).upper()
        if choice not in ("AUTO", "LOW", "MED", "HIGH", "ULTRA"):
            choice = "AUTO"
        self.save.data["gfx_quality"] = choice
        self.save.save()
        if choice == "AUTO":
            score = getattr(self, "_bench_score", Config.QUALITY_SCORE)
            self._apply_quality(score)
        else:
            self._apply_quality(Config.QUALITY_SCORE, force_name=choice)
        # rebuild stars / particle budget to match
        try:
            self.particles.limit = Config.MAX_PARTICLES
            if len(self.particles.parts) > self.particles.limit:
                self.particles.parts = self.particles.parts[-self.particles.limit:]
            self.stars = StarField()
        except Exception:
            pass
        self.audio.play_sfx("click")

    def _mute_audio_stub(self):
        self.audio = AudioManager.__new__(AudioManager)
        self.audio.enabled = False
        self.audio.sfx_vol = 0.7
        self.audio.music_vol = 0.45
        self.audio.sounds = {}
        self.audio.music_channel = None
        self.audio.current_music = None
        self.audio.play_sfx = lambda *a, **k: None
        self.audio.play_music = lambda *a, **k: None
        self.audio.stop_music = lambda *a, **k: None
        self.audio.set_sfx_vol = lambda *a, **k: None
        self.audio.set_music_vol = lambda *a, **k: None

    def _run_loading_screen(self):
        """Full loading pipeline with progress UI."""
        self._draw_loading(0.0, "Starting...", "")

        score, cpu_ms, draw_ms = self._benchmark_device()
        self._bench_score = score

        self._draw_loading(0.30, "Loading save data...", "")
        self.save = Save()
        pref = str(self.save.data.get("gfx_quality", "AUTO")).upper()
        if pref in ("LOW", "MED", "HIGH", "ULTRA"):
            tier = self._apply_quality(score, force_name=pref)
            detail = f"Saved: {pref}"
        else:
            tier = self._apply_quality(score)
            detail = f"Auto {score:.0%}  CPU {cpu_ms:.0f}ms"
        self._draw_loading(0.38, f"Quality: {tier}", detail)

        self._draw_loading(0.45, "Loading UI...", tier)
        self.ui = UI()

        self._draw_loading(0.55, "Loading audio...", tier)
        try:
            self.audio = AudioManager()
            self.audio.set_sfx_vol(float(self.save.data.get("sfx_vol", 0.7)))
            self.audio.set_music_vol(float(self.save.data.get("music_vol", 0.45)))
        except Exception:
            self._mute_audio_stub()

        self._draw_loading(0.75, "Building starfield...", f"{Config.STAR_LAYERS} layers")
        self.particles = ParticleSystem(limit=Config.MAX_PARTICLES)
        self.stars = StarField()

        self._draw_loading(0.92, "Almost ready...", tier)
        self._draw_loading(1.0, "Ready!", f"{tier} graphics")
        time.sleep(0.35)

    def current_ship(self):
        sid = self.save.data["selected_ship"]
        for s in SHIPS:
            if s["id"] == sid:
                return s
        return SHIPS[0]

    def reset_run(self):
        ship = self.current_ship()
        self.player = Player(ship, self.save.data["upgrades"].copy())
        self.asteroids.clear()
        self.enemies.clear()
        self.bullets.clear()
        self.powerups.clear()
        self.boss = None
        self.particles.clear()
        self.score = 0
        self.kills = 0
        self.wave = 1
        self.diff = 1.0
        self.spawn_t = 0.5
        self.wave_t = 0.0
        self.shake = self.flash = 0.0
        self.msg = ""
        self.msg_t = 0.0
        self.run_credits = 0
        self.event_t = 12.0
        self.event_name = ""

    def abandon_run(self):
        """Leave to menu without saving score or credits."""
        self.audio.play_music("menu_loop")
        self.state = "menu"
        self.score = 0
        self.kills = 0
        self.run_credits = 0
        self.credits_earned = 0
        self.boss = None
        self.asteroids.clear()
        self.enemies.clear()
        self.bullets.clear()
        self.powerups.clear()
        self.particles.clear()

    def danger_tier(self):
        """Every 5 waves until wave 200 the danger tier rises (cap tier 39)."""
        w = min(200, max(1, self.wave))
        return max(0, (w - 1) // 5)

    def trigger_event(self):
        """Random mid-run events for variety"""
        tier = self.danger_tier()
        pool = [
            "meteor", "swarm", "treasure", "calm", "elite_rush",
            "shield_rain", "coin_rain", "big_rocks", "twin_strike"
        ]
        # higher tiers skew toward harder events
        if tier >= 1:
            pool += ["meteor", "swarm", "elite_rush", "big_rocks"]
        if tier >= 2:
            pool += ["elite_rush", "twin_strike", "swarm"]
        ev = random.choice(pool)
        self.event_name = ev
        if ev == "meteor":
            self.show_msg("METEOR SHOWER!", 2.0)
            n = 6 + min(4, tier)
            for _ in range(n):
                self.asteroids.append(Asteroid(self.diff + 0.3, tier=tier))
        elif ev == "swarm":
            self.show_msg("ENEMY SWARM!", 2.0)
            n = 4 + min(3, tier)
            for _ in range(n):
                self.enemies.append(MiniShip(self.diff, random.choice(["drone", "seeker"]), tier=tier))
        elif ev == "treasure":
            self.show_msg("TREASURE DROP!", 2.0)
            for _ in range(3 + min(2, tier)):
                self.powerups.append(PowerUp(
                    random.uniform(40, Config.WIDTH-40),
                    random.uniform(-80, -20),
                    "coin"
                ))
        elif ev == "calm":
            self.show_msg("SAFE ZONE +HEAL", 2.0)
            if self.player:
                heal = 25 + tier * 5
                self.player.hp = min(self.player.max_hp, self.player.hp + heal)
                self.player.energy = min(self.player.max_energy, self.player.energy + 30)
        elif ev == "elite_rush":
            self.show_msg("ELITE RUSH!", 2.0)
            self.enemies.append(MiniShip(self.diff + 0.5, "elite", tier=tier))
            self.enemies.append(MiniShip(self.diff + 0.5, "heavy", tier=tier))
            if tier >= 2:
                self.enemies.append(MiniShip(self.diff + 0.4, "seeker", tier=tier))
        elif ev == "shield_rain":
            self.show_msg("SHIELD RAIN!", 2.0)
            for _ in range(2):
                self.powerups.append(PowerUp(
                    random.uniform(50, Config.WIDTH-50), -25,
                    random.choice(["shield", "heal", "surround"])
                ))
        elif ev == "coin_rain":
            self.show_msg("COIN RAIN!", 2.0)
            for _ in range(4 + tier):
                self.powerups.append(PowerUp(
                    random.uniform(40, Config.WIDTH-40),
                    random.uniform(-100, -20),
                    "coin"
                ))
        elif ev == "big_rocks":
            self.show_msg("MEGA ASTEROIDS!", 2.0)
            for _ in range(3 + min(2, tier)):
                self.asteroids.append(Asteroid(self.diff + 0.4, tier=tier, big=True))
        elif ev == "twin_strike":
            self.show_msg("TWIN STRIKE!", 2.0)
            for _ in range(2):
                self.enemies.append(MiniShip(self.diff + 0.3, "elite", tier=tier))
            self.enemies.append(MiniShip(self.diff + 0.2, "heavy", tier=tier))

    def show_msg(self, t, d=1.8):
        self.msg = t
        self.msg_t = d

    def spawn(self):
        if self.boss: return
        tier = self.danger_tier()
        # dynamic caps: more rocks/enemies as tiers climb toward wave 200
        max_ast = min(28, Config.MAX_ASTEROIDS + tier // 2)
        max_en = min(24, Config.MAX_ENEMIES + tier // 3)
        r = random.random()
        # higher tiers: more heavies/elites/big rocks
        if r < 0.42 and len(self.asteroids) < max_ast:
            big = tier >= 1 and random.random() < min(0.45, 0.08 + tier * 0.012)
            self.asteroids.append(Asteroid(self.diff, tier=tier, big=big))
        elif r < 0.62 and len(self.enemies) < max_en:
            self.enemies.append(MiniShip(self.diff, "drone", tier=tier))
        elif r < 0.74 and len(self.enemies) < max_en:
            self.enemies.append(MiniShip(self.diff, "seeker", tier=tier))
        elif r < 0.88 and len(self.enemies) < max_en:
            kind = "heavy" if random.random() < min(0.7, 0.35 + tier * 0.01) else "drone"
            self.enemies.append(MiniShip(self.diff, kind, tier=tier))
        elif len(self.enemies) < max_en:
            self.enemies.append(MiniShip(self.diff, "elite", tier=tier))
        # chance to spawn an extra rock at high tiers
        if tier >= 8 and random.random() < min(0.35, tier * 0.008) and len(self.asteroids) < max_ast:
            self.asteroids.append(Asteroid(self.diff, tier=tier, big=(random.random() < 0.25)))

    def bomb(self):
        for a in self.asteroids:
            if a.alive:
                a.alive = False
                self.particles.explosion(a.x, a.y, Config.ORANGE, 0.75)
                self.score += self.player.add_combo(a.points)
                self.kills += 1
        for e in self.enemies:
            if e.alive:
                e.alive = False
                self.particles.explosion(e.x, e.y, Config.ORANGE, 0.85)
                self.score += self.player.add_combo(e.points)
                self.kills += 1
        self.asteroids = [a for a in self.asteroids if a.alive]
        self.enemies = [e for e in self.enemies if e.alive]
        self.flash = 0.3
        self.shake = 0.35
        self.audio.play_sfx("bomb")
        self.show_msg("QUANTUM BOMB!", 1.4)

    def events(self):
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                self.running = False
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    if self.state == "play": self.state = "pause"
                    elif self.state == "pause": self.state = "play"
                    elif self.state == "stop_confirm": self.state = "play"
                    elif self.state in ("shop", "hangar", "settings"): self.state = "menu"
                    else: self.running = False
                if self.state == "menu":
                    if e.key in (pygame.K_SPACE, pygame.K_RETURN):
                        self.reset_run(); self.state = "play"
                    elif e.key == pygame.K_s: self.state = "shop"
                    elif e.key == pygame.K_h: self.state = "hangar"
                elif self.state == "shop":
                    if e.key == pygame.K_LEFT: self.shop_index = (self.shop_index - 1) % 15
                    if e.key == pygame.K_RIGHT: self.shop_index = (self.shop_index + 1) % 15
                    if e.key in (pygame.K_SPACE, pygame.K_RETURN): self.buy_or_select_ship()
                elif self.state == "hangar":
                    if e.key == pygame.K_LEFT: self.hangar_index = (self.hangar_index - 1) % 5
                    if e.key == pygame.K_RIGHT: self.hangar_index = (self.hangar_index + 1) % 5
                    if e.key in (pygame.K_SPACE, pygame.K_RETURN): self.buy_upgrade()
                elif self.state == "over":
                    if e.key in (pygame.K_SPACE, pygame.K_RETURN): self.state = "menu"
                elif self.state == "pause":
                    if e.key == pygame.K_q: self.abandon_run()
                elif self.state == "stop_confirm":
                    if e.key in (pygame.K_SPACE, pygame.K_RETURN):
                        self.countdown_end = time.time() + 3.0
                        self.countdown_last_beep = 0
                        self.state = "countdown"
            elif e.type in (pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
                pos = e.pos if hasattr(e, "pos") else (int(e.x * Config.WIDTH), int(e.y * Config.HEIGHT))
                self.tap(pos[0], pos[1])
            elif e.type in (pygame.MOUSEBUTTONUP, pygame.FINGERUP):
                self.touch_x = None
                self.touch_y = None
            elif e.type == pygame.MOUSEMOTION and self.touch_x is not None:
                self.touch_x = e.pos[0]
                self.touch_y = e.pos[1]
            elif e.type == pygame.FINGERMOTION:
                self.touch_x = int(e.x * Config.WIDTH)
                self.touch_y = int(e.y * Config.HEIGHT)

    def tap(self, x, y):
        # Large hit zones for mobile
        bw = min(340, Config.WIDTH - 40)
        bx = (Config.WIDTH - bw) // 2

        if self.state == "menu":
            if 330 <= y <= 330 + 68:
                self.audio.play_sfx("click")
                self.audio.play_music("play_loop")
                self.reset_run(); self.state = "play"
            elif 415 <= y <= 415 + 60:
                self.audio.play_sfx("click")
                self.state = "shop"
            elif 490 <= y <= 490 + 60:
                self.audio.play_sfx("click")
                self.state = "hangar"
            elif 565 <= y <= 565 + 60:
                self.audio.play_sfx("click")
                self.state = "settings"
        elif self.state == "settings":
            if y >= Config.HEIGHT - 100:
                self.audio.play_sfx("click")
                self.state = "menu"
                self.audio.play_music("menu_loop")
            elif 150 <= y <= 210:
                # SFX volume bar
                bar_x, bar_w = 60, Config.WIDTH - 120
                self.audio.set_sfx_vol((x - bar_x) / bar_w)
                self.save.data["sfx_vol"] = self.audio.sfx_vol
                self.save.save()
                self.audio.play_sfx("click")
            elif 250 <= y <= 310:
                # Music volume bar
                bar_x, bar_w = 60, Config.WIDTH - 120
                self.audio.set_music_vol((x - bar_x) / bar_w)
                self.save.data["music_vol"] = self.audio.music_vol
                self.save.save()
            elif 360 <= y <= 430:
                # Graphics quality buttons: AUTO LOW MED HIGH ULTRA
                opts = ["AUTO", "LOW", "MED", "HIGH", "ULTRA"]
                bw = (Config.WIDTH - 40) // 5
                idx = int(clamp((x - 20) / max(bw, 1), 0, 4))
                self._set_gfx_quality(opts[idx])
        elif self.state == "shop":
            # BACK button at bottom
            if y >= Config.HEIGHT - 100:
                self.state = "menu"
            # left / right arrows zones
            elif y > 430 and y < 510:
                if x < Config.WIDTH // 2:
                    self.shop_index = (self.shop_index - 1) % 15
                else:
                    self.shop_index = (self.shop_index + 1) % 15
            else:
                self.buy_or_select_ship()
        elif self.state == "hangar":
            if y >= Config.HEIGHT - 100:
                self.state = "menu"
            else:
                # select upgrade by Y position
                for i in range(5):
                    uy = 115 + i * 95
                    if uy <= y <= uy + 85:
                        self.hangar_index = i
                        self.buy_upgrade()
                        break
        elif self.state == "over":
            self.audio.play_music("menu_loop")
            self.state = "menu"
        elif self.state == "play":
            # STOP button -> confirm panel (not direct exit)
            if self.stop_rect.collidepoint(x, y):
                self.audio.play_sfx("click")
                self.state = "stop_confirm"
            else:
                self.touch_x = x
                self.touch_y = y
        elif self.state == "pause":
            if y >= Config.HEIGHT // 2 + 60:
                self.abandon_run()  # leave without rewards
            else:
                self.state = "play"
        elif self.state == "stop_confirm":
            if self.continue_rect.collidepoint(x, y):
                self.audio.play_sfx("click")
                self.countdown_end = time.time() + 3.0
                self.countdown_last_beep = 0
                self.state = "countdown"
            elif self.exit_rect.collidepoint(x, y):
                self.audio.play_sfx("click")
                self.abandon_run()

    def buy_or_select_ship(self):
        s = SHIPS[self.shop_index]
        owned = self.save.data["owned_ships"]
        if s["id"] in owned:
            self.save.data["selected_ship"] = s["id"]
            self.save.save()
            self.show_msg(f"Selected {s['name']}", 1.2)
        else:
            if self.save.data["credits"] >= s["price"]:
                self.save.data["credits"] -= s["price"]
                owned.append(s["id"])
                self.save.data["selected_ship"] = s["id"]
                self.save.save()
                self.show_msg(f"Bought {s['name']}!", 1.5)
            else:
                self.show_msg("Not enough credits", 1.2)

    def buy_upgrade(self):
        names = ["engine", "weapon", "armor", "energy", "special"]
        key = names[self.hangar_index]
        lvl = self.save.data["upgrades"][key]
        cost = 400 + lvl * 250 + lvl * lvl * 55
        if lvl < 10 and self.save.data["credits"] >= cost:
            self.save.data["credits"] -= cost
            self.save.data["upgrades"][key] += 1
            self.save.save()
            self.show_msg(f"{key.upper()} +1", 1.1)
        elif lvl >= 10:
            self.show_msg("MAX LEVEL", 1.0)
        else:
            self.show_msg("Need more credits", 1.1)

    def update_play(self, dt):
        keys = pygame.key.get_pressed()
        slow = 0.42 if self.player.slowmo_t > 0 else 1.0
        rdt = dt * slow
        boost = 1.0 + (0.65 if self.player.boosting else 0)
        self.stars.update(rdt, boost)
        self.player.update(rdt, keys, self.touch_x, self.particles, self.touch_y)
        if self.player.try_shoot(self.bullets):
            self.audio.play_sfx("shoot")

        self.wave_t += rdt
        # waves get shorter at high tiers (more pressure)
        wave_len = max(12.0, 20.0 - self.danger_tier() * 0.15)
        if self.wave_t > wave_len:
            self.wave_t = 0
            self.wave += 1
            # steeper difficulty toward wave 200
            w = min(200, self.wave)
            self.diff = 1.0 + (w - 1) * 0.28 + ((w - 1) ** 1.15) * 0.01
            tier = self.danger_tier()
            self.show_msg(f"WAVE {self.wave}", 1.6)
            self.audio.play_sfx("wave")
            # every 5 waves (until 200): danger level up — small reward only
            if self.wave > 1 and self.wave <= 200 and (self.wave - 1) % 5 == 0:
                self.show_msg(f"DANGER LEVEL {tier}!", 2.2)
                self.audio.play_sfx("danger")
                bonus = 25 + tier * 12  # lean rewards — progression stays hard
                self.run_credits += bonus
                self.score += 40 + tier * 15
                # one useful drop, not a full heal package
                self.powerups.append(PowerUp(
                    random.uniform(50, Config.WIDTH - 50), -30,
                    random.choice(["heal", "shield", "rapid"])
                ))
            if self.wave % 4 == 0 and not self.boss:
                self.boss = Boss(self.wave)
                self.show_msg("BOSS INCOMING", 2.0)
                self.audio.play_sfx("boss")
                self.audio.play_music("play_loop")
            elif self.wave % 3 == 0:
                for _ in range(1 + (1 if tier >= 5 else 0)):
                    self.powerups.append(PowerUp(
                        random.uniform(50, Config.WIDTH - 50), -30,
                        random.choice(["heal", "shield", "coin", "rapid", "magnet"])
                    ))

        # random events for variety — harder events more often later
        self.event_t -= rdt
        if self.event_t <= 0 and not self.boss:
            self.trigger_event()
            tier = self.danger_tier()
            self.event_t = random.uniform(
                max(6.0, 14 - min(8, tier * 0.35)),
                max(10.0, 22 - min(10, tier * 0.4))
            )

        self.spawn_t -= rdt
        if self.spawn_t <= 0 and not self.boss:
            self.spawn()
            tier = self.danger_tier()
            # much faster spawns at high tiers (more enemies/rocks on screen)
            self.spawn_t = max(0.06, 0.50 - self.diff * 0.04 - tier * 0.009)

        # bullets
        self.bullets = [b for b in self.bullets if b.update(rdt)][:Config.MAX_BULLETS]

        # asteroids
        alive_a = []
        for a in self.asteroids:
            if a.update(rdt, boost):
                alive_a.append(a)
                if a.alive and self.player.rect().colliderect(a.rect()):
                    hr = self.player.hit(16, self.particles)
                    if hr >= 1:
                        self.audio.play_sfx("hit")
                    if hr == 2:
                        self.end(); return
                    a.alive = False
                    self.particles.explosion(a.x, a.y, a.color, 0.6)
                    self.shake = 0.22
        self.asteroids = [a for a in alive_a if a.alive]

        # enemies
        alive_e = []
        for e in self.enemies:
            if e.update(rdt, self.player.x, self.player.y, self.bullets, boost):
                alive_e.append(e)
                if e.alive and self.player.rect().colliderect(e.rect()):
                    hr = self.player.hit(14, self.particles)
                    if hr >= 1:
                        self.audio.play_sfx("hit")
                    if hr == 2:
                        self.end(); return
                    e.alive = False
                    self.particles.explosion(e.x, e.y, e.color, 0.7)
                    self.shake = 0.2
        self.enemies = [e for e in alive_e if e.alive]

        if self.boss:
            if not self.boss.update(rdt, self.player.x, self.player.y, self.bullets, boost):
                self.boss = None
            elif self.boss.alive and self.player.rect().colliderect(self.boss.rect()):
                hr = self.player.hit(22, self.particles)
                if hr >= 1:
                    self.audio.play_sfx("hit")
                if hr == 2:
                    self.end(); return

        # collisions bullets
        for b in self.bullets[:]:
            if not b.player:
                if self.player.rect().colliderect(b.rect()):
                    hr = self.player.hit(b.dmg, self.particles)
                    if hr >= 1:
                        self.audio.play_sfx("hit")
                    if hr == 2:
                        self.end(); return
                    if b in self.bullets: self.bullets.remove(b)
                continue
            hit = False
            for a in self.asteroids:
                if a.alive and a.rect().colliderect(b.rect()):
                    if a.damage(b.dmg):
                        self.particles.explosion(a.x, a.y, a.color, 0.8)
                        self.audio.play_sfx("rock")
                        self.score += self.player.add_combo(a.points)
                        self.kills += 1
                        if getattr(a, "gold", False):
                            bonus = 60 + self.danger_tier() * 20
                            self.run_credits += bonus
                            self.show_msg(f"GOLD +{bonus}", 1.0)
                            self.audio.play_sfx("coin")
                            self.powerups.append(PowerUp(a.x, a.y, "coin"))
                        elif random.random() < 0.3:
                            self.powerups.append(PowerUp(a.x, a.y))
                    else:
                        self.particles.emit(b.x, b.y, Config.YELLOW, 4, 4, 0.3, 2)
                    hit = True
                    break
            if hit:
                if b in self.bullets: self.bullets.remove(b)
                continue
            for e in self.enemies:
                if e.alive and e.rect().colliderect(b.rect()):
                    if e.damage(b.dmg):
                        self.particles.explosion(e.x, e.y, e.color, 0.85)
                        self.audio.play_sfx("enemy")
                        self.score += self.player.add_combo(e.points)
                        self.kills += 1
                        if random.random() < 0.32:
                            self.powerups.append(PowerUp(e.x, e.y))
                    else:
                        self.particles.emit(b.x, b.y, Config.CYAN, 4, 4, 0.3, 2)
                    hit = True
                    break
            if hit:
                if b in self.bullets: self.bullets.remove(b)
                continue
            if self.boss and self.boss.alive and self.boss.rect().colliderect(b.rect()):
                if self.boss.damage(b.dmg):
                    self.particles.explosion(self.boss.x, self.boss.y, Config.PURPLE, 1.5)
                    self.audio.play_sfx("enemy")
                    self.audio.play_sfx("boss")
                    self.score += self.player.add_combo(self.boss.points)
                    self.kills += 1
                    self.shake = 0.5
                    self.flash = 0.35
                    self.show_msg("BOSS DESTROYED!", 2.3)
                    self.boss = None
                else:
                    self.particles.emit(b.x, b.y, Config.MAGENTA, 5, 4, 0.3, 2)
                if b in self.bullets: self.bullets.remove(b)

        # powerups
        alive_p = []
        for p in self.powerups:
            if self.player.magnet_t > 0:
                dx, dy = self.player.x - p.x, self.player.y - p.y
                dist = length(dx, dy) + 0.1
                if dist < 200:
                    p.x += (dx/dist) * 4.8 * rdt * 60
                    p.y += (dy/dist) * 4.8 * rdt * 60
            if p.update(rdt):
                if p.rect().colliderect(self.player.rect()):
                    res = self.player.power(p.type, self.particles)
                    if res == "bomb":
                        self.bomb()
                    elif res == "coin":
                        bonus = 40 + self.wave * 8
                        self.run_credits += bonus
                        self.score += 30
                        self.show_msg(f"+{bonus} COINS", 1.0)
                        self.audio.play_sfx("coin")
                    else:
                        self.score += 20
                        self.show_msg(p.type.upper(), 0.9)
                        self.audio.play_sfx("power")
                else:
                    alive_p.append(p)
        self.powerups = alive_p

        self.particles.update(rdt)
        self.score += rdt * 7 * self.diff * self.player.score_mult
        self.msg_t = max(0, self.msg_t - dt)
        self.shake = max(0, self.shake - dt)
        self.flash = max(0, self.flash - dt)

    def end(self):
        # only award credits/score on death (not on abandon)
        self.audio.play_sfx("gameover")
        self.audio.play_music("menu_loop")
        base = self.save.add_run(int(self.score), self.kills)
        self.credits_earned = base + self.run_credits
        if self.run_credits > 0:
            self.save.data["credits"] += self.run_credits
            self.save.save()
        self.state = "over"

    def draw_hud(self):
        # subtle top bar panel behind HUD
        top = pygame.Surface((Config.WIDTH, 100), pygame.SRCALPHA)
        top.fill((8, 6, 22, 120))
        self.screen.blit(top, (0, 0))
        pygame.draw.line(self.screen, soft(Config.CYAN, 0.35), (0, 100), (Config.WIDTH, 100), 1)

        # STOP button TOP-center, larger and clearly visible
        sw, sh = 140, 48
        sx = (Config.WIDTH - sw) // 2
        sy = 8
        self.stop_rect = pygame.Rect(sx, sy, sw, sh)
        pygame.draw.rect(self.screen, soft(Config.RED, 0.45), self.stop_rect, border_radius=12)
        pygame.draw.rect(self.screen, Config.RED, self.stop_rect, 3, border_radius=12)
        self.ui.text(self.screen, "STOP", self.ui.md, Config.WHITE, sx + sw // 2, sy + sh // 2, True)

        self.ui.text(self.screen, f"{int(self.score)}", self.ui.lg, Config.WHITE, 12, 10)
        self.ui.text(self.screen, f"W{self.wave}", self.ui.sm, Config.YELLOW, Config.WIDTH-48, 12)
        self.ui.bar(self.screen, 12, 62, 140, 13, self.player.hp/self.player.max_hp, Config.LIME)
        self.ui.bar(self.screen, 12, 80, 140, 11, self.player.energy/self.player.max_energy, Config.CYAN)
        if self.player.combo > 1:
            self.ui.text(self.screen, f"x{self.player.combo} COMBO", self.ui.sm, Config.YELLOW,
                         Config.WIDTH//2, 62, True)
        y = 104
        if self.player.shield_t > 0:
            self.ui.text(self.screen, f"SHIELD {self.player.shield_t:.1f}", self.ui.xs, Config.CYAN, 12, y); y += 16
        if self.player.rapid_t > 0:
            self.ui.text(self.screen, f"RAPID {self.player.rapid_t:.1f}", self.ui.xs, Config.YELLOW, 12, y); y += 16
        if self.player.surround_t > 0:
            self.ui.text(self.screen, f"SURROUND {self.player.surround_t:.1f}", self.ui.xs, (255,180,255), 12, y); y += 16
        if self.player.magnet_t > 0:
            self.ui.text(self.screen, f"MAGNET {self.player.magnet_t:.1f}", self.ui.xs, Config.MAGENTA, 12, y)
        if self.msg_t > 0:
            self.ui.text(self.screen, self.msg, self.ui.md, Config.WHITE, Config.WIDTH//2, Config.HEIGHT//3, True)
        if self.run_credits > 0:
            self.ui.text(self.screen, f"Coins +{self.run_credits}", self.ui.xs, (255, 215, 60),
                         Config.WIDTH - 12, 62)

    def draw_menu(self):
        self.stars.update(0.016, 0.5)
        self.stars.draw(self.screen)
        # top neon banner
        banner_h = 200
        for i in range(6):
            alpha_col = soft(Config.CYAN, 0.04 + i * 0.02)
            pygame.draw.rect(self.screen, alpha_col, (0, i * 8, Config.WIDTH, banner_h - i * 12))
        pygame.draw.line(self.screen, soft(Config.CYAN, 0.55), (30, banner_h - 8), (Config.WIDTH - 30, banner_h - 8), 2)
        pygame.draw.line(self.screen, soft(Config.MAGENTA, 0.4), (50, banner_h - 2), (Config.WIDTH - 50, banner_h - 2), 1)

        self.ui.text(self.screen, "NEBULA RUNNER", self.ui.xl, Config.CYAN, Config.WIDTH//2, 70, True)
        self.ui.text(self.screen, "NEBULA RUNNER", self.ui.xl, soft(Config.CYAN, 0.35), Config.WIDTH//2 + 2, 72, True)
        self.ui.text(self.screen, "QUANTUM EDITION", self.ui.md, Config.MAGENTA, Config.WIDTH//2, 120, True)

        # ship preview diamond
        ship = self.current_ship()
        cx, cy = Config.WIDTH // 2, 175
        sc = ship["color"]
        preview = [
            (cx, cy - 28), (cx - 22, cy + 18), (cx - 6, cy + 6),
            (cx + 6, cy + 6), (cx + 22, cy + 18),
        ]
        pygame.draw.polygon(self.screen, soft(sc, 0.35), preview)
        pygame.draw.polygon(self.screen, sc, preview)
        pygame.draw.polygon(self.screen, Config.WHITE, preview, 2)
        pygame.draw.circle(self.screen, Config.WHITE, (cx, cy - 6), 5)

        self.ui.text(self.screen, f"Ship: {ship['name']}", self.ui.sm, sc, Config.WIDTH//2, 220, True)
        self.ui.text(self.screen, f"HIGH: {self.save.data['high_score']}", self.ui.sm, Config.YELLOW, Config.WIDTH//2, 250, True)
        self.ui.text(self.screen, f"CREDITS: {self.save.data['credits']}", self.ui.sm, Config.LIME, Config.WIDTH//2, 280, True)
        qcol = Config.LIME if Config.QUALITY_NAME in ("HIGH", "ULTRA") else (
            Config.YELLOW if Config.QUALITY_NAME == "MED" else Config.ORANGE
        )
        self.ui.text(self.screen, f"GFX: {Config.QUALITY_NAME}", self.ui.xs, qcol, Config.WIDTH//2, 305, True)

        bw = min(340, Config.WIDTH - 40)
        bx = (Config.WIDTH - bw) // 2
        self.ui.button(self.screen, "PLAY", bx, 330, bw, 68, Config.CYAN)
        self.ui.button(self.screen, "SHIP SHOP (15)", bx, 415, bw, 60, Config.YELLOW)
        self.ui.button(self.screen, "UPGRADES (5)", bx, 490, bw, 60, Config.PURPLE)
        self.ui.button(self.screen, "SETTINGS", bx, 565, bw, 60, Config.BLUE)

        self.ui.text(self.screen, "Drag anywhere  |  Space = Boost", self.ui.xs, Config.GRAY, Config.WIDTH//2, Config.HEIGHT-40, True)

    def draw_settings(self):
        self.screen.fill(Config.DARK)
        self.ui.text(self.screen, "SETTINGS", self.ui.lg, Config.CYAN, Config.WIDTH//2, 40, True)

        # SFX volume
        self.ui.text(self.screen, "SFX VOLUME", self.ui.sm, Config.WHITE, Config.WIDTH//2, 100, True)
        bar_x, bar_w, bar_h = 60, Config.WIDTH - 120, 32
        bar_y = 125
        pygame.draw.rect(self.screen, (40, 40, 60), (bar_x, bar_y, bar_w, bar_h), border_radius=10)
        fill = int(bar_w * self.audio.sfx_vol)
        pygame.draw.rect(self.screen, Config.CYAN, (bar_x, bar_y, fill, bar_h), border_radius=10)
        pygame.draw.rect(self.screen, Config.WHITE, (bar_x, bar_y, bar_w, bar_h), 2, border_radius=10)
        self.ui.text(self.screen, f"{int(self.audio.sfx_vol*100)}%", self.ui.xs, Config.WHITE, Config.WIDTH//2, 170, True)

        # Music volume
        self.ui.text(self.screen, "MUSIC VOLUME", self.ui.sm, Config.WHITE, Config.WIDTH//2, 210, True)
        bar_y2 = 235
        pygame.draw.rect(self.screen, (40, 40, 60), (bar_x, bar_y2, bar_w, bar_h), border_radius=10)
        fill2 = int(bar_w * self.audio.music_vol)
        pygame.draw.rect(self.screen, Config.MAGENTA, (bar_x, bar_y2, fill2, bar_h), border_radius=10)
        pygame.draw.rect(self.screen, Config.WHITE, (bar_x, bar_y2, bar_w, bar_h), 2, border_radius=10)
        self.ui.text(self.screen, f"{int(self.audio.music_vol*100)}%", self.ui.xs, Config.WHITE, Config.WIDTH//2, 280, True)

        # Graphics quality
        self.ui.text(self.screen, "GRAPHICS", self.ui.sm, Config.WHITE, Config.WIDTH//2, 330, True)
        opts = ["AUTO", "LOW", "MED", "HIGH", "ULTRA"]
        pref = str(self.save.data.get("gfx_quality", "AUTO")).upper()
        active = Config.QUALITY_NAME if pref == "AUTO" else pref
        bw = (Config.WIDTH - 40) // 5
        by = 360
        for i, name in enumerate(opts):
            bx = 20 + i * bw
            selected = (pref == name) or (pref == "AUTO" and name == "AUTO")
            # highlight current applied tier on AUTO
            col = Config.CYAN if selected else Config.GRAY
            if pref == "AUTO" and name == Config.QUALITY_NAME:
                col = Config.LIME
            pygame.draw.rect(self.screen, soft(col, 0.25), (bx + 2, by, bw - 6, 48), border_radius=10)
            pygame.draw.rect(self.screen, col, (bx + 2, by, bw - 6, 48), 2, border_radius=10)
            self.ui.text(self.screen, name, self.ui.xs, Config.WHITE, bx + bw // 2, by + 24, True)

        tip = f"Active: {Config.QUALITY_NAME}  |  FPS target {Config.FPS}"
        if pref == "AUTO":
            tip = f"AUTO → {Config.QUALITY_NAME}  |  FPS {Config.FPS}"
        self.ui.text(self.screen, tip, self.ui.xs, Config.YELLOW, Config.WIDTH//2, 430, True)

        status = "Audio OK" if self.audio.enabled else "Audio unavailable on this device"
        self.ui.text(self.screen, status, self.ui.xs, Config.GRAY, Config.WIDTH//2, 470, True)

        self.ui.button(self.screen, "BACK", (Config.WIDTH-280)//2, Config.HEIGHT-90, 280, 70, Config.RED)

    def draw_shop(self):
        self.screen.fill(Config.DARK)
        self.ui.text(self.screen, "SHIP SHOP", self.ui.lg, Config.CYAN, Config.WIDTH//2, 28, True)
        self.ui.text(self.screen, f"Credits: {self.save.data['credits']}", self.ui.md, Config.YELLOW, Config.WIDTH//2, 72, True)

        s = SHIPS[self.shop_index]
        owned = s["id"] in self.save.data["owned_ships"]
        selected = s["id"] == self.save.data["selected_ship"]

        # preview ship
        cx, cy = Config.WIDTH//2, 200
        pts = [(cx, cy-55), (cx-50, cy+55), (cx-12, cy+18), (cx+12, cy+18), (cx+50, cy+55)]
        pygame.draw.polygon(self.screen, s["color"], pts)
        pygame.draw.polygon(self.screen, Config.WHITE, pts, 3)
        pygame.draw.circle(self.screen, Config.WHITE, (cx, cy-18), 12)

        self.ui.text(self.screen, s["name"], self.ui.lg, s["color"], Config.WIDTH//2, 280, True)
        self.ui.text(self.screen, s["desc"], self.ui.sm, Config.GRAY, Config.WIDTH//2, 320, True)

        stats = f"ENG {s['engine']}  WEP {s['weapon']}  ARM {s['armor']}  ENE {s['energy']}  SPE {s['special']}"
        self.ui.text(self.screen, stats, self.ui.xs, Config.WHITE, Config.WIDTH//2, 355, True)

        if selected:
            self.ui.text(self.screen, "SELECTED", self.ui.md, Config.LIME, Config.WIDTH//2, 395, True)
        elif owned:
            self.ui.text(self.screen, "OWNED - TAP TO SELECT", self.ui.md, Config.CYAN, Config.WIDTH//2, 395, True)
        else:
            col = Config.LIME if self.save.data["credits"] >= s["price"] else Config.RED
            self.ui.text(self.screen, f"PRICE: {s['price']}", self.ui.md, col, Config.WIDTH//2, 395, True)

        # big prev / next buttons
        bw = min(140, Config.WIDTH // 3)
        self.ui.button(self.screen, "< PREV", 20, 440, bw, 60, Config.GRAY)
        self.ui.button(self.screen, "NEXT >", Config.WIDTH - 20 - bw, 440, bw, 60, Config.GRAY)
        self.ui.text(self.screen, f"{self.shop_index+1} / 15", self.ui.sm, Config.WHITE, Config.WIDTH//2, 470, True)

        # big action button
        action = "SELECT" if owned else "BUY"
        self.ui.button(self.screen, action, (Config.WIDTH-280)//2, 520, 280, 65, Config.CYAN)

        # BIG BACK button
        self.ui.button(self.screen, "BACK", (Config.WIDTH-280)//2, Config.HEIGHT-90, 280, 70, Config.RED)

        if self.msg_t > 0:
            self.ui.text(self.screen, self.msg, self.ui.md, Config.WHITE, Config.WIDTH//2, 600, True)

    def draw_hangar(self):
        self.screen.fill(Config.DARK)
        self.ui.text(self.screen, "UPGRADES", self.ui.lg, Config.CYAN, Config.WIDTH//2, 25, True)
        self.ui.text(self.screen, f"Credits: {self.save.data['credits']}", self.ui.md, Config.YELLOW, Config.WIDTH//2, 68, True)

        names = ["ENGINE", "WEAPON", "ARMOR", "ENERGY", "SPECIAL"]
        keys = ["engine", "weapon", "armor", "energy", "special"]
        descs = ["Speed & handling", "Damage & fire rate", "Max HP", "Boost capacity", "Extra abilities"]

        for i, name in enumerate(names):
            y = 110 + i * 95
            lvl = self.save.data["upgrades"][keys[i]]
            cost = 400 + lvl * 250 + lvl * lvl * 55
            sel = i == self.hangar_index
            col = Config.CYAN if sel else Config.GRAY
            pygame.draw.rect(self.screen, soft(col, 0.18), (25, y, Config.WIDTH-50, 85), border_radius=12)
            pygame.draw.rect(self.screen, col, (25, y, Config.WIDTH-50, 85), 3, border_radius=12)
            self.ui.text(self.screen, f"{name}  Lv.{lvl}", self.ui.md, Config.WHITE, 45, y+14)
            self.ui.text(self.screen, descs[i], self.ui.xs, Config.GRAY, 45, y+48)
            if lvl < 10:
                ccol = Config.LIME if self.save.data["credits"] >= cost else Config.RED
                self.ui.text(self.screen, f"{cost}", self.ui.md, ccol, Config.WIDTH-90, y+30)
            else:
                self.ui.text(self.screen, "MAX", self.ui.md, Config.YELLOW, Config.WIDTH-90, y+30)

        # BIG BACK button
        self.ui.button(self.screen, "BACK", (Config.WIDTH-280)//2, Config.HEIGHT-90, 280, 70, Config.RED)

        if self.msg_t > 0:
            self.ui.text(self.screen, self.msg, self.ui.md, Config.WHITE, Config.WIDTH//2, Config.HEIGHT-130, True)

    def draw_over(self):
        self.stars.draw(self.screen)
        self.particles.draw(self.screen)
        self.ui.text(self.screen, "GAME OVER", self.ui.xl, Config.MAGENTA, Config.WIDTH//2, 160, True)
        self.ui.text(self.screen, f"Score: {int(self.score)}", self.ui.lg, Config.WHITE, Config.WIDTH//2, 250, True)
        self.ui.text(self.screen, f"Wave {self.wave}  |  Kills {self.kills}", self.ui.md, Config.CYAN, Config.WIDTH//2, 310, True)
        self.ui.text(self.screen, f"+{self.credits_earned} Credits", self.ui.md, Config.LIME, Config.WIDTH//2, 360, True)
        self.ui.text(self.screen, f"Best: {self.save.data['high_score']}", self.ui.sm, Config.YELLOW, Config.WIDTH//2, 415, True)
        # Big BACK / MENU button
        self.ui.button(self.screen, "BACK TO MENU", (Config.WIDTH-300)//2, Config.HEIGHT-120, 300, 75, Config.CYAN)

    def draw_pause(self):
        overlay = pygame.Surface((Config.WIDTH, Config.HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        self.screen.blit(overlay, (0, 0))
        self.ui.text(self.screen, "PAUSED", self.ui.xl, Config.WHITE, Config.WIDTH//2, Config.HEIGHT//2 - 80, True)
        bw = min(300, Config.WIDTH - 60)
        bx = (Config.WIDTH - bw) // 2
        self.ui.button(self.screen, "RESUME", bx, Config.HEIGHT//2 - 10, bw, 70, Config.CYAN)
        self.ui.button(self.screen, "BACK TO MENU", bx, Config.HEIGHT//2 + 80, bw, 70, Config.RED)

    def draw_stop_confirm(self):
        """Blue confirmation panel: Continue Game / Exit Game"""
        overlay = pygame.Surface((Config.WIDTH, Config.HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        self.screen.blit(overlay, (0, 0))

        pw = min(360, Config.WIDTH - 40)
        ph = 280
        px = (Config.WIDTH - pw) // 2
        py = (Config.HEIGHT - ph) // 2

        # Blue panel
        pygame.draw.rect(self.screen, (20, 50, 110), (px, py, pw, ph), border_radius=18)
        pygame.draw.rect(self.screen, Config.BLUE, (px, py, pw, ph), 4, border_radius=18)

        self.ui.text(self.screen, "STOP?", self.ui.lg, Config.WHITE, Config.WIDTH // 2, py + 40, True)

        bw = pw - 50
        bx = px + 25
        # Continue Game
        self.continue_rect = self.ui.button(
            self.screen, "Continue Game", bx, py + 95, bw, 60, Config.CYAN
        )
        # Exit Game
        self.exit_rect = self.ui.button(
            self.screen, "Exit Game", bx, py + 175, bw, 60, Config.RED
        )

    def draw_countdown(self):
        """3-second countdown overlay before resuming (wall-clock accurate)"""
        overlay = pygame.Surface((Config.WIDTH, Config.HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 140))
        self.screen.blit(overlay, (0, 0))
        remaining = max(0.0, self.countdown_end - time.time())
        n = max(1, int(math.ceil(remaining))) if remaining > 0 else 1
        self.ui.text(self.screen, str(n), self.ui.xl, Config.CYAN, Config.WIDTH // 2, Config.HEIGHT // 2 - 20, True)
        self.ui.text(self.screen, "GET READY", self.ui.md, Config.WHITE, Config.WIDTH // 2, Config.HEIGHT // 2 + 50, True)

    def draw(self):
        self.screen.fill(Config.BLACK)
        if self.state == "menu":
            self.draw_menu()
        elif self.state == "shop":
            self.draw_shop()
        elif self.state == "hangar":
            self.draw_hangar()
        elif self.state == "settings":
            self.draw_settings()
        elif self.state in ("play", "pause", "stop_confirm", "countdown"):
            self.stars.draw(self.screen)
            for a in self.asteroids: a.draw(self.screen)
            for e in self.enemies: e.draw(self.screen)
            if self.boss: self.boss.draw(self.screen)
            for p in self.powerups: p.draw(self.screen)
            for b in self.bullets: b.draw(self.screen)
            self.particles.draw(self.screen)
            if self.player: self.player.draw(self.screen)
            self.draw_hud()
            if self.flash > 0:
                f = pygame.Surface((Config.WIDTH, Config.HEIGHT))
                f.fill(Config.WHITE)
                f.set_alpha(int(160 * self.flash / 0.35))
                self.screen.blit(f, (0, 0))
            if self.state == "pause":
                self.draw_pause()
            elif self.state == "stop_confirm":
                self.draw_stop_confirm()
            elif self.state == "countdown":
                self.draw_countdown()
        elif self.state == "over":
            self.draw_over()
        pygame.display.flip()

    def _adapt_quality(self, frame_ms):
        """Lower particle budget when frames hitch so FPS stays high on GPU path."""
        if not Config.ADAPTIVE_QUALITY:
            return
        self.frame_ms = 0.9 * self.frame_ms + 0.1 * frame_ms
        if self.frame_ms > 22:          # under ~45 FPS
            self.quality = max(0.45, self.quality - 0.04)
        elif self.frame_ms < 14:        # healthy 60+
            self.quality = min(1.0, self.quality + 0.02)
        # apply to particle system limit
        target = int(Config.MAX_PARTICLES * self.quality)
        if hasattr(self, "particles") and self.particles.limit != target:
            self.particles.limit = max(40, target)
            if len(self.particles.parts) > self.particles.limit:
                self.particles.parts = self.particles.parts[-self.particles.limit:]

    def run(self):
        while self.running:
            # tick returns ms since last frame; target Config.FPS (60)
            frame_ms = self.clock.tick(Config.FPS)
            dt = min(frame_ms / 1000.0, 0.05)
            self._adapt_quality(float(frame_ms))
            self.events()
            if self.state == "play":
                self.update_play(dt)
            elif self.state == "countdown":
                # wall-clock: exactly 3 real seconds regardless of FPS lag
                remaining = max(0.0, self.countdown_end - time.time())
                n = max(1, int(math.ceil(remaining))) if remaining > 0 else 0
                if n != self.countdown_last_beep and n > 0:
                    self.countdown_last_beep = n
                    self.audio.play_sfx("beep")
                if time.time() >= self.countdown_end:
                    self.audio.play_sfx("wave")
                    self.state = "play"
                    self.touch_x = None
                    self.touch_y = None
            elif self.state == "menu":
                self.stars.update(dt, 0.45)
            self.draw()
            # flip already in draw(); keep single present path for GPU compositing
        pygame.quit()
        sys.exit()

def main():
    try:
        pack = os.path.join(os.path.dirname(__file__), "assets", "media_pack.dat")
        if os.path.exists(pack):
            with open(pack, "rb") as _f:
                _f.read(64)
    except Exception:
        pass
    Game().run()

if __name__ == "__main__":
    main()
