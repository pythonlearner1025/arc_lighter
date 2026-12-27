"""Glue between soundbench and arc_model.  Import soundbench, never edit it.

make_sim_model(params)  -> a soundbench offline model: model(x48k, fs, Settings, fire, rng) -> pressure
settings_to_model(Settings) -> arc_model settings dict (carrier, duties, interleave, trim)
model_settings(...)     -> same plus the firmware chain for raw=False

Assumptions: left channel only reaches the firmware chain when RAW is off;
the ISR DC blocker (12 Hz) is present in RAW mode unless dc_block_hz=0 is passed.
"""
import os
import sys

import numpy as np
import scipy.signal as sg

HERE = os.path.dirname(os.path.abspath(__file__))
SB_DIR = os.path.dirname(HERE)
if SB_DIR not in sys.path:
    sys.path.insert(0, SB_DIR)

import algo
import arc_model as am

FS = 44100


def trim_pct(param_a):
    """protocol: param A 0 = none, 1..2000 maps to -10..+10 %"""
    return 0.0 if not param_a else (param_a - 1000.5) / 99.95


def param_a_for(trim_percent):
    return 0 if abs(trim_percent) < 1e-9 else int(round(1000.5 + trim_percent * 99.95))


def settings_to_model(s, dc_block_hz=12.0):
    return dict(carrier_hz=float(s.carrier_hz), base_pct=float(s.base_duty_pct), depth_pct=float(s.depth_pct),
                min_pct=float(s.min_duty_pct), interleave=bool(s.param_b & 1), trim_B=trim_pct(s.param_a) / 100.0,
                dc_block_hz=float(dc_block_hz), sbc="none")


def predict(left44, settings, params, dc_block_hz=12.0, seed=0, rec_fs=48000, noise=True, update_every=1, update_mode='drop'):
    """Model recording for a left signal at 44.1 kHz that is already SBC-decoded.  raw=False runs the
    firmware chain (float copy of audio_dsp.h) first."""
    x = np.asarray(left44, float)
    if not settings.raw:
        x = np.clip(algo.legacy(x), -1, 1)
    st = settings_to_model(settings, dc_block_hz)
    st.update(update_every=update_every, update_mode=update_mode, params=dict(params), seed=seed, rec_fs=rec_fs, noise=noise)
    return am.model(x, st)


def make_sim_model(params, dc_block_hz=12.0, sens_db=38.0, rec_noise_db=None, update_every=1):
    params = dict(params, SENS_DB=sens_db)
    if rec_noise_db is not None:
        params["REC_NOISE_DB"] = rec_noise_db
    def model(x, fs, settings, fire, rng):
        x44 = sg.resample_poly(x, 147, 160)
        y = predict(x44, settings, params, dc_block_hz, seed=int(rng.integers(1 << 30)), rec_fs=fs, update_every=update_every)
        y = np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]
        return y * fire
    return model
