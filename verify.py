#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replay the early Bitcoin ledger offline with Python 3.9 or newer.

The classifier uses only historical mining data. Later spends and API
observations are dated inputs to the accounting and comparison steps.
"""

import argparse
import bisect
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import os
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import sqlite3
import statistics
import struct
import sys
import tempfile
import shutil

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
CSV = DATA / "satoshi_blocks_master.csv.gz"
SUMMARY = DATA / "satoshi_summary_exact.json"
MAINNET_CHECKPOINTS = {
    0: "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f",
    55000: "000000000a629716ce673212ea154bab57d7d2b62aca42683389dfcdfe747e1a",
}
SAT = 100_000_000
SUB = 50 * SAT
HIGH, MED, EDGE = "PATOSHI_HIGH", "PATOSHI_MED", "BORDERLINE"
LABELS = (HIGH, MED, EDGE)
TIERS = [
    "GENESIS_UNSPENDABLE",
    "DOCUMENTED_PAYMENT",
    "PATOSHI_STRICT_HIGH_CONFIDENCE",
    "PATOSHI_MEDIUM_AND_BORDERLINE_EDGE",
    "EXPLICITLY_EXCLUDED_CONTROLS",
]
# Documented flows. Four payments are direct. Bohm also received a second payment via an intermediate.
PAYMENTS = {
    170: "Finney",
    524: "Trammell",
    2616: "Bohm",
    2754: "Bohm_via_2915",
    11408: "Hearn",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def double(data):
    return sha256(sha256(data).digest()).digest()


# RIPEMD-160 fallback for the single 32-byte SHA-256 digest in HASH160.
# Each row gives the message-word indices and rotation counts for one lane.
_RIPEMD_LANES = (
    (
        "0123456789abcdef" "74d1a6f3c0952eb8" "3ae49f812706db5c"
        "19ba08c4d37fe562" "40597c2ae138b6fd",
        (11,14,15,12,5,8,7,9,11,13,14,15,6,7,9,8,
         7,6,8,13,11,9,7,15,7,12,15,9,11,7,13,12,
         11,13,6,7,14,9,13,15,14,8,13,6,5,12,7,5,
         11,12,14,15,14,15,9,8,9,14,5,6,8,6,5,12,
         9,15,5,11,6,8,13,12,5,12,13,14,11,8,5,6),
        (0, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xA953FD4E),
    ),
    (
        "5e7092b4d6f81a3c" "6b370d5aef8c4912" "f5137e69b8c2a04d"
        "86413bf05c2d97ae" "cfa4158762de039b",
        (8,9,9,11,13,15,15,5,7,7,8,11,14,14,12,6,
         9,13,15,7,12,8,9,11,7,7,12,7,6,15,13,11,
         9,7,15,11,8,6,6,14,12,13,5,14,13,13,7,5,
         15,5,8,11,14,14,6,14,6,9,12,9,12,5,15,8,
         8,5,12,9,12,5,14,6,8,13,6,5,15,13,11,11),
        (0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0x7A6D76E9, 0),
    ),
)


def ripemd160_digest32(data):
    words = struct.unpack("<16I", data + b"\x80" + bytes(23) + struct.pack("<Q", 256))
    initial = (0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0)
    mask = 0xFFFFFFFF
    states = []
    for right, (order, shifts, constants) in enumerate(_RIPEMD_LANES):
        a, b, c, d, e = initial
        for i, shift in enumerate(shifts):
            group = i // 16
            op = 4 - group if right else group
            if op == 0:
                f = b ^ c ^ d
            elif op == 1:
                f = (b & c) | (~b & d)
            elif op == 2:
                f = (b | ~c) ^ d
            elif op == 3:
                f = (b & d) | (c & ~d)
            else:
                f = b ^ (c | ~d)
            x = (a + f + words[int(order[i], 16)] + constants[group]) & mask
            t = (((x << shift) | (x >> (32 - shift))) + e) & mask
            a, b, c, d, e = e, t, b, ((c << 10) | (c >> 22)) & mask, d
        states.append((a, b, c, d, e))
    left, right = states
    return struct.pack("<5I", *(
        (initial[(i+1)%5] + left[(i+2)%5] + right[(i+3)%5]) & mask
        for i in range(5)
    ))


def p2pkh_address(pubkey):
    key_hash = sha256(pubkey).digest()
    try:
        hashed = hashlib.new("ripemd160", key_hash).digest()
    except ValueError:
        hashed = ripemd160_digest32(key_hash)
    payload = b"\x00" + hashed
    raw = payload + double(payload)[:4]
    n = int.from_bytes(raw, "big")
    encoded = ""
    while n:
        n, digit = divmod(n, 58)
        encoded = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"[digit] + encoded
    return "1" * (len(raw) - len(raw.lstrip(b"\x00"))) + encoded


def utc(t):
    return (
        datetime.fromtimestamp(t, timezone.utc).isoformat(" ", timespec="seconds")[:19]
        + "Z"
    )


def btc(s):
    return f"{s//SAT}.{s%SAT:08d}"


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def load_blocks(path):
    """Recover serialized coinbases, transaction roots and 80-byte headers."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    txs = defaultdict(dict)
    spends = {}
    for row in db.execute("SELECT * FROM early_spends ORDER BY rowid"):
        h = row["spend_height"]
        txs[h][row["spend_txid"]] = None
        spends[row["prev_txid"], row["prev_vout"]] = (h, row["spend_txid"])
    blocks = []
    previous = bytes(32)
    target = limit = 0xFFFF << 208
    bits = 0x1D00FFFF
    elapsed_target = 14 * 24 * 3600
    for r in db.execute("SELECT * FROM blocks ORDER BY height"):
        h = r["height"]
        require(
            h == len(blocks) and previous[::-1].hex() == r["prev_hash"],
            f"Chain link #{h}",
        )
        ss = bytes.fromhex(r["cb_scriptsig"])
        script = bytes.fromhex(r["cb_spk"])
        require(
            ss[:5] == struct.pack("<BI", 4, r["nbits"])
            and ss[5] in (1, 2)
            and len(ss) >= 6 + ss[5],
            f"Coinbase pushes #{h}",
        )
        en = int.from_bytes(ss[6 : 6 + ss[5]], "little")
        require(en == r["extranonce"], f"extraNonce #{h}")
        value = r["cb_value"]
        require(
            len(script) == 67 and script[:2] == b"\x41\x04" and script[-1] == 172,
            f"P2PK #{h}",
        )
        require(p2pkh_address(script[1:-1]) == r["cb_addr"], f"P2PKH address #{h}")
        raw = (
            struct.pack("<IB", 1, 1)
            + bytes(32)
            + struct.pack("<IB", 0xFFFFFFFF, len(ss))
            + ss
            + struct.pack("<IBQB", 0xFFFFFFFF, 1, value, len(script))
            + script
            + bytes(4)
        )
        cb = double(raw)
        require(cb[::-1].hex() == r["cb_txid"], f"Coinbase txid #{h}")
        layer = [cb] + [bytes.fromhex(t)[::-1] for t in txs[h]]
        require(len(layer) == r["tx_count"], f"Transaction count #{h}")
        while len(layer) > 1:
            if len(layer) % 2:
                layer.append(layer[-1])
            layer = [double(layer[i] + layer[i + 1]) for i in range(0, len(layer), 2)]
        # Bitcoin retargets every 2,016 blocks, using the preceding 2,015 intervals.
        if h and h % 2016 == 0:
            elapsed = blocks[-1]["t"] - blocks[-2016]["t"]
            elapsed = max(elapsed_target // 4, min(elapsed, 4 * elapsed_target))
            new = min(limit, target * elapsed // elapsed_target)
            size = (new.bit_length() + 7) // 8
            mantissa = new >> (8 * (size - 3))
            if mantissa >= 0x800000:
                size += 1
                mantissa >>= 8
            bits = (size << 24) | mantissa
        require(bits == r["nbits"], f"Difficulty target #{h}")
        header = (
            struct.pack("<I", r["version"])
            + previous
            + layer[0]
            + struct.pack("<III", r["ntime"], bits, r["nnonce"])
        )
        previous = double(header)
        if h in MAINNET_CHECKPOINTS:
            require(previous[::-1].hex() == MAINNET_CHECKPOINTS[h], f"Mainnet checkpoint #{h}")
        target = (bits & 0x7FFFFF) << (8 * ((bits >> 24) - 3))
        require(
            previous[::-1].hex() == r["hash"]
            and int.from_bytes(previous, "little") <= target,
            f"Header hash or work #{h}",
        )
        nonce = {f"hdr{i}": header[i] for i in range(76, 80)}
        require(all(r[k] == v for k, v in nonce.items()), f"Nonce bytes #{h}")
        slot = int.from_bytes(header[76:], "big") // STRIDE
        blocks.append(
            dict(
                h=h,
                block_hash=r["hash"],
                tx_count=r["tx_count"],
                t=r["ntime"],
                en=en,
                slot=slot,
                cb_txid=r["cb_txid"],
                cb_addr=r["cb_addr"],
                cb_value=value,
                script=script.hex(),
                **nonce,
            )
        )
    db.close()
    require(len(blocks) == 55001, "Height coverage")
    require(len({b["script"][2:-2] for b in blocks}) == 55001, "Coinbase key reuse")
    return blocks, spends


STRIDE = 0x09C40000  # 163,840,000 = 2500 * 65536
VALID_SLOTS = {0, 2, 3, 4, 5}


def epoch_info(h: int):
    """Frozen empirical epoch parameters."""
    if h <= 18015:
        return {0, 2, 3, 4, 5}, 2621, False, "E1_5stripes"
    elif h <= 21308:
        return {0, 2, 3, 4}, 3276, False, "E2_4stripes"
    elif h <= 25023:
        return {0, 2, 3}, 3040, True, "E3a_S2S3_S0cap255"
    elif h <= 25735:
        return {0, 2, 3}, 3040, False, "E3b_S0S2S3"
    elif h <= 54316:
        return {0, 2}, 6553, False, "E4_2stripes"
    else:
        return set(), 0, False, "E5_OFFLINE"


def binom_sf(k, n, p):
    """Upper tail P(Binomial(n, p) >= k)."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    tot = 0.0
    for i in range(k, n + 1):
        tot += math.comb(n, i) * (p**i) * ((1 - p) ** (n - i))
    return min(1.0, tot)


def extract_clean_anchor_runs(blocks):
    """Group high-byte anchors, filter isolated jumps and merge compatible runs."""
    # Outside-lane blocks provide a competing counter sequence.
    out_blocks = [
        b for b in blocks if b["h"] >= 1 and (b["slot"] >= 6 or b["slot"] == 1)
    ]
    out_h = [b["h"] for b in out_blocks]

    def matches_out_track(b):
        """Check if an OUT/G1 block within +-15 heights & +-4h has EN within +-12 of b['en']
        (suggesting b belongs to an external miner's EN counter)."""
        h = b["h"]
        en = b["en"]
        t = b["t"]
        lo = bisect.bisect_left(out_h, h - 15)
        hi = bisect.bisect_right(out_h, h + 15)
        hits = 0
        for j in range(lo, hi):
            ob = out_blocks[j]
            if abs(ob["t"] - t) <= 4 * 3600 and abs(ob["en"] - en) <= 12:
                # Check directional monotonicity with h
                if (ob["h"] < h and ob["en"] <= en) or (ob["h"] > h and ob["en"] >= en):
                    hits += 1
        return hits >= 1

    # Candidate anchors: hdr79 >= 64, slot in epoch active slots, S0<=255 in E3a
    raw_anc = []
    for b in blocks:
        if b["h"] < 1 or b["h"] > 54316:
            continue
        if b["hdr79"] < 64:
            continue
        act, ceil, s0_cap, _ = epoch_info(b["h"])
        if b["slot"] not in act:
            continue
        if s0_cap and b["slot"] == 0 and b["en"] > 255:
            continue
        raw_anc.append(b)

    # First pass: segment raw_anc into non-overlapping runs
    runs = []
    cur = []
    cur_hi_en = 0
    rejected = []

    n = len(raw_anc)
    i = 0
    while i < n:
        a = raw_anc[i]
        act, ceil, _, _ = epoch_info(a["h"])

        if not cur:
            cur = [a]
            cur_hi_en = a["en"]
            i += 1
            continue

        prev = cur[-1]
        dt_hr = max(0.01, (a["t"] - prev["t"]) / 3600.0)

        # Force run break across major epoch transitions
        if epoch_info(a["h"])[3] != epoch_info(prev["h"])[3] and (
            a["h"] - prev["h"] > 5 or a["en"] < cur_hi_en
        ):
            # Only force break if there's an actual reset or multi-block gap
            if a["en"] < cur_hi_en - 10 or dt_hr > 6.0:
                runs.append(cur)
                cur = [a]
                cur_hi_en = a["en"]
                i += 1
                continue

        # Check for an isolated upward spike inside 12 hours.
        if a["en"] > cur_hi_en + max(700, 350 * dt_hr) and dt_hr < 12.0:
            # Check if next 5 anchors stay below a['en']
            below = sum(
                1
                for j in range(i + 1, min(n, i + 6))
                if raw_anc[j]["en"] < a["en"] - 100
            )
            if below >= 2:
                rejected.append((a, "high_outlier"))
                i += 1
                continue

        # Continuation or a short reversal.
        # Look ahead for a reset, a temporary reversal or a low outlier.
        if a["en"] >= cur_hi_en:
            # Check for huge time gap > 36h where EN might have reset and climbed back past cur_hi_en.
            if dt_hr > 36.0 and a["en"] < cur_hi_en + 200 and cur_hi_en < 100:
                runs.append(cur)
                cur = [a]
                cur_hi_en = a["en"]
            else:
                cur.append(a)
                cur_hi_en = max(cur_hi_en, a["en"])
            i += 1
            continue

        # Here a['en'] < cur_hi_en.
        drop = cur_hi_en - a["en"]

        # Look ahead up to nine anchors for a sustained restart.
        # A quick return to the old level can indicate a single low outlier.
        resume_old = 0
        new_mono = [a]
        for j in range(i + 1, min(n, i + 10)):
            aj = raw_anc[j]
            if aj["en"] >= cur_hi_en - 5:
                # Only count as "old run resuming" if it happens BEFORE a 3-anchor new run forms
                # AND within 48h
                if len(new_mono) < 3 and (aj["t"] - prev["t"]) < 48 * 3600:
                    resume_old += 1
                else:
                    break
            elif aj["en"] < cur_hi_en - 20:
                if (
                    aj["en"] >= new_mono[-1]["en"] - 5
                    and (aj["t"] - new_mono[-1]["t"]) < 18 * 3600
                ):
                    if aj["en"] - new_mono[-1]["en"] < max(
                        450, 350 * max(0.2, (aj["t"] - new_mono[-1]["t"]) / 3600.0)
                    ):
                        new_mono.append(aj)

        # Case 1: Genuine reset if >= 3 consecutive monotonic anchors form a new low track BEFORE old resumes.
        if len(new_mono) >= 3 and resume_old == 0:
            # Check if prev itself was a spurious high tail outlier
            if (
                len(cur) >= 2
                and cur[-1]["en"] - cur[-2]["en"] > 400
                and a["en"] >= cur[-2]["en"]
            ):
                bad = cur.pop()
                rejected.append((bad, "tail_high_outlier"))
                cur_hi_en = max(x["en"] for x in cur)
                cur.append(a)
                cur_hi_en = max(cur_hi_en, a["en"])
                i += 1
                continue
            runs.append(cur)
            cur = [a]
            cur_hi_en = a["en"]
            i += 1
            continue

        # Case 2: Small dual-thread jitter (drop <= 75 AND old level continues right away within the lookahead)
        if (
            drop <= 75
            and resume_old >= 1
            and dt_hr < 2.5
            and not (a["en"] <= 20 and cur_hi_en >= 50 and dt_hr > 0.15)
        ):
            cur.append(a)
            i += 1
            continue

        # Case 3: Isolated external low outlier (old run clearly resumes >= 1 time before 3 low anchors)
        if resume_old >= 1 and len(new_mono) < 3:
            rejected.append((a, "low_outlier"))
            i += 1
            continue

        # Case 4: Genuine reset when old run never resumes
        if resume_old == 0 and (len(new_mono) >= 2 or dt_hr >= 1.5 or drop >= 50):
            runs.append(cur)
            cur = [a]
            cur_hi_en = a["en"]
            i += 1
            continue

        # Fallback: reject isolated low outlier if old resumes, else start new run
        if resume_old >= 1:
            rejected.append((a, "low_outlier_ambig"))
        else:
            runs.append(cur)
            cur = [a]
            cur_hi_en = a["en"]
        i += 1

    if cur:
        runs.append(cur)

    # Trim isolated anchors at the run edges.
    trimmed_runs = []
    for r in runs:
        while len(r) >= 3 and (
            (
                (r[1]["t"] - r[0]["t"]) > 6 * 3600
                and (r[1]["en"] < r[0]["en"] or matches_out_track(r[0]))
            )
            or (matches_out_track(r[0]) and r[1]["en"] < r[0]["en"])
        ):
            rejected.append((r.pop(0), "trim_lead_orphan"))
        while len(r) >= 3 and (
            (r[-1]["t"] - r[-2]["t"]) > 6 * 3600 and matches_out_track(r[-1])
        ):
            rejected.append((r.pop(), "trim_tail_orphan"))
        trimmed_runs.append(r)
    runs = trimmed_runs

    # Test concentration against outside-lane blocks with byte 79 at least 64.
    out_hi79_h = [
        b["h"]
        for b in blocks
        if b["h"] >= 1 and b["hdr79"] >= 64 and (b["slot"] >= 6 or b["slot"] == 1)
    ]
    clean_runs = []
    dropped_runs = []
    for r in runs:
        if len(r) < 2:
            dropped_runs.append((r, "len<2"))
            continue
        h0, h1 = r[0]["h"], r[-1]["h"]
        n_act = len(r)
        lo_o = bisect.bisect_left(out_hi79_h, h0)
        hi_o = bisect.bisect_right(out_hi79_h, h1)
        n_out = hi_o - lo_o
        act_slots, _, _, _ = epoch_info((h0 + h1) // 2)
        # Expected fraction of uniform nonces landing in active slots vs (active + OUT+G1)
        w_act = len(act_slots) * 2500.0
        w_out = (256.0 * 256.0) - 5 * 2500.0
        p_null = w_act / (w_act + w_out)
        pval = binom_sf(n_act, n_act + n_out, p_null)
        # Keep if clearly concentrated (pval < 1e-3) OR if n_out == 0 and n_act >= 2
        if pval < 1e-3 or (n_out == 0 and n_act >= 2):
            clean_runs.append(r)
        else:
            dropped_runs.append(
                (r, f"uniform_external_p={pval:.3g}_act={n_act}_out={n_out}")
            )

    # Merge eligible adjacent runs.
    # Same epoch, next EN at least the prior end, gap below 36 hours.
    merged = []
    for r in clean_runs:
        if not merged:
            merged.append(r)
            continue
        prev = merged[-1]
        if (
            r[0]["en"] >= prev[-1]["en"]
            and (r[0]["t"] - prev[-1]["t"]) < 36 * 3600
            and epoch_info(r[0]["h"])[3] == epoch_info(prev[-1]["h"])[3]
        ):
            prev.extend(r)
        else:
            merged.append(r)

    return merged, rejected, dropped_runs


def empirical_ext_hdr79_pmf(blocks):
    pmf = {}
    for era in range(0, 56000, 5000):
        sub = [
            b["hdr79"]
            for b in blocks
            if era <= b["h"] < era + 5000 and b["h"] >= 1 and b["slot"] >= 6
        ]
        bins = [0.5] * 16
        for v in sub:
            bins[v // 16] += 1.0
        tot = sum(bins)
        pmf[era] = [x / tot / 16.0 for x in bins]
    return pmf


def classify_all(blocks, runs):
    ext_pmf = empirical_ext_hdr79_pmf(blocks)

    # Index OUT blocks for OUT-track veto
    out_blocks = [
        b for b in blocks if b["h"] >= 1 and (b["slot"] >= 6 or b["slot"] == 1)
    ]
    out_h = [b["h"] for b in out_blocks]

    def on_out_track(b):
        h, en, t = b["h"], b["en"], b["t"]
        lo = bisect.bisect_left(out_h, h - 12)
        hi = bisect.bisect_right(out_h, h + 12)
        for j in range(lo, hi):
            ob = out_blocks[j]
            if abs(ob["t"] - t) <= 3 * 3600 and abs(ob["en"] - en) <= 6:
                if (ob["h"] < h and ob["en"] <= en) or (ob["h"] > h and ob["en"] >= en):
                    return True
        return False

    ext_rate_by_500 = {}
    for lo in range(0, 55500, 500):
        out_cnt = sum(
            1
            for b in blocks
            if lo <= b["h"] < lo + 500 and b["h"] >= 1 and b["slot"] >= 6
        )
        ext_tot = out_cnt * (65536.0 / (65536.0 - 15000.0))
        ext_rate_by_500[lo] = min(0.98, max(0.02, ext_tot / 500.0))

    # Anchor ranges must be disjoint.
    run_meta = []
    for idx, r in enumerate(runs):
        # Compute local slope (median of pairwise anchor slopes)
        slopes = []
        for k in range(len(r) - 1):
            dt = (r[k + 1]["t"] - r[k]["t"]) / 3600.0
            den = r[k + 1]["en"] - r[k]["en"]
            if 0.2 <= dt <= 24.0 and den >= 0:
                slopes.append(den / dt)
        med_slope = sorted(slopes)[len(slopes) // 2] if slopes else 25.0
        # Also detect max local jitter within run (for dual-thread windows like Jan 23)
        max_jit = 0
        run_max = 0
        for a in r:
            if a["en"] < run_max:
                max_jit = max(max_jit, run_max - a["en"])
            else:
                run_max = a["en"]
        run_meta.append(
            {
                "run_id": idx + 1,
                "anchors": r,
                "h_list": [a["h"] for a in r],
                "h_start": r[0]["h"],
                "h_end": r[-1]["h"],
                "t_start": r[0]["t"],
                "t_end": r[-1]["t"],
                "en_start": r[0]["en"],
                "en_end": r[-1]["en"],
                "med_slope": med_slope,
                "max_jitter": max_jit,
            }
        )

    # Verify runs are strictly non-overlapping.
    for k in range(len(run_meta) - 1):
        require(
            run_meta[k]["h_end"] < run_meta[k + 1]["h_start"],
            f"Overlap between run {k+1} and {k+2}!",
        )

    run_starts = [rm["h_start"] for rm in run_meta]

    classified = {}
    for b in blocks:
        h = b["h"]
        if h == 0:
            continue
        sl = b["slot"]
        en = b["en"]
        t = b["t"]
        b79 = b["hdr79"]
        era = (h // 5000) * 5000
        bf_79 = (1.0 / 256.0) / ext_pmf[era][b79 // 16]
        act_slots, ceil, s0_cap, ep_name = epoch_info(h)

        if sl not in VALID_SLOTS:
            classified[h] = {
                **b,
                "label": "EXTERNAL",
                "run_id": 0,
                "p_patoshi": 0.0,
                "bf_79": bf_79,
                "reason": "slot_outside",
            }
            continue
        if sl not in act_slots:
            classified[h] = {
                **b,
                "label": "EXTERNAL_COLLISION",
                "run_id": 0,
                "p_patoshi": 0.0,
                "bf_79": bf_79,
                "reason": f"retired_slot_{ep_name}",
            }
            continue
        if s0_cap and sl == 0 and en > 255:
            classified[h] = {
                **b,
                "label": "EXTERNAL_COLLISION",
                "run_id": 0,
                "p_patoshi": 0.0,
                "bf_79": bf_79,
                "reason": "S0_EN_gt255_in_E3a",
            }
            continue

        # Locate enclosing or adjacent run via binary search on run_starts
        rpos = bisect.bisect_right(run_starts, h) - 1
        # Candidate runs: rpos (could contain h or be immediately before h) and rpos+1 (immediately after h)
        cand_ridxs = []
        if 0 <= rpos < len(run_meta):
            cand_ridxs.append(rpos)
        if 0 <= rpos + 1 < len(run_meta):
            cand_ridxs.append(rpos + 1)

        best = None  # (p_post, run_id, rel, detail)
        p_ext_500 = ext_rate_by_500[(h // 500) * 500]
        p_ext_prior = p_ext_500 * (len(act_slots) * 2500.0 / 65536.0)
        p_sat_prior = max(0.02, 1.0 - p_ext_500)
        prior_odds = p_sat_prior / max(1e-4, p_ext_prior)

        for ridx in cand_ridxs:
            rm = run_meta[ridx]
            hlist = rm["h_list"]
            pos = bisect.bisect_left(hlist, h)
            slope = rm["med_slope"]

            # Exact anchor.
            if pos < len(hlist) and hlist[pos] == h:
                best = (1.0, rm["run_id"], "ANCHOR", f"b79={b79}")
                break

            # Strictly interior to run rm.
            if 0 < pos < len(hlist):
                aL = rm["anchors"][pos - 1]
                aR = rm["anchors"][pos]
                # Use adjacent anchors, widening to local extrema for reversals.
                # Use tight envelope unless local anchors themselves show dual-thread jitter.
                local_min = min(
                    a["en"]
                    for a in rm["anchors"][max(0, pos - 2) : min(len(hlist), pos + 2)]
                )
                local_max = max(
                    a["en"]
                    for a in rm["anchors"][max(0, pos - 2) : min(len(hlist), pos + 2)]
                )
                is_jitter_zone = (aR["en"] < aL["en"]) or (
                    pos >= 2
                    and rm["anchors"][pos - 1]["en"] < rm["anchors"][pos - 2]["en"]
                )
                lo_en = local_min if is_jitter_zone else aL["en"]
                hi_en = local_max if is_jitter_zone else aR["en"]

                if lo_en <= en <= hi_en:
                    span = max(1, hi_en - lo_en + 1)
                    if en <= 50:
                        p_ext_en = min(0.85, span / 80.0)
                    elif en <= 300:
                        p_ext_en = min(0.85, span / 400.0)
                    else:
                        p_ext_en = min(0.85, span / 1800.0)

                    # Linear time interpolation residual
                    dt_tot = max(1.0, aR["t"] - aL["t"])
                    frac = max(0.0, min(1.0, (t - aL["t"]) / dt_tot))
                    en_pred = aL["en"] + frac * (aR["en"] - aL["en"])
                    resid = abs(en - en_pred)
                    bf_en = 1.0 / max(0.004, p_ext_en)

                    # Penalize if OUT-track collision AND low hdr79.
                    out_hit = on_out_track(b)
                    if out_hit and b79 < 32:
                        bf_en *= 0.08
                    if span > 120 and resid > 0.38 * span and b79 < 16:
                        bf_en *= 0.2

                    post_odds = prior_odds * bf_79 * bf_en
                    p_post = post_odds / (1.0 + post_odds)
                    cand = (
                        p_post,
                        rm["run_id"],
                        "INTERIOR",
                        f"EN[{lo_en}..{hi_en}] pred={en_pred:.1f}{' OUT_HIT' if out_hit else ''}",
                    )
                    if best is None or cand[0] > best[0]:
                        best = cand

            # Leading edge (before run start, strictly after previous run end)
            elif pos == 0:
                aR = rm["anchors"][0]
                dt_hr = (aR["t"] - t) / 3600.0
                if 0 <= dt_hr <= 3.0 and 1 <= en <= aR["en"]:
                    max_drop = max(25.0, 2.2 * slope * max(0.25, dt_hr))
                    if (aR["en"] - en) <= max_drop:
                        out_hit = on_out_track(b)
                        if out_hit:
                            continue  # Veto edge block sitting on a competing sequence.
                        span = max(5, aR["en"])
                        p_ext_en = (
                            min(0.85, span / 90.0)
                            if en <= 50
                            else min(0.85, span / 500.0)
                        )
                        bf_en = 0.65 / max(0.01, p_ext_en)
                        if dt_hr > 1.5 and b79 < 16:
                            bf_en *= 0.2
                        post_odds = prior_odds * bf_79 * bf_en
                        p_post = post_odds / (1.0 + post_odds)
                        cand = (
                            p_post,
                            rm["run_id"],
                            "LEAD_EDGE",
                            f"pre_h={aR['h']} EN={aR['en']} dt={dt_hr:.2f}h",
                        )
                        if best is None or cand[0] > best[0]:
                            best = cand

            # Trailing edge (after run end, strictly before next run start)
            elif pos == len(hlist):
                aL = rm["anchors"][-1]
                dt_hr = (t - aL["t"]) / 3600.0
                if 0 <= dt_hr <= 3.0 and aL["en"] <= en <= ceil + 10:
                    max_rise = max(25.0, 2.2 * slope * max(0.25, dt_hr))
                    if (en - aL["en"]) <= max_rise:
                        out_hit = on_out_track(b)
                        if out_hit:
                            continue  # Veto edge block sitting on a competing sequence.
                        span = max(5, en - aL["en"] + 5)
                        p_ext_en = (
                            min(0.85, span / 90.0)
                            if en <= 50
                            else min(0.85, span / 1200.0)
                        )
                        bf_en = 0.65 / max(0.01, p_ext_en)
                        if dt_hr > 1.5 and b79 < 16:
                            bf_en *= 0.2
                        post_odds = prior_odds * bf_79 * bf_en
                        p_post = post_odds / (1.0 + post_odds)
                        cand = (
                            p_post,
                            rm["run_id"],
                            "TRAIL_EDGE",
                            f"post_h={aL['h']} EN={aL['en']} dt={dt_hr:.2f}h",
                        )
                        if best is None or cand[0] > best[0]:
                            best = cand

        if best is not None:
            p_post, rid, rel, detail = best
            if rel == "ANCHOR" or p_post >= 0.90:
                lbl = "PATOSHI_HIGH"
            elif p_post >= 0.50:
                lbl = "PATOSHI_MED"
            elif p_post >= 0.10:
                lbl = "BORDERLINE"
            else:
                lbl = "EXTERNAL_COLLISION"
            classified[h] = {
                **b,
                "label": lbl,
                "candidate_run": rid,
                "run_id": rid if p_post >= 0.50 else 0,
                "p_patoshi": p_post,
                "bf_79": bf_79,
                "reason": f"{rel}:{detail}",
            }
        else:
            classified[h] = {
                **b,
                "label": "EXTERNAL_COLLISION",
                "run_id": 0,
                "p_patoshi": 0.0,
                "bf_79": bf_79,
                "reason": "off_EN_track",
            }

    # Resolve counter reversals where anchor jitter is small.
    by_run = defaultdict(list)
    for h in sorted(classified):
        c = classified[h]
        if c["label"] in ("PATOSHI_HIGH", "PATOSHI_MED"):
            by_run[c["run_id"]].append(c)

    mono_drops = 0
    for rid, rblks in by_run.items():
        rm = run_meta[rid - 1]
        if rm["max_jitter"] > 10:
            continue  # Preserve dual-thread zone
        cleaned = []
        for cb in rblks:
            if not cleaned:
                cleaned.append(cb)
                continue
            prev = cleaned[-1]
            if cb["en"] >= prev["en"]:
                cleaned.append(cb)
            else:
                p_anc = prev["reason"].startswith("ANCHOR")
                c_anc = cb["reason"].startswith("ANCHOR")
                if p_anc and not c_anc:
                    classified[cb["h"]]["label"] = "EXTERNAL_COLLISION"
                    classified[cb["h"]]["run_id"] = 0
                    classified[cb["h"]]["reason"] += "|drop_mono_vs_anc"
                    mono_drops += 1
                elif c_anc and not p_anc:
                    classified[prev["h"]]["label"] = "EXTERNAL_COLLISION"
                    classified[prev["h"]]["run_id"] = 0
                    classified[prev["h"]]["reason"] += "|drop_mono_vs_anc"
                    cleaned[-1] = cb
                    mono_drops += 1
                elif prev["p_patoshi"] >= cb["p_patoshi"]:
                    classified[cb["h"]]["label"] = "EXTERNAL_COLLISION"
                    classified[cb["h"]]["run_id"] = 0
                    classified[cb["h"]]["reason"] += "|drop_mono"
                    mono_drops += 1
                else:
                    classified[prev["h"]]["label"] = "EXTERNAL_COLLISION"
                    classified[prev["h"]]["run_id"] = 0
                    classified[prev["h"]]["reason"] += "|drop_mono"
                    cleaned[-1] = cb
                    mono_drops += 1

    return classified, run_meta, mono_drops


def rows(path):
    with path.open(encoding="utf-8", newline="") as source:
        yield from csv.DictReader(source)


def index(items):
    result = {}
    for r in items:
        h = int(r["height"])
        require(h not in result, f"Duplicate height {h}")
        result[h] = r
    return result


def stripe(c):
    return f"S{c['slot']}"


def reconcile(C, local, e):
    amounts = {h: (bal, received, n) for h, bal, received, n in e["amounts"]}
    selected = {h for h, c in C.items() if c["label"] in LABELS}
    require(
        len(amounts) == len(e["amounts"]) and set(amounts) == selected,
        "Checkpoint coverage",
    )
    flags = e["atlas"]
    require(len(flags) == 55000 and set(flags) <= {"0", "1"}, "Atlas flags")
    spent = index(e["verified"])
    require(
        set(spent) == {h for h, (bal, total, n) in amounts.items() if total > bal},
        "Snapshot flags",
    )
    clean = {h for h in selected if C[h]["label"] != EDGE}
    clean_spent = clean & spent.keys()
    audit = dict(
        total_clean_patoshi_checked=len(clean),
        total_borderline_checked=len(selected - clean),
        total_checked=len(selected),
        clean_patoshi_verified_unspent=len(clean - clean_spent),
        clean_patoshi_verified_spent=len(clean_spent),
        patoshi_high_spent=sum(C[h]["label"] == HIGH for h in clean_spent),
        patoshi_med_spent=sum(C[h]["label"] == MED for h in clean_spent),
        borderline_spent=len(spent) - len(clean_spent),
        unique_spend_txs_clean_patoshi=len(
            {spent[h]["spend_txid"] for h in clean_spent}
        ),
        clean_unspent_exact_50btc=sum(b == r == SUB for b, r, n in amounts.values()),
        unspent_50btc_plus_dust=sum(b == r and b > SUB for b, r, n in amounts.values()),
        anomalies_zero_tx=sum(n == 0 for b, r, n in amounts.values()),
    )
    require(audit == e["snapshot"], "Snapshot summary")
    canon = {}
    for txid, item in e["canonical"].items():
        require(
            double(bytes.fromhex(item["hex"]))[::-1].hex()
            == txid
            == item["json"]["txid"],
            "Canonical transaction ID",
        )
        for vin in item["json"]["vin"]:
            require(vin["vout"] == 0, "Reference input index")
            canon[vin["txid"]] = txid
    others = {h: n for h, n, t in e["coinputs"] if spent[h]["spend_txid"] == t}
    docs = {}
    review = {}
    for h, c in C.items():
        status = flags[h - 1] == "1"
        c.update(status="spent" if status else "unspent", tier=4, link="", spender="")
        past = local.get((c["cb_txid"], 0))
        if past:
            require(status, f"Early spend #{h}")
        if h not in selected:
            continue
        require(status == (h in spent), f"Status #{h}")
        c["tier"] = 2 if c["label"] == HIGH else 3
        b, r, n = amounts[h]
        require(r >= c["cb_value"] and r >= b >= 0 and n > 0, f"Balance #{h}")
        c["excess"] = b - c["cb_value"] if not status else 0
        if not status:
            continue
        row = spent[h]
        tx, sh = row["spend_txid"], int(row["spend_height"])
        require(
            row["cb_txid"] == c["cb_txid"]
            and row["label"] == c["label"]
            and ((sh, tx) if sh <= 55000 else None) == past,
            f"Spender #{h}",
        )
        c["spender"] = tx
        if canon.get(c["cb_txid"]) == tx:
            c["link"] = "reference"
            if sh in PAYMENTS:
                docs[str(h)] = dict(payment=PAYMENTS[sh], height=sh, txid=tx)
                if sh == 2754:
                    # The sole output was consumed by the documented 19.01 BTC Bohm payment.
                    (intermediate,) = e["canonical"][tx]["json"]["vout"]
                    next_height, next_tx = local[tx, 0]
                    require(
                        intermediate["value"] == SUB
                        and next_height == 2915
                        and next_tx
                        == "66ac54c1a3196e839c32c7700fbd91ee37b1ed4a53332e491bf5ddcd3901d0b1",
                        "Bohm payment path",
                    )
                    docs[str(h)].update(second_height=next_height, second_txid=next_tx)
                c.update(tier=1, link=PAYMENTS[sh])
        else:
            c["link"] = (
                "coinput_review" if int(row["spend_n_vin"]) > 1 else "single_review"
            )
            review[str(h)] = dict(
                label=c["label"],
                vin=int(row["spend_n_vin"]),
                external_count_snapshot=others[h],
                external_cluster_id=e["overlap"].get(str(h)),
            )
    require(
        {v["height"] for v in docs.values()} == set(PAYMENTS)
        and len(canon) + len(review) == len(spent),
        "Reference partition",
    )
    return dict(
        audit=audit,
        documented=docs,
        review=review,
        reference_including_documented=sorted(h for h in spent if str(h) not in review),
    )


def stats(items, den=None):
    n = len(items)
    result = dict(
        blocks=n,
        subsidy_btc=50 * n,
        reward_btc=btc(sum(c["cb_value"] for c in items)),
        spent=sum(c["status"] == "spent" for c in items),
        unspent=sum(c["status"] == "unspent" for c in items),
        unspendable=sum(c["status"] == "unspendable" for c in items),
    )
    if not n:
        result.update(active_days=0, unspent_reward_btc=btc(0))
        if den:
            result.update(network_blocks=den, network_share_pct=0.0)
        return result
    first, last = items[0], items[-1]
    width = last["h"] - first["h"] + 1
    result.update(
        first_h=first["h"],
        first_utc=first["utc"],
        last_h=last["h"],
        last_utc=last["utc"],
        active_days=len({c["utc"][:10] for c in items}),
        hdr76=[min(c["hdr76"] for c in items), max(c["hdr76"] for c in items)],
        window_blocks=width,
        window_share_pct=round(100 * n / width, 8),
        unspent_reward_btc=btc(
            sum(c["cb_value"] for c in items if c["status"] == "unspent")
        ),
    )
    if den:
        result.update(network_blocks=den, network_share_pct=round(100 * n / den, 8))
    if "excess" in first:
        result["snapshot_excess_sat"] = sum(c["excess"] for c in items)
    return result


def breakdown(items, network):
    def by_slot(group, den=None):
        return {
            "S" + str(i): stats([c for c in group if c["slot"] == i], den)
            for i in sorted(VALID_SLOTS)
        }

    result = {"total": stats(items), "lanes": by_slot(items)}
    for name in ("month", "era"):
        count = Counter(c[name] for c in network if c["h"])
        table = {}
        for key, den in sorted(count.items()):
            if key == "E5_OFFLINE":
                continue
            group = [c for c in items if c[name] == key]
            table[key] = dict(total=stats(group, den), lanes=by_slot(group, den))
        result[name] = table
    return result


def live_audit(C, local, e):
    """Validate embedded explorer observations offline, keeping script types distinct."""
    records = e["live"]
    data = {r["k"]: r["data"] for r in records if r.get("code") == 200}

    def address(key, h):
        a = data[key]
        require(
            a["address"] == C[h]["cb_addr"] and a["chain_stats"]["spent_txo_sum"] == 0,
            f"Address #{h}",
        )
        return a["chain_stats"]["funded_txo_sum"]

    def legacy(h):
        a = data["forward" + str(h)]
        require(
            a["scripthash"] == digest(bytes.fromhex(C[h]["script"])), f"Script #{h}"
        )
        s = a["chain_stats"]
        return s["funded_txo_sum"] - s["spent_txo_sum"]

    def combined(h):
        return data["combined"][C[h]["cb_addr"]]

    genesis = address("gen", 0)
    donation = legacy(0) - C[0]["cb_value"]
    nine = address("nine", 9)
    require(
        data["gen"] == data["gen2"]
        and genesis + donation + SUB == combined(0)["final_balance"],
        "Genesis reconciliation",
    )
    require(nine + legacy(9) == combined(9)["final_balance"], "#9 reconciliation")
    prev = (C[9]["cb_txid"], 0)
    steps = []
    for name in ["finney", "step181", "step182", "step183", "lasttx"]:
        tx = data[name]
        (vin,) = tx["vin"]
        payment, change = tx["vout"]
        sh = tx["status"]["block_height"]
        require(
            (vin["txid"], vin["vout"]) == prev
            and local[prev] == (sh, tx["txid"])
            and tx["status"]["confirmed"]
            and change["scriptpubkey"] == C[9]["script"]
            and vin["prevout"]["value"] == payment["value"] + change["value"],
            f"Change chain #{sh}",
        )
        steps.append(
            dict(
                height=sh,
                txid=tx["txid"],
                payment_btc=btc(payment["value"]),
                change_btc=btc(change["value"]),
            )
        )
        prev = (tx["txid"], 1)
    for k, step in zip(["ninecb", "change"], steps):
        require(
            data[k]["spent"]
            and data[k]["txid"] == step["txid"]
            and data[k]["status"]["confirmed"],
            k,
        )
    require(
        data["final"]["spent"] is False and legacy(9) == change["value"], "Final change"
    )
    sample = []
    for slot in sorted(VALID_SLOTS):
        pool = sorted(
            h
            for h, c in C.items()
            if c["slot"] == slot and c["label"] == HIGH and c["status"] == "unspent"
        )
        sample.extend(pool[i * (len(pool) - 1) // 3] for i in range(4))

    def haskoin(keys, heights):
        txs = [t for k in keys for t in data[k]]
        by_id = {t["txid"]: t for t in txs}
        require(len(by_id) == len(txs) == len(heights), "Batch size")
        for h in heights:
            c = C[h]
            t = by_id[c["cb_txid"]]
            (out,) = t["outputs"]
            require(
                t["block"] == dict(height=h, position=0)
                and t["inputs"][0]["coinbase"]
                and not t["deleted"]
                and (out["pkscript"], out["value"]) == (c["script"], c["cb_value"])
                and out["spent"] is False
                and not out["spender"],
                f"Outpoint #{h}",
            )

    haskoin(["sample"], sample)
    observations = []
    for h in sample:
        c = C[h]
        a = combined(h)
        extra = address("addr" + str(h), h)
        require(
            a["final_balance"] == a["total_received"] >= c["cb_value"] + extra,
            f"Sample #{h}",
        )
        observations.append(
            dict(
                height=h,
                stripe=stripe(c),
                address=c["cb_addr"],
                balance_btc=btc(a["final_balance"]),
                excess_sat=a["final_balance"] - c["cb_value"],
                p2pkh_sat=extra,
                coinbase_unspent=True,
            )
        )

    def distribution(field):
        xs = [o[field] for o in observations]
        return dict(
            total_sat=sum(xs),
            mean_sat=statistics.mean(xs),
            median_sat=statistics.median(xs),
        )

    top = sorted(
        (c for c in C.values() if c.get("excess", 0) > 0), key=lambda c: -c["excess"]
    )[:6]
    leaders = [
        dict(
            height=c["h"],
            address=c["cb_addr"],
            snapshot_excess_sat=c["excess"],
            live_p2pkh_sat=address("addr" + str(c["h"]), c["h"]),
        )
        for c in top
    ]
    group = index(e["fork"])
    for h, r in group.items():
        c = C[h]
        require(
            r["txid"] == c["cb_txid"]
            and r["vout"] == "0"
            and r["script_hex"] == c["script"]
            and all(
                r[k] == ("[F] spent" if h == 9 else "[F] unspent")
                for k in ("BTC", "BCH", "BSV")
            ),
            f"Fork sample #{h}",
        )
    fork = sorted(group.keys() - {9})
    require(9 in group and len(fork) == 83, "Fork sample coverage")
    for chain in ["btc", "bch"]:
        haskoin([k for k in data if k.startswith(chain)], fork)
    entries = [
        item
        for k, values in data.items()
        if k.startswith(("bsv", "retry"))
        for item in values
    ]
    scripts = {z["script"]: z for z in entries}
    require(len(scripts) == len(entries) == len(fork), "BSV coverage")
    for h in fork:
        c = C[h]
        z = scripts[reversed_script_id(c)]
        matches = [
            u for u in z["result"] if u["tx_hash"] == c["cb_txid"] and u["tx_pos"] == 0
        ]
        require(
            not z["error"]
            and len(matches) == 1
            and matches[0]["height"] == h
            and matches[0]["value"] == c["cb_value"]
            and matches[0]["isSpentInMempoolTx"] is False,
            f"BSV #{h}",
        )
    return dict(
        start=records[0]["utc"],
        end=records[-1]["utc"],
        requests=len(records),
        response_codes=dict(Counter(str(r["code"]) for r in records)),
        genesis=dict(
            address=C[0]["cb_addr"],
            p2pkh_btc=btc(genesis),
            transactions=data["gen"]["chain_stats"]["tx_count"],
            outputs=data["gen"]["chain_stats"]["funded_txo_count"],
            p2pk_after_genesis_btc=btc(donation),
            post_genesis_combined_btc=btc(genesis + donation),
            combined_index=combined(0),
        ),
        block9=dict(
            address=C[9]["cb_addr"],
            p2pkh_btc=btc(nine),
            transactions=data["nine"]["chain_stats"]["tx_count"],
            combined_index=combined(9),
            balance_btc=btc(nine + legacy(9)),
            change_chain=steps,
            final_unspent=True,
        ),
        sample=observations,
        combined_excess=distribution("excess_sat"),
        p2pkh=distribution("p2pkh_sat"),
        leaders=leaders,
        unspent_on_all_three=fork,
        fork_labels=dict(Counter(C[h]["label"] for h in fork)),
        usd_per_btc=data["price"]["USD"],
        price_utc=utc(data["price"]["time"]),
    )


def reversed_script_id(c):
    """WhatsOnChain uses the reversed bytes of one SHA-256 script digest."""
    return sha256(bytes.fromhex(c["script"])).digest()[::-1].hex()


def ledger(items):
    stream = io.StringIO(newline="")
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(
        "height utc tier stripe run_id extraNonce hdr76 hdr77 hdr78 hdr79 address btc_reward spent_status label link spend_txid external_cluster_id held_out".split()
    )
    for c in items:
        w.writerow(
            [
                c["h"],
                c["utc"],
                c["tier"],
                stripe(c) if c["h"] else "",
                c["run_id"],
                c["en"],
                *[c[f"hdr{i}"] for i in range(76, 80)],
                c["cb_addr"],
                btc(c["cb_value"]),
                c["status"],
                c["label"],
                c["link"],
                c["spender"],
                c["conflict"],
                int(c["held_out"]),
            ]
        )
    return stream.getvalue().encode()


def compute(C, B, L, E, M):
    audit = reconcile(C, L, E)
    C[0] = dict(
        B[0],
        label="GENESIS",
        tier=0,
        run_id=0,
        status="unspendable",
        link="",
        spender="",
        reason="Genesis",
    )
    network = [C[h] for h in range(len(B))]
    for c in network:
        c["utc"] = utc(c["t"])
        c["month"] = c["utc"][:7]
        c["era"] = epoch_info(c["h"])[3]
        c["conflict"] = E["overlap"].get(str(c["h"]), "")
        c["held_out"] = bool(c["conflict"] or str(c["h"]) in audit["review"])
    live = live_audit(C, L, E)
    items = [c for c in network if c["tier"] < 4]
    require(
        len({c["cb_addr"] for c in items}) == len(items), "Duplicate ledger address"
    )
    tiers = {
        name: stats([c for c in network if c["tier"] == i])
        for i, name in enumerate(TIERS)
    }
    strict = [c for c in items if c["tier"] == 2]
    bands = {}
    for name, labels in [
        ("strict", [HIGH]),
        ("best", [HIGH, MED]),
        ("ceiling", LABELS),
    ]:
        bucket = [c for c in items if c["label"] in labels]
        kept = [c for c in bucket if str(c["h"]) not in audit["review"]]
        s = stats(bucket)
        s.update(
            plus_genesis_blocks=len(bucket) + 1,
            plus_genesis_reward_btc=btc(SUB + sum(c["cb_value"] for c in bucket)),
            unspent_usd=str(Decimal(s["unspent_reward_btc"]) * live["usd_per_btc"]),
            without_review=stats(kept),
            screened=stats([c for c in bucket if not c["held_out"]]),
        )
        bands[name] = s
    clean = [c for c in items if c["label"] in (HIGH, MED)]
    model = set(E["alternate_heights"])
    selected = {c["h"] for c in items}
    compare = dict(
        alternate_count=len(model),
        common=len(model & selected),
        only_alternate=sorted(model - selected),
        only_here=sorted(selected - model),
        other_assignments=E["overlap"],
    )
    return dict(
        raw_blocks=len(network),
        labels=dict(Counter(c["label"] for c in network)),
        runs=len(M),
        run_bounds=run_bounds(clean, M),
        gross_model=gross_model(network),
        tiers=tiers,
        bands=bands,
        by_label={k: stats([c for c in items if c["label"] == k]) for k in LABELS},
        tier2=breakdown(strict, network),
        high_med=breakdown(clean, network),
        fees_sat={
            str(c["h"]): c["cb_value"] - SUB for c in items if c["cb_value"] != SUB
        },
        alternate_model=compare,
        live=live,
        **audit,
    ), ledger(items)


# Pin the dated inputs independently of the supplied summary. Checksums detect
# accidental changes. They do not authenticate a publisher or certify identity.
SNAPSHOT = "ca351cf8aa03f2c83cfd297a47dc7343beb2cfbe237804a2846bf822c8d34416"


def inspect(c, meta):
    rid = c.get("candidate_run", c["run_id"])
    slope = (
        f"{meta[rid-1]['med_slope']:.5f} extraNonce/hour (anchor median)"
        if rid
        else "n/a (no candidate run)"
    )
    reason = c["reason"]
    if c["h"] == 0:
        why = "Genesis is outside the model. Its original reward never entered the spendable set."
    elif reason == "slot_outside":
        why = "The nonce is outside all five allowed stripes."
    elif reason.startswith("retired"):
        why = "This stripe is inactive in the configured epoch."
    elif reason.startswith("S0_EN"):
        why = "The counter exceeds the S0 cap of 255 for this epoch."
    elif reason == "off_EN_track":
        why = "No nearby run accepted the counter under the timing, envelope and external-track rules."
    elif "drop_mono" in reason:
        why = "A counter reversal lost the monotonicity check."
    elif reason.startswith("ANCHOR"):
        why = "Byte 79 is at least 64 and this anchor survived the run and concentration checks."
    else:
        why = "The counter fits a run or its edge. Score cutoffs are 0.90 high, 0.50 medium and 0.10 borderline."
    print(f"#{c['h']} {c['utc']} | tier {c['tier']} {TIERS[c['tier']]} | {c['label']}")
    print(
        f"stripe {stripe(c) if c['h'] else 'n/a'} | hdr76..79 {[c[f'hdr{i}'] for i in range(76,80)]} | extraNonce {c['en']}"
    )
    print(
        f"run {c['run_id']} | candidate {rid} | slope {slope} | score {c.get('p_patoshi','n/a')}"
    )
    print(why, reason)
    print(
        f"address {c['cb_addr']} | {btc(c['cb_value'])} BTC | spent_status {c['status']}"
    )
    print(f"outpoint {c['cb_txid']}:0")
    if c["link"]:
        print("Evidence group", c["link"], c["spender"])
    if c["held_out"]:
        print(
            "Held out of screened totals due to a spend review or conflicting assignment.",
            "External cluster ID",
            c["conflict"] or "none",
        )
    if c["tier"] == 4:
        print("Excluded from this model. Spend flag from the frozen index.")
    if c["tier"] == 1:
        print("Reward traced to a documented payment, removed from tier 2.")
    if c["tier"] in (2, 3):
        print(
            "Pattern attribution only. A matching header does not establish ownership."
        )


DB_NAME = "blocks_0_55000.sqlite"
DB_HASH = "37b21ccb7d922e1d98d9874df87c5968f7d2d24cee7ad0a79113adc5bdedcf27"
BENSIG_HASH = "f649579e286085325a881bec1168e88bbb6f5d67e10b7ef8cb5c65e916a34a2e"
DIFF = DATA / "bensig_reconciliation_diff.csv"
ADDITIONS = DATA / "additions_audit.csv"
SPENDS = DATA / "spent_rewards_audit.csv"
ARCHIVE = DATA / (DB_NAME + ".gz")


def run_bounds(main, metadata):
    groups = defaultdict(list)
    for c in main:
        groups[c["run_id"]].append(c["h"])
    require(set(groups) == set(range(1, 128)) and len(metadata) == 127, "Run coverage")
    return [
        dict(
            run=i,
            first=hs[0],
            last=hs[-1],
            count=len(hs),
            anchors=len(metadata[i - 1]["anchors"]),
        )
        for i, hs in sorted(groups.items())
    ]


def gross_model(blocks):
    """Invert binomial tails on four fixed intervals, separately from scoring."""

    def cdf(n, k, p):
        # P(X <= k) via the recurrence for adjacent probability masses.
        if k < 0:
            return 0.0
        if k >= n:
            return 1.0
        # Sum from the side away from the mode to avoid underflow in the first term.
        if k > n * p:
            return 1.0 - cdf(n, n - k - 1, 1.0 - p)
        log_mass = (
            math.lgamma(n + 1)
            - math.lgamma(k + 1)
            - math.lgamma(n - k + 1)
            + k * math.log(p)
            + (n - k) * math.log1p(-p)
        )
        mass = total = math.exp(log_mass)
        for i in range(k, 0, -1):
            mass *= i / (n - i + 1) * (1 - p) / p
            total += mass
            if mass < total * 1e-16:
                break
        return total

    def first(lo, hi, condition):
        while lo < hi:
            mid = (lo + hi) // 2
            if condition(mid):
                hi = mid
            else:
                lo = mid + 1
        return lo

    result = []
    start = 1
    for end, lanes in [(18004, 5), (21296, 4), (25735, 3), (54316, 2)]:
        n = end - start + 1
        p = lanes * 2500 / 65536
        active = [0, 2, 3, 4, 5][:lanes]
        outside = sum(b["slot"] not in active for b in blocks[start : end + 1])
        # For m background blocks, X counts those falling inside the lanes.
        # Observing O outside implies X=m-O. Invert both tests at 0.05/8.
        alpha = 0.05 / 8
        lo = first(outside, n, lambda m: cdf(m, m - outside, p) >= alpha)
        hi = first(outside, n + 1, lambda m: cdf(m, m - outside - 1, p) > 1 - alpha) - 1
        result.append(
            dict(first=start, last=end, outside=outside, low=n - hi, high=n - lo)
        )
        start = end + 1
    require(
        [sum(r[k] for r in result) for k in ("low", "high")] == [22273, 22813],
        "Conditional gross count",
    )
    return result


def check_fields(row, **expected):
    for key, value in expected.items():
        require(
            row[key] == str(value), f"#{row['height']} {key}: {row[key]} != {value}"
        )


def lane(c):
    return stripe(c) if c["slot"] <= 5 else "OUT" + str(c["slot"])


def compare_lists(blocks, main, spent):
    diff = index(rows(DIFF))
    plus = {h for h, r in diff.items() if r["comparison"] == "only_in_ours"}
    minus = {h for h, r in diff.items() if r["comparison"] == "only_in_bensig"}
    require(
        len(diff) == 729
        and len(plus) == 572
        and len(minus) == 157
        and plus <= main
        and not minus & main,
        "Comparison membership",
    )
    public = (main - plus) | minus
    # Recover the public inventory in its original order and CSV formatting.
    original = "Block Height,Output Index,Address/Pubkey,Amount (BTC),Script Type\n"
    original += "".join(
        f"{h},0,{blocks[h]['script'][2:-2]},{blocks[h]['cb_value']/SAT},p2pk\n"
        for h in sorted(public)
    )
    require(digest(original.encode()) == BENSIG_HASH, "BenSig original CSV digest")
    require(
        len(public) == 21953
        and len(main) - len(public) == 415
        and len(main - spent) - len(public - spent) == 416
        and (len(plus & spent), len(minus & spent), len(main & public & spent))
        == (14, 15, 20),
        "Mined and unspent deltas",
    )
    for h, r in diff.items():
        c = blocks[h]
        check_fields(
            r,
            ours=int(h in main),
            bensig=int(h in public),
            window="early" if h <= 49973 else "late",
            utc=c["utc"],
            ntime=c["t"],
            stripe=lane(c),
            extranonce=c["en"],
            nonce=sum(c[f"hdr{i}"] << (8 * (i - 76)) for i in range(76, 80)),
            label=c["label"],
            reason=c["reason"],
            run_id=c["run_id"],
            score=round(c["p_patoshi"], 7),
            cb_txid=c["cb_txid"],
            cb_value_sat=c["cb_value"],
            cb_addr=c["cb_addr"],
            block_hash=c["block_hash"],
            spent_status="spent" if h in spent else "unspent_snapshot",
            **{f"hdr{i}": c[f"hdr{i}"] for i in range(76, 80)},
        )
    tail = {h for h in plus if h > 49973}
    peers = set(range(49974, 54317)) - tail
    require(
        len(tail) == 350
        and tail & spent == {53003}
        and len(peers & spent) == 3366
        and len(peers) == 3993,
        "Spring comparison",
    )
    counts = (len(plus), len(minus), len(main) - len(public),
              len(main - spent) - len(public - spent))
    return diff, public, plus, counts


def check_additions(blocks, main, plus, spent):
    additions = index(rows(ADDITIONS))
    require(additions.keys() == plus, "Additions coverage")
    groups = defaultdict(list)
    for h in sorted(main):
        groups[blocks[h]["run_id"]].append(h)
    clock = [0]
    for h in range(len(blocks)):
        clock.append(clock[-1] + blocks[h]["tx_count"])
    for h, r in additions.items():
        c = blocks[h]
        group = groups[c["run_id"]]
        pos = group.index(h)
        key = clock[h] - c["en"]
        witnesses = [
            j
            for j in range(max(1, h - 100), min(len(blocks), h + 101))
            if blocks[j]["slot"] not in VALID_SLOTS
            and abs(clock[j] - blocks[j]["en"] - key) <= 2
        ]
        check_fields(
            r,
            group="tail" if h > 49973 else "early",
            run=c["run_id"],
            slot=c["slot"],
            EN=c["en"],
            label=c["label"],
            score=round(c["p_patoshi"], 6),
            reason=c["reason"],
            spent=int(h in spent),
            cb_txid=c["cb_txid"],
            prev=group[pos - 1] if pos else "",
            next=group[pos + 1] if pos + 1 < len(group) else "",
            stock_witnesses=" ".join(map(str, witnesses)),
            **{f"hdr{i}": c[f"hdr{i}"] for i in range(76, 80)},
        )


def serialize_payment(tx):
    """The reference transactions use legacy serialization and small counts."""

    def script(value):
        raw = bytes.fromhex(value)
        require(len(raw) < 253, "Unexpected script size")
        return bytes([len(raw)]) + raw

    raw = struct.pack("<IB", tx["version"], len(tx["vin"]))
    for vin in tx["vin"]:
        raw += bytes.fromhex(vin["txid"])[::-1] + struct.pack("<I", vin["vout"])
        raw += script(vin["scriptsig"]) + struct.pack("<I", vin["sequence"])
    raw += bytes([len(tx["vout"])])
    for out in tx["vout"]:
        raw += struct.pack("<Q", out["value"]) + script(out["scriptpubkey"])
    return raw + struct.pack("<I", tx["locktime"])


def payment_series(evidence, local, audit):
    series = evidence["series"]
    require(set(series) == {f"S{i:02}" for i in range(1, 16)}, "Payment register")
    full = {k: v["json"] for k, v in evidence["canonical"].items()}
    for record in evidence["live"]:
        if record["k"] in ("step181", "step182", "step183", "lasttx"):
            tx = record["data"]
            full[tx["txid"]] = tx
    require(len(full) == 13, "Full transaction coverage")
    values = {}
    for name, r in series.items():
        txid = r["txid"]
        amounts = [int(Decimal(o["btc"]) * SAT) for o in r["outputs"]]
        values[name] = amounts
        if name not in ("S10", "S14"):
            tx = full[txid]
            require(
                double(serialize_payment(tx))[::-1].hex() == txid
                and tx["status"]["block_height"] == r["height"]
                and [f"{v['txid']}:{v['vout']}" for v in tx["vin"]] == r["inputs"]
                and [o["value"] for o in tx["vout"]] == amounts
                and sum(v["prevout"]["value"] for v in tx["vin"]) == sum(amounts),
                f"Transaction {name}",
            )
        for source in r["inputs"]:
            prev, index_str = source.split(":")
            if r["height"] <= 55000:
                require(
                    local[prev, int(index_str)] == (r["height"], txid),
                    f"Early input {name}",
                )
        if name in ("S02", "S03", "S04", "S05", "S14"):
            parent, idx = r["sources"][0].split(":")
            require(
                r["inputs"] == [series[parent]["txid"] + ":" + idx]
                and sum(amounts)
                == int(Decimal(series[parent]["outputs"][int(idx)]["btc"]) * SAT),
                f"Reused output {name}",
            )
        elif name != "S10":
            source_rewards = [r for r in audit.values() if r["series"] == name]
            require(
                sorted(r["inputs"])
                == sorted(x["cb_txid"] + ":0" for x in source_rewards)
                and all(x["txid"] == txid for x in source_rewards)
                and sum(amounts) == SUB * len(source_rewards),
                f"Funding {name}",
            )
    require(
        [values[k][1] for k in ["S01", "S02", "S03", "S04", "S05"]]
        == [n * SAT for n in [40, 30, 29, 28, 18]],
        "Finney change chain",
    )
    named = sum(values[k][0] for k in ["S01", "S06", "S07", "S09", "S14"])
    other = sum(values[k][0] for k in ["S02", "S03", "S04", "S05"])
    change = sum(values[k][1] for k in ["S05", "S06", "S14"])
    require(
        (named, other, change) == (20401000000, 22 * SAT, 7399000000)
        and named + other + change == 6 * SUB
        and values["S10"] == [3251000000],
        "Documented payment totals",
    )
    observations = evidence["spot_checks"]["observations"]
    for name, i in [("S05", 1), ("S06", 1), ("S14", 1), ("S13", 0), ("S15", 0)]:
        key = f"{series[name]['txid']}/outspend/{i}"
        require(
            observations[key]["spent"] is False
            and series[name]["outputs"][i]["spent"] is False,
            f"Change or July output {name}",
        )


def check_spends(blocks, local, evidence, public, main, spent, diff):
    audit = index(rows(SPENDS))
    candidates = {h for h, c in blocks.items() if c["label"] in LABELS}
    require(
        set(audit) == (public | candidates) & spent and len(audit) == 58,
        "Spend audit membership",
    )
    counts = Counter(r["grade"] for r in audit.values())
    require(
        counts == dict(A=6, B=14, C=37, D=1)
        and len({r["txid"] for r in audit.values()}) == 45,
        "Spend partition",
    )
    grades = {
        "A": "documented_2009",
        "B": "plausible_2010",
        "C": "likely_external",
        "D": "unresolved",
    }
    documented = {h for h in main if blocks[h]["tier"] == 1}
    plausible = {h for h in main if blocks[h]["link"] == "reference"}
    require(len(documented) == 6 and len(plausible) == 14, "Reference inputs")
    for h, r in audit.items():
        c = blocks[h]
        tx = evidence["transactions"][r["txid"]]
        grade = (
            "A"
            if h in documented
            else "B"
            if h in plausible
            else "D"
            if h == 48395
            else "C"
        )
        cohort = (
            "main" if h in main else "borderline" if h in candidates else "excluded"
        )
        outside = set(tx["outside_clean_0_55000"]) - {h}
        off_slot = sum(blocks[x]["slot"] not in VALID_SLOTS for x in outside)
        expected = (tx["height"], r["txid"]) if tx["height"] <= 55000 else None
        require(
            h in tx["audited"]
            and grade == tx["grade"]
            and local.get((c["cb_txid"], 0)) == expected
            and set(tx["clean"]) <= main
            and not set(tx["outside_clean_0_55000"]) & main
            and len(tx["clean"])
            + len(tx["outside_clean_0_55000"])
            + len(tx["later_cb"])
            + tx["other_inputs"]
            == tx["vin"],
            f"Spend #{h}",
        )
        check_fields(
            r,
            grade=grade,
            bucket=grades[grade],
            cohort=cohort,
            date=c["utc"],
            label=c["label"],
            in_bensig=h in public,
            stripe=lane(c),
            extraNonce=c["en"],
            hdr76=c["hdr76"],
            hdr79=c["hdr79"],
            run_id=c["run_id"],
            classifier_reason=c["reason"],
            cb_txid=c["cb_txid"],
            coinbase_btc=50,
            spend_date=tx["utc"],
            spend_height=tx["height"],
            vin=tx["vin"],
            co_clean=len(set(tx["clean"]) - {h}),
            co_spent_non_patoshi_count=len(outside),
            co_outside_five_slots=off_slot,
            co_cb_55001_100000=len(tx["later_cb"]),
            other_inputs=tx["other_inputs"],
        )
        if h in candidates:
            require(c["spender"] == r["txid"], f"Ledger spender #{h}")
        if h in diff:
            check_fields(
                diff[h],
                spend_height=tx["height"],
                spend_txid=r["txid"],
                spend_utc=tx["utc"],
            )
    may = {h for h, r in audit.items() if r["series"] in ("S11", "S12")}
    top = sorted(
        main, key=lambda h: bytes.fromhex(blocks[h]["cb_txid"])[::-1], reverse=True
    )[:18]
    require(
        len(may) == 12
        and may <= set(top)
        and all(blocks[h]["cb_txid"].endswith("ff") for h in may),
        "May input order",
    )
    payment_series(evidence, local, audit)
    return counts


OUTPOINTS = DATA / "satoshi_outpoints_pubkeys.csv.gz"
EXCLUSIONS = DATA / "disputed_exclusions_52.csv"
ORDINARY = DATA / "payments_2009_all.csv"
PAYLOADS = (ARCHIVE, CSV, DIFF, ADDITIONS, SPENDS, OUTPOINTS, EXCLUSIONS, ORDINARY)
CENSUS = "2026-12-19"

# Supplied intersection of the four public lists. BenSig membership is replayed locally.
DISPUTED = (
    77, 80, 81, 128, 184, 1410, 1431, 1433, 1449, 1450, 1481, 1517, 1529,
    1530, 1537, 1544, 1545, 1554, 1581, 1588, 1596, 1626, 1641, 1655, 1658,
    1666, 1670, 1676, 1694, 1710, 1712, 1718, 1727, 1795, 1812, 1824, 1840,
    1850, 1852, 1854, 1862, 1866, 1867, 1877, 1921, 3743, 11003, 11004,
    19114, 19115, 19371, 27449,
)


def csv_bytes(columns, records):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns.split())
    writer.writerows(records)
    return stream.getvalue().encode()


def outpoint_csv(blocks):
    selected = [blocks[h] for h in range(len(blocks)) if blocks[h]["tier"] < 4]
    require(len(selected) == len({c["cb_txid"] for c in selected}) == 22430,
            "Candidate outpoint coverage")
    return csv_bytes(
        "height block_hash utc coinbase_txid vout satoshis script_type pubkey_hex "
        "script_pubkey_hex address label stripe run_id spent_status spend_txid census_date",
        ((c["h"], c["block_hash"], c["utc"], c["cb_txid"], 0, c["cb_value"],
          "p2pk", c["script"][2:-2], c["script"], c["cb_addr"], c["label"],
          stripe(c) if c["h"] else "", c["run_id"], c["status"], c["spender"], CENSUS)
         for c in selected),
    )


def exclusion_note(h):
    if h in (80, 81):
        return "Early restart at #79–81 (extraNonce 3, 4, 5)."
    if 1410 <= h <= 1921:
        return "Overlapping counters in the January 23–26 window."
    if h in (11003, 11004):
        return "Trailing edge after #11002, before the reset at #11007."
    if h in (19114, 19115):
        return "Competing-track veto despite ordered adjacent counters."
    if h == 3743:
        return "Counter exceeds both neighboring main counters."
    if h == 77:
        return "Both neighboring main counters are 11."
    return "Low counter between two main runs."


def exclusion_csv(blocks, main, diff):
    require(len(set(DISPUTED)) == len(DISPUTED) == 52, "Disputed height coverage")
    heights = sorted(main)
    records = []
    for h in DISPUTED:
        c = blocks[h]
        require(c["label"] not in LABELS and c["status"] == "unspent",
                f"Disputed classification or census #{h}")
        i = bisect.bisect_left(heights, h)
        prev, nxt = heights[i - 1], heights[i]
        check_fields(diff[h], comparison="only_in_bensig", spent_status="unspent_snapshot",
                     prev_h=prev, prev_en=blocks[prev]["en"], next_h=nxt, next_en=blocks[nxt]["en"])
        records.append((h, c["utc"], lane(c), c["hdr79"], c["en"], c["cb_addr"],
                        btc(c["cb_value"]), c["label"], c["reason"], c["status"],
                        prev, blocks[prev]["en"], nxt, blocks[nxt]["en"], exclusion_note(h)))
    return csv_bytes(
        "height utc stripe hdr79 extraNonce address reward_btc classifier_label "
        "exclusion_reason spent_status prev_patoshi_h prev_patoshi_en next_patoshi_h next_patoshi_en note",
        records,
    )


def payment_csv(blocks, local, series, main):
    # local preserves early_spends row order, including same-block dependencies.
    year = {h for h, c in blocks.items() if 1230768000 <= c["t"] < 1262304000}
    require(year == set(range(32490)), "2009 UTC block coverage")
    rewards = {blocks[h]["cb_txid"]: h for h in year}
    heights = {}
    inputs = defaultdict(list)
    for source, (h, txid) in local.items():
        if h in year:
            require(heights.setdefault(txid, h) == h, "Repeated transaction height")
            inputs[txid].append(source)
    require(len(inputs) == sum(blocks[h]["tx_count"] - 1 for h in year) == 219,
            "2009 ordinary transaction count")
    fees = {h: blocks[h]["cb_value"] - SUB for h in year if blocks[h]["cb_value"] != SUB}
    require(fees == {2817: 201000000, 12983: 3000000, 14047: 10000000, 19863: 14000000,
                     20770: 13000000, 23079: 12000000, 25468: 12000000, 28507: 22000000},
            "2009 block fees")
    codes = {r["txid"]: k for k, r in series.items() if r["height"] in year}
    require(set(codes.values()) == {f"S{i:02}" for i in (*range(1, 11), 14)}
            and codes.keys() <= inputs.keys(), "2009 payment series")

    target = "a3b0e9e7cddbbe78270fa4182a7675ff00b92872d8df7d14265a2b1e379a9d33"
    via_h, via = local[series["S04"]["txid"], 0]
    require(via_h == 187 and heights[target] == 496
            and inputs[via] == [(series["S04"]["txid"], 0)]
            and sorted(inputs[target]) == sorted([(via, 0), (series["S05"]["txid"], 0),
                                                   (blocks[360]["cb_txid"], 0)])
            and blocks[360]["cb_value"] == SUB
            and [Decimal(series[k]["outputs"][0]["btc"]) for k in ("S04", "S05")] == [1, 10],
            "Convergence inputs at #496")
    first, second, third = [tx for tx in inputs if heights[tx] == 2817]
    for parent, child in ((first, second), (second, third)):
        require(sorted(inputs[child]) == [(parent, 0), (parent, 1)], "Self-transfer chain #2817")

    records = []
    origins = {**rewards, **heights}
    for tx in sorted(inputs, key=heights.get):
        h = heights[tx]
        funding = sorted(origins[t] for t, _ in inputs[tx])
        # Count only direct main coinbase inputs, never inferred ownership of change.
        count = sum(v == 0 and rewards.get(t) in main for t, v in inputs[tx])
        category, note = "ordinary", ""
        if tx in codes:
            category = codes[tx]
            note = series[category]["recipient"]
        elif tx == via:
            category, note = "intermediate", "S04 output 0 from #183, spent at #496."
        elif tx == target:
            # Ordinary output scripts and amounts are not stored in early_spends.
            category = "convergence"
            note = "1 BTC from #183 via #187 + 10 BTC from #248 + 50 BTC reward from #360 into one 61 BTC output."
        elif h == 2817:
            category = "self-transfer"
            note = f"Self-transfer {(first, second, third).index(tx) + 1} of 3. "
        if h in fees:
            note += f"Block #{h} total fees: {Decimal(fees[h])/SAT:.2f} BTC."
        records.append((h, blocks[h]["utc"], tx, len(funding), ";".join(map(str, funding)),
                        count, category, note))
    return csv_bytes(
        "height utc txid input_count funding_heights patoshi_input_count category note", records
    )


def check_exports(blocks, local, evidence, main, diff):
    require(evidence["snapshot_date"] == CENSUS, "Export census date")
    packed = OUTPOINTS.read_bytes()
    require(packed[:8] == bytes.fromhex("1f8b080000000000"), "Outpoint gzip flags or mtime")
    require(gzip.decompress(packed) == outpoint_csv(blocks), "Outpoint export mismatch")
    require(EXCLUSIONS.read_bytes() == exclusion_csv(blocks, main, diff), "Disputed exclusions mismatch")
    require(ORDINARY.read_bytes() == payment_csv(blocks, local, evidence["series"], main),
            "2009 payment export mismatch")


def replay(db, evidence):
    require(digest(db.read_bytes()) == DB_HASH, "SQLite fingerprint")
    raw, local = load_blocks(db)
    # Restrict input to the mining fields even when more metadata is available.
    mining = [{k: b[k] for k in ("h", "t", "en", "slot", "hdr79")} for b in raw]
    anchors, _, _ = extract_clean_anchor_runs(mining)
    blocks, metadata, _ = classify_all(mining, anchors)
    for h, c in blocks.items():
        c.update(raw[h])
    result, plain = compute(blocks, raw, local, evidence, metadata)
    require(
        gzip.decompress(CSV.read_bytes()) == plain and plain.count(b"\n") == 22431,
        "Ledger differs from replay",
    )
    main = {h for h, c in blocks.items() if c["label"] in (HIGH, MED)}
    spent = {h for h, c in blocks.items() if c["status"] == "spent"}
    diff, public, plus, comparison = compare_lists(blocks, main, spent)
    check_exports(blocks, local, evidence, main, diff)
    check_additions(blocks, main, plus, spent)
    grades = check_spends(blocks, local, evidence, public, main, spent, diff)
    require(
        [
            result["bands"][k]["unspent_reward_btc"]
            for k in ("strict", "best", "ceiling")
        ]
        == ["1104802.49000000", "1116702.49000000", "1119302.49000000"],
        "Threshold balances",
    )
    unspent = main - spent
    fees = {
        h: blocks[h]["cb_value"] - SUB for h in unspent if blocks[h]["cb_value"] != SUB
    }
    require(
        fees == {2817: 201000000, 19863: 14000000, 23079: 12000000, 28507: 22000000}
        and sum(fees.values()) == 249000000,
        "Fees",
    )
    require(
        len(main) == 22368
        and len(unspent) == 22334
        and sum(blocks[h]["cb_value"] for h in unspent) == 111670249000000,
        "Unspent original coinbase value",
    )
    return result, plain, blocks, metadata, comparison, grades


def fingerprints(result, plain):
    return dict(
        db=DB_HASH,
        csv=digest(plain),
        evidence=SNAPSHOT,
        verifier=digest(Path(__file__).read_bytes()),
        results=digest(canonical(result)),
        files={
            p.name: digest(p.read_bytes())
            for p in PAYLOADS
        },
    )


def manifest():
    hashes = {p.name: digest(p.read_bytes()) for p in (*PAYLOADS, SUMMARY)}
    hashes[DB_NAME] = DB_HASH
    hashes["../verify.py"] = digest(Path(__file__).read_bytes())
    return "".join(f"{hashes[name]}  {name}\n" for name in sorted(hashes))


def check_manifest():
    require((DATA / "SHA256SUMS.txt").read_bytes() == manifest().encode(),
            "SHA256SUMS.txt mismatch")


def check_rpc(url, blocks, sample, series):
    """Query only loopback Bitcoin Core. Never follow redirects or use proxies."""
    import base64
    import urllib.request
    from urllib.parse import unquote, urlsplit

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    parts = urlsplit(url)
    hosts = {"localhost": "127.0.0.1", "127.0.0.1": "127.0.0.1", "::1": "[::1]"}
    require(parts.scheme == "http" and parts.hostname in hosts
            and parts.path in ("", "/") and not parts.query and not parts.fragment,
            "RPC requires a local HTTP URL on 127.0.0.1, localhost or [::1]")
    endpoint = f"http://{hosts[parts.hostname]}:{parts.port or 8332}/"
    headers = {"Content-Type": "application/json"}
    if parts.username is not None:
        auth = unquote(parts.username) + ":" + unquote(parts.password or "")
        headers["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    checks = [(f"#{r['height']}", blocks[r["height"]]["cb_txid"], 0,
               blocks[r["height"]]["status"]) for r in sample]
    require(len(checks) == 20, "RPC sample size")
    for code in ("S05", "S06", "S14"):
        record = series[code]
        status = "spent" if record["outputs"][1]["spent"] else "unspent"
        checks.append((code, record["txid"], 1, status))

    print(f"RPC         gettxout (confirmed chain only) | census {CENSUS} vs live")
    for i, (name, txid, vout, status) in enumerate(checks):
        body = canonical(dict(jsonrpc="1.0", id=i, method="gettxout", params=[txid, vout, False]))
        request = urllib.request.Request(endpoint, data=body, headers=headers)
        with opener.open(request, timeout=10) as response:
            reply = json.load(response)
        require(reply.get("id") == i and not reply.get("error") and "result" in reply,
                f"RPC gettxout failed for {name}")
        result = reply["result"]
        require(result is None or isinstance(result, dict), f"Invalid RPC result for {name}")
        live = "unspent" if result is not None else "spent or unavailable"
        print(f"{name:>8}    {txid}:{vout} | census {status} | live {live}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, help="Read an identical uncompressed SQLite copy"
    )
    parser.add_argument(
        "--inspect-height",
        type=int,
        metavar="H",
        help="Explain a height from 0 to 55000",
    )
    parser.add_argument(
        "--show-live",
        action="store_true",
        help="Print frozen API records as JSON lines, offline",
    )
    parser.add_argument(
        "--check-rpc", metavar="URL",
        help="Opt in to 23 gettxout checks via local Bitcoin Core HTTP RPC (default offline)",
    )
    args = parser.parse_args()
    if args.inspect_height is not None and not 0 <= args.inspect_height <= 55000:
        parser.error("H must be 0..55000")
    check_manifest()
    obj = json.loads(SUMMARY.read_bytes())
    evidence = obj.pop("evidence")
    require(digest(canonical(evidence)) == SNAPSHOT, "Evidence fingerprint")
    if args.db is None:
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / DB_NAME
            with gzip.open(ARCHIVE, "rb") as src, db.open("wb") as dest:
                shutil.copyfileobj(src, dest)
            verified = replay(db, evidence)
    else:
        verified = replay(args.db, evidence)
    result, plain, blocks, metadata, comparison, grades = verified
    expected = dict(sha256=fingerprints(result, plain), results=result)
    require(canonical(obj) == canonical(expected), "Summary or SHA-256 mismatch")
    main_band = result["bands"]["best"]
    fee_sat = sum(result["fees_sat"].values())
    amount = Decimal(main_band["unspent_reward_btc"])
    print("SHA-256     9 data files, decompressed SQLite and verify.py verified")
    print(
        f"Bitcoin     {len(blocks):,} linked headers, coinbase txids, P2PKH addresses, Merkle roots and PoW targets"
    )
    print(
        f"Classifier  {len(metadata)} runs | {result['audit']['total_checked'] + 1:,} ledger rows | "
        f"{main_band['blocks']:,} main candidates"
    )
    print("Outpoints   22,430 rows | 55,001 distinct bare P2PK keys | zero key reuse")
    print("Exclusions  52 unspent outside main and borderline")
    print("Payments    219 ordinary transactions in 2009 | 11 documented | #496 inputs verified")
    added, removed, mined, unspent = comparison
    print(f"BenSig      +{added} / -{removed} | {mined:+} mined | {unspent:+} unspent")
    print(
        f"Spends      {sum(grades.values())} rewards | {grades['A']} documented | "
        f"{grades['B']} plausible | {grades['C']} likely external | {grades['D']} unresolved"
    )
    print(
        f"Balance     {main_band['unspent']:,} unspent rewards | {amount:,.2f} BTC "
        f"including {Decimal(fee_sat)/SAT:.2f} BTC in fees"
    )
    print(
        f"Snapshot    {evidence['snapshot_date']} census | {evidence['spot_check_date']} sample | offline"
    )
    if args.inspect_height is not None:
        inspect(blocks[args.inspect_height], metadata)
    if args.check_rpc is not None:
        check_rpc(args.check_rpc, blocks, result["live"]["sample"], evidence["series"])
    print("PASS!")
    if args.show_live:
        for entry in evidence["live"]:
            print(json.dumps(entry, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
    except BrokenPipeError:
        # Redirect any buffered output before Python flushes again at exit.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
    except Exception as err:
        sys.exit(f"FAIL | {type(err).__name__} | {err}")
