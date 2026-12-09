# Image credits

Landing page photos (FR-WEB-06) come from Unsplash under the [Unsplash License](https://unsplash.com/license): free to use, including commercially, with no permission needed. Attribution is not required, but we give it. None of the photos is Unsplash+ (paid). The images on screen in the photos are stock imagery, not Tiragn patient data.

| File (`frontend/public/img/landing/`) | Photo | Photographer |
| --- | --- | --- |
| `hero-team-*` | Radiologists reviewing a CT scan, chest X-ray and brain MRI (first screen) | Provided by the Tiragn team (`Tiragn-landing-page.jpg`, 1280 × 695) |
| `day-ethiopia-*` | [Clinicians reviewing a scan](https://unsplash.com/photos/a-man-showing-something-on-the-computer-av4IfCZG8Ic) | Accuray |
| `night-us-*` | [Woman working on computer at night](https://unsplash.com/photos/woman-working-on-computer-at-night-qLypTcjzTmA) | Vitaly Gariev |
| `physician-*` | [Doctor talking with a patient at a desk](https://unsplash.com/photos/two-men-sitting-at-a-desk-talking-to-each-other-BsboLMESZg8) | Ninthgrid |
| `safety-*` | [Medical professionals reviewing digital imaging](https://unsplash.com/photos/medical-professionals-reviewing-digital-imaging-MFSEP2g4YS0) | Accuray |

Each photo is kept at 3840 px wide (4K) and resized to 640, 1280 and 1920 px, in AVIF, WebP and JPEG, by `frontend/scripts/landing-images.sh`. The browser picks the smallest file that fills the screen, so a phone on a slow connection downloads about 20 KB per photo and a 4K screen gets the full-resolution image.

The first-screen photo (`hero-team-*`) was supplied by the team at 1280 px wide. It is served at 640 and 1280 px only: upscaling would add file size, not detail. To serve it at 4K like the other photos, replace it with a 3840 px original and add 1920 and 3840 to its `widths` in `Landing.tsx`.

## Medical images on the judge tour (/tour)

The twelve tour cases use public, de-identified chest CT scans from the Lung Image Database Consortium image collection (LIDC-IDRI), patients LIDC-IDRI-0001, 0003, 0005, 0006, 0007, 0008, 0013, 0014, 0018, 0021, 0023 and 0030, under the [Creative Commons Attribution 3.0 Unported License](https://creativecommons.org/licenses/by/3.0/). Tiragn de-identifies them again on import, as it does every upload. The tour reports describe only the nodules outlined in the collection's expert segmentations (`backend/scripts/tour_generate.py`).

- Armato SG III, McLennan G, Bidaut L, et al. The Lung Image Database Consortium (LIDC) and Image Database Resource Initiative (IDRI): a completed reference database of lung nodules on CT scans. *Medical Physics* 38(2):915–931, 2011. https://doi.org/10.1118/1.3528204
- Armato SG III, et al. Data from LIDC-IDRI. The Cancer Imaging Archive, 2015. https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX
- Clark K, Vendt B, Smith K, et al. The Cancer Imaging Archive (TCIA): maintaining and operating a public information repository. *Journal of Digital Imaging* 26(6):1045–1057, 2013. https://doi.org/10.1007/s10278-013-9622-7
