"""Run the clinical test sentences through the live Amazon Translate service, with and without the
clinical term list (app/services/glossary.py), and print each result with its translation back.

    cd backend && .venv/bin/python scripts/translation_check.py [--only-glossary]

Uses the AWS credentials of the shell and costs about $0.05 a run ($15 per million characters).
A back-translation is only a rough check of meaning; an Amharic-speaking clinician has the last word.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import translation  # noqa: E402

# What our radiologists write (reports and messages).
ENGLISH = [
    "Non-contrast CT of the chest, 2.5 mm axial slices.",
    "A solid 32 x 27 mm mass in the left lung. Sizes are the longest and shortest axial diameters.",
    "32 mm mass in the left lung, suspicious for malignancy.",
    "Recommend contrast-enhanced chest CT or PET-CT and urgent referral to a chest physician.",
    "A 6 mm solid nodule in the right upper lobe.",
    "No pleural effusion or pneumothorax.",
    "The heart size is normal.",
    "Consolidation in the right lower lobe, consistent with pneumonia.",
    "Findings suggest pulmonary tuberculosis.",
    "No acute abnormality.",
    "Enlarged lymph nodes in the mediastinum.",
    "Follow-up CT in 3 months is recommended.",
    "Fracture of the left sixth rib.",
    "The lungs are clear.",
    "Benign calcified granuloma.",
    "Ground-glass opacity in the left lower lobe.",
    "No evidence of metastasis.",
    "Please upload the lateral view as well.",
    "Is the patient a smoker?",
]
# What patients and referring physicians write.
AMHARIC = [
    "ዛሬ ምሽት ሁለት ጊዜ ደም አስሏል፤ ትንፋሽም ያጥረዋል።",  # coughed up blood twice tonight; short of breath
    "ከትናንት ምሽት ጀምሮ ሁለት ጊዜ ደም አስሏል።",  # coughed up blood twice since last night
    "ለሁለት ሳምንት ሳል እና ትኩሳት አለበት።",  # cough and fever for two weeks
    "የደረት ሕመም አለበት።",  # has chest pain
    "ደም ያለበት አክታ ያስለዋል።",  # coughs up blood-stained sputum
    "ክብደት ቀንሷል።",  # has lost weight
    "ማታ ማታ ያልበዋል።",  # sweats at night
    "ከዚህ በፊት የሳንባ ነቀርሳ ታሞ ነበር።",  # had tuberculosis before
    "ሲጋራ ያጨሳል።",  # smokes cigarettes
    "በሳንባው ላይ ከባድ ችግር አለ?",  # is there a serious problem in the lungs?
    "ውጤቱ መቼ ይደርሳል?",  # when will the result arrive?
    "ትንፋሽ ያጥረዋል።",  # is short of breath
]


def main() -> None:
    only = "--only-glossary" in sys.argv
    for source, target, rows in (("en", "am", ENGLISH), ("am", "en", AMHARIC)):
        for text in rows:
            print(f"{source}:      {text}")
            ways = [("glossary", translation._translate(text, source, target))]
            if not only:
                ways.insert(0, ("plain", translation._call(text, source, target)))
            for name, out in ways:
                back = translation._call(out, target, source)
                print(f"  {name:9} {out}\n  {'back':9} {back}")
            print()


if __name__ == "__main__":
    main()
