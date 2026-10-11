# Browser Shield - User Manual

Welcome to **Browser Shield**! This tool restores your native browser control by blocking hostile webpage scripts that try to prevent text selection, hijack right-click menus, force video autoplay, or track your browsing through link parameters.

---

## Quick Start & Everyday Usage

### 1. The Extension Toolbar Popup

Click the **Browser Shield icon** in your browser toolbar to open the quick-access menu:

- **Master Switch (`Extension Enabled on [domain]`):** Toggle this off to temporarily pause Browser Shield on a specific domain (e.g. Google Docs or a web editor that requires custom mouse interactions).
- **Core 5 Protections:**
  - **Restore Text Selection:** Unblocks text selection and copying on sites with `user-select: none`.
  - **Protect Context Menus:** Ensures right-clicking brings up your native browser context menu.
  - **Stop Video Autoplay:** Stops HTML5 media from auto-playing sound/video before you click play.
  - **Clean Link Tracking:** Strips `utm_source`, `fbclid`, `gclid`, and `ping` tracking attributes on click.
  - **Protect Cmd-Click Links:** Ensures Command-Clicking (or Middle-Clicking) a link opens it in a new background tab natively.

---

## Managing Options & Site Exceptions

Click **Options & Settings** at the bottom of the popup (or open from browser Extension Settings):

1. **Global Settings Tab:** Turn default protections on or off globally.
2. **Domain Rules Tab:** View all active site exceptions or add a new domain manually (e.g. `docs.google.com`).
3. **Import & Export Tab:** Export your settings to a `.json` backup file or restore them on another Mac.

## Video controls

The **Toggle Native Controls** button sits at the top-left of each video container, leaving the top-right clear for the video close button. Click it to show or hide the browser video controls.
