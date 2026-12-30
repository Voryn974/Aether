# Personalize Aether

Open **Appearance** from the sidebar or use **Ctrl+,** on Windows and Linux or **Command+,** on macOS. The drawer previews edits immediately. You can select a tab with the arrow keys. Changes stay local to this profile in both Base and Full.

Try **Saved → Tidepool** for cool greens, **Afterglow** for warm violet, **Parchment** for a light serif workspace or **Alpine** for the original mountain scene. Return to any of the other tabs to make the design your own.

## Start with a window and background

**Theme** has four modes. Dark and Light keep the window opaque. Semi-transparent lets you adjust window opacity from 10% to 95%. Transparent hides the background. Panels, controls and dialogs stay visible. The desktop appearance depends on your operating system and compositor.

Pick **Plain** for a solid color, choose one of four built-in scenes, or use **Choose local image**. Aether accepts a static PNG, JPEG or WebP up to 12 MiB and 24 megapixels, with neither dimension exceeding 8,192 pixels. It stores one resized PNG with a longest side of up to 1,920 pixels. It discards the original filename and metadata. Saving a different background removes the copy from the profile. The original file is unaffected.

## Fine-tune the design

| Tab | What you can change |
| --- | --- |
| **Colors** | Primary and secondary accents, background, sidebar, panels, input fields, main and secondary text, borders. Choose a swatch or type a six-digit hex color. The arrow next to each color restores its default. |
| **Layout** | Built-in Manrope, system sans serif, serif or monospace. Text from 12 to 18 px with 125% to 200% line spacing. Compact, comfortable or spacious layout. Corners from 0 to 28 px. Separate panel and sidebar opacity from 65% to 100%. |
| **Backdrop** | Fill, fit or stretch the image. Zoom up to 180% and adjust the horizontal and vertical position. Increase zoom if there is no cropped edge to move. Adjust strength, blur, brightness, saturation and vignette. |

The contrast readout compares main text with the most challenging modeled surface, including translucent panels over a bright or dark desktop. Aether aims for a contrast ratio of at least 4.5 to 1 for normal text and accents and 3 to 1 for custom borders. It keeps your original choices and marks colors or opacity values adjusted for readability. Hover over a color row to see the displayed hex value. Pictures, overlays and operating system effects can vary. Increase opacity or choose **Plain** if an area is hard to read.

Text controls focus on reading areas such as chat messages. Small labels, icons, headings and the editor retain their own sizing. Typeface appearance varies with installed system fonts.

## Choose what the menu shows

Select the three-line **Customize menu** button beside the Aether name, or search for **Customize menu**.

- Switch a page off to hide it. Hidden pages keep their data and still open from **Search**. Assistant always stays in the menu.
- Drag a page by its handle, or use its up and down arrows. Changes apply immediately and are saved for this profile.
- **Restore standard menu** returns the menu you are viewing to its original order and pages.

<!-- full:start -->
In Full, the narrow menu on Today and your other daily pages has its own **Menu** button. Choose **Daily pages** for the planner, **AI shortcuts** to add pages such as Inbox or Projects below it, or **Assistant sidebar** for the wider menu beside Assistant. On a short window, a menu with many extra pages scrolls.
<!-- full:end -->

Aether saves only page names and their order, in `menu.json` beside your other preferences. Themes and exported theme files leave the menu out.

## Background motion

Background animation starts off. Select a visible scene or picture, then open **Backdrop → Motion**. Choose **Gentle drift**, **Slow pan** or **Breathing zoom**. At 100% speed a movement takes 36 seconds before reversing. The speed control ranges from 25% to 200%.

Aether pauses background animation when the document is hidden, system reduced motion is enabled, blur exceeds 12 px or the window exceeds nine million display pixels. Plain, Transparent and zero image strength have no moving backdrop. The assistant orb has its own switch in **Theme** and also respects system reduced motion.

## Save, undo or share

- **Save changes** commits the current look and all edits to **My themes**. **Cancel** or **Esc** discards the preview and reverts the collection.
- Undo and redo work from the title bar. Use **Ctrl+Z** or **Ctrl+Shift+Z**, or the corresponding **Command** shortcuts. Text fields keep their own editing shortcuts. A slider drag counts as one change. The editor keeps up to 30 changes, with a shorter history when you replace large pictures.
- **Reset** restores the default active design and keeps the saved themes. To remove a saved theme, select its trash icon. You can undo deletion before saving.
- In **Saved**, name the current design and select **Add**. Keep up to eight themes. Select a theme to preview it. Its circular arrows replace it with the current settings.
- **Export JSON** saves the current look to a location you choose. **Import JSON** shows a summary before applying a preview. Select **Save changes** to keep that preview, or add it to your collection first.

Saved presets and share files use **Plain** in place of a local picture. A share file contains one style, excluding your theme names, saved collection, image, file paths and all conversation data. Import accepts only a complete `aether-theme-v1` JSON document up to 4 KiB with supported colors, names of built-in options and typed values. It never loads fonts, scripts, links or external resources.

Existing appearance settings keep working. The new controls take their default values until changed. The app reads and writes the same private appearance preferences as earlier versions.
