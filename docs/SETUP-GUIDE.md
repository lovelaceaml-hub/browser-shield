# Browser Shield - Setup & Installation Guide

This guide provides click-by-click instructions for loading **Browser Shield** into Chrome and Safari on macOS.

---

## 1. Google Chrome Installation (Click-by-Click)

1. Open **Google Chrome** on your Mac.
2. In the address bar, type `chrome://extensions` and press **Enter**.
3. Look at the top-right corner of the page and toggle **Developer mode** to **ON**.
4. Click the **Load unpacked** button in the top-left menu.
5. In the file picker, navigate to:
   the `dist/chrome` folder inside this project (run `npm install` then `npm run build` first)
6. Click **Select** (or **Open**).
7. Pin **Browser Shield** to your Chrome toolbar by clicking the puzzle piece icon next to your address bar and clicking the pin icon next to Browser Shield.

---

## 2. macOS Safari Installation (Click-by-Click)

1. Open **Safari** on your Mac.
2. Click **Safari** in the top menu bar → **Preferences...** (or **Settings...**).
3. Click the **Extensions** tab at the top.
4. Check the box next to **Browser Shield** to enable it.
5. Click **Always Allow on Every Website...** when prompted so Browser Shield can restore text selection and block link tracking on all sites.

---

## 3. Verification

1. Open the local test page in your browser:
   `tests/fixtures/test-hostile.html` inside this project
2. Try selecting text in Section 1 (text selection is unblocked!).
3. Right-click inside Section 2 (native context menu appears instead of hostile alert!).
