"""Generate app/services/tour_data.py (the judge-tour cases) from TCIA LIDC-IDRI annotations.

Usage: uv run --with numpy python scripts/tour_generate.py <work-dir> app/services/tour_data.py
<work-dir> holds picked.json ({patient: {"ct": series UID, "n": slices, "segs": [[SEG UID,
description], ...]}}, from the NBIA getSeries API) and segs/<patient>/<SEG UID>/*.dcm (from the
NBIA getImage API). For each patient it measures every nodule the LIDC readers outlined (median of
the readers' longest and shortest axial diameters; side from the x coordinate, LPS) and writes a
report limited to those nodules, with Fleischner Society 2017 size-based recommendations.
"""

import glob
import json
import re
import statistics as st
import sys

import numpy as np
import pydicom

base, dst = sys.argv[1], sys.argv[2]
picked = json.load(open(base + "/picked.json"))


def nodules(p):
    groups = {}
    for uid, desc in picked[p]["segs"]:
        m = re.search(r"Nodule (\d+)", desc)
        n = int(m.group(1)) if m else 0
        f = glob.glob(f"{base}/segs/{p}/{uid}/*.dcm")
        if not f:
            continue
        ds = pydicom.dcmread(f[0])
        arr = ds.pixel_array
        if arr.ndim == 2:
            arr = arr[None]
        sp = [float(x) for x in ds.SharedFunctionalGroupsSequence[0].PixelMeasuresSequence[0].PixelSpacing]
        ipp = [
            float(v)
            for v in ds.PerFrameFunctionalGroupsSequence[0].PlanePositionSequence[0].ImagePositionPatient
        ]
        ys, xs = np.nonzero(arr.max(0))
        w = (xs.max() - xs.min() + 1) * sp[1]
        h = (ys.max() - ys.min() + 1) * sp[0]
        groups.setdefault(n, []).append((max(w, h), min(w, h), ipp[0] + xs.mean() * sp[1]))
    out = []
    # Groups outlined by more readers win when two groups describe the same nodule.
    for v in sorted(groups.values(), key=lambda v: -len(v)):
        a, b, x = st.median([t[0] for t in v]), st.median([t[1] for t in v]), st.median([t[2] for t in v])
        if any(abs(x - o["x"]) < 6 and abs(a - o["a"]) < 6 for o in out):
            continue
        out.append({"a": round(a), "b": round(b), "x": x, "readers": len(v)})
    return sorted(out, key=lambda o: -o["a"])


def side(x):
    return "left" if x > 0 else "right"


WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five"}


def report(p):
    ns = nodules(p)
    L = ns[0]
    n = len(ns)

    def noun(o):
        return "mass" if o["a"] >= 30 else "nodule"

    def art(v):
        return "an" if str(v)[:1] == "8" or v in (11, 18) else "a"

    parts = [f"{art(o['a'])} {o['a']} x {o['b']} mm {noun(o)} in the {side(o['x'])} lung" for o in ns]
    if n == 1:
        find = f"A solid {ns[0]['a']} x {ns[0]['b']} mm {noun(ns[0])} in the {side(ns[0]['x'])} lung."
    else:
        find = (
            f"{WORDS.get(n, str(n))} solid {'lesions' if L['a'] >= 30 else 'nodules'}: "
            + "; ".join(parts)
            + "."
        )
    find += " Sizes are the longest and shortest axial diameters."
    if L["a"] >= 30:
        imp = f"{L['a']} mm mass in the {side(L['x'])} lung, suspicious for malignancy. Recommend contrast-enhanced chest CT or PET-CT and urgent referral to a chest physician."
    elif L["a"] > 8:
        imp = f"Largest nodule {L['a']} mm, in the {side(L['x'])} lung. Because of its size, recommend CT in about 3 months, PET-CT or tissue sampling, and referral to a chest physician."
    elif L["a"] >= 6:
        imp = (
            ("Nodules up to " if n > 1 else "Nodule of ")
            + f"{L['a']} mm. Recommend follow-up CT in "
            + ("3 to 6 months." if n > 1 else "6 to 12 months.")
        )
    else:
        imp = "Small nodules under 6 mm. No routine follow-up needed for a low-risk patient; for a high-risk patient, consider CT at 12 months."
    return {
        "technique": "Non-contrast CT of the chest, 2.5 mm axial slices.",
        "comparison": "None available.",
        "findings": find,
        "impression": imp,
    }


SPEC = [
    (
        "night-emergency-ct",
        "0001",
        "emergency",
        0,
        "02:00",
        "us1",
        7,
        39,
        None,
        "Coughed up blood twice this evening and is short of breath.",
        "Is there a serious cause in the lungs?",
    ),
    (
        "waiting-urgent-ct",
        "0014",
        "urgent",
        0,
        None,
        None,
        None,
        None,
        None,
        "Cough for six weeks and weight loss. A chest X-ray showed a lung opacity.",
        "Please characterise the opacity.",
    ),
    (
        "done-01",
        "0007",
        "emergency",
        1,
        "23:40",
        "us2",
        5,
        34,
        25,
        "Coughing up blood since the evening, about half a cup.",
        "Source of the bleeding?",
    ),
    (
        "done-02",
        "0023",
        "urgent",
        2,
        "14:10",
        "et1",
        12,
        96,
        40,
        "Persistent cough and an abnormal chest X-ray.",
        "Is there a mass?",
    ),
    (
        "done-03",
        "0003",
        "urgent",
        3,
        "03:15",
        "us1",
        9,
        88,
        180,
        "Blood-stained sputum for one week. Long-term smoker.",
        "Any sign of lung cancer?",
    ),
    (
        "done-04",
        "0018",
        "routine",
        3,
        "10:05",
        "et2",
        26,
        210,
        60,
        "Follow-up of lung nodules seen on a scan at another hospital.",
        "Size and number of nodules?",
    ),
    (
        "done-05",
        "0013",
        "routine",
        4,
        "21:30",
        "us2",
        18,
        165,
        600,
        "Chronic cough. Former smoker.",
        "Any nodule or mass?",
    ),
    (
        "done-06",
        "0006",
        "routine",
        5,
        "09:20",
        "et1",
        31,
        240,
        90,
        "Before surgery: a small nodule was seen on a chest X-ray.",
        "Characterise the nodule.",
    ),
    (
        "done-07",
        "0021",
        "emergency",
        6,
        "16:45",
        "et2",
        4,
        31,
        15,
        "Coughing up blood since noon.",
        "Source of the bleeding?",
    ),
    (
        "done-08",
        "0005",
        "routine",
        7,
        "01:50",
        "us1",
        22,
        190,
        420,
        "Lung cancer screening. Smoker, 30 pack-years.",
        "Screening.",
    ),
    (
        "done-09",
        "0008",
        "urgent",
        8,
        "11:35",
        "et1",
        14,
        102,
        45,
        "Weight loss and cough for two months.",
        "Any lung mass?",
    ),
    (
        "done-10",
        "0030",
        "routine",
        9,
        "22:10",
        "us2",
        35,
        230,
        540,
        "Follow-up of a small lung nodule.",
        "Any growth?",
    ),
]
cases = []
for k, p, pr, d, hm, rad, cl, rep, rd, hist, q in SPEC:
    cases.append(
        {
            "key": k,
            "patient": f"LIDC-IDRI-{p}",
            "ct_series": picked[p]["ct"],
            "priority": pr,
            "days_ago": d,
            "addis_time": hm,
            "radiologist": rad,
            "claim_after_min": cl,
            "report_after_min": rep,
            "read_after_min": rd,
            "history": hist,
            "question": q,
            "sections": report(p) if rad else None,
        }
    )
src = (
    '"""Judge-tour cases (generated from TCIA LIDC-IDRI expert nodule segmentations; see tour.py).\n\nReports describe only the nodules the LIDC readers outlined: sizes are the median of the\nreaders\' longest and shortest axial diameters, the side comes from the scan coordinates, and\nrecommendations follow the Fleischner Society 2017 size thresholds for solid nodules.\n"""\n\nCASES = '
    + json.dumps(cases, indent=4).replace("null", "None")
    + "\n"
)
open(dst, "w").write(src)
for c in cases:
    print(c["key"], c["patient"], (c["sections"] or {}).get("findings", "—")[:150])
