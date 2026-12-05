import {toBlob} from "npm:html-to-image";
import {fontFaceCss} from "./fonts.js";

// "Copy card image" / "Save card image" for the skater cards: renders the card (always the
// desktop layout) to a PNG and puts it on the clipboard (or downloads it where the browser
// can't copy images), or saves it as a file.
//
// The portrait and logo come from the league's image server, which sends no CORS headers,
// so they can't be drawn into an image; the card's <img>s are pointed at the site's own
// copies (cardImage) before rendering.

const dataUrl = (blob) => new Promise((resolve) => {
  const r = new FileReader();
  r.onload = () => resolve(r.result);
  r.readAsDataURL(blob);
});

// One bundled image, e.g. cardImage("portraits/12.jpg") or cardImage("logos/1.png"): the
// build copies each member of src/data/card-images.zip to data/card-images/<name>
// (observablehq.config.js dynamicPaths); the dev server serves it under _file/ instead.
// Resolves to a data: URL, or null when there's no such image (an empty file means the
// build couldn't fetch it). Pages sit at the site root, so the relative URLs work from each.
const imageCache = new Map();
export function cardImage(name) {
  if (!imageCache.has(name)) {
    imageCache.set(name, (async () => {
      for (const url of [`./data/card-images/${name}`, `./_file/data/card-images/${name}`]) {
        try {
          const r = await fetch(url);
          if (!r.ok || !(r.headers.get("content-type") ?? "").startsWith("image/")) continue;
          const blob = await r.blob();
          return blob.size ? await dataUrl(blob) : null;
        } catch {
          // try the next location
        }
      }
      return null;
    })());
  }
  return imageCache.get(name);
}

/** Point an <img> at a bundled image (cardImage), or remove it when there's none. */
export async function useCardImage(img, name) {
  if (!img) return;
  const src = await cardImage(name);
  if (src) img.src = src;
  else img.remove();
}

/** Swap the card's portrait / logo for the bundled copies (left out if none). portrait /
 *  logo: bundled image names, in place of the PWHL ones from playerId / teamId (the NCAA
 *  cards: logo "ncaa-logos/<name>.svg", portrait null for none). */
async function localImages(card, {playerId, teamId, portrait = `portraits/${playerId}.jpg`, logo = `logos/${teamId}.png`}) {
  const img = (sel, name) => (name ? useCardImage(card.querySelector(sel), name) : card.querySelector(sel)?.remove());
  await Promise.all([img(".skater-portrait", portrait), img(".skater-logo", logo)]);
  await Promise.all([...card.querySelectorAll("img")].map((img) => img.decode().catch(() => {})));
}

// The image is always the desktop card: `build(pageWidth)` makes a fresh card at
// DESKTOP_WIDTH, rendered off-screen (its phone layout follows the card's own width, see
// style.css .skater-card, so it comes out with the desktop layout on any screen), at 2x.
const DESKTOP_WIDTH = 682; // card's full width on desktop: 640px content + padding + border
const PIXEL_RATIO = 2;

async function render(build, ids) {
  const stage = document.createElement("div"); // off-screen, desktop width
  stage.style.cssText = `position: fixed; left: -10000px; top: 0; width: ${DESKTOP_WIDTH}px;`;
  const card = build(DESKTOP_WIDTH);
  card.style.margin = "0";
  card.style.padding = "1rem 1.25rem"; // desktop padding (phones use less, by a screen-width rule)
  stage.append(card);
  document.body.append(stage);
  try {
    await localImages(card, ids);
    await document.fonts.ready;
    // No backgroundColor option: it would replace the card's own background (and the page's
    // is transparent), so the card keeps its background and rounded corners, with
    // transparent corners outside them. The copy is pinned to the card's size with its
    // border inside that box, so the bottom border can't be pushed out of the image (the
    // fractional height was rounded down, and embedded fonts can set text a hair taller).
    const rect = card.getBoundingClientRect();
    const w = Math.ceil(rect.width), h = Math.ceil(rect.height);
    return await toBlob(card, {
      pixelRatio: PIXEL_RATIO, cacheBust: false, fontEmbedCSS: await fontFaceCss(), width: w, height: h,
      style: {margin: "0", width: `${w}px`, height: `${h}px`, maxWidth: "none", boxSizing: "border-box", overflow: "hidden"}
    });
  } finally {
    stage.remove();
  }
}

/** Save a blob as a file. */
export function download(blob, filename) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/** A button that runs `action` (async, returns a short status like "Copied") with a busy label. */
export function cardButton(label, busy, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "card-copy";
  button.textContent = label;
  const say = (text) => {
    button.textContent = text;
    setTimeout(() => (button.textContent = label), 2000);
  };
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = busy;
    try {
      say(await action());
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

/** "Copy card image" and "Save card image" buttons, in a fragment. build: (pageWidth) =>
 *  a fresh card element (rendered at desktop width for the image); ids: {playerId, teamId}
 *  or {portrait, logo} (localImages);
 *  filename: the saved PNG's name (also used when the browser can't copy images and Copy
 *  downloads instead). */
export function cardImageButtons(build, ids, {filename = "skater-card.png"} = {}) {
  const copy = cardButton("Copy card image", "Copying…", async () => {
    // the clipboard write starts inside the click (Safari needs that), with the image
    // still rendering
    const png = render(build, ids);
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error("no image clipboard");
      await navigator.clipboard.write([new ClipboardItem({"image/png": png.then((b) => b ?? Promise.reject())})]);
      return "Copied";
    } catch {
      try { // fall back to a download
        download(await png, filename);
        return "Downloaded";
      } catch {
        return "Couldn't copy";
      }
    }
  });
  const save = cardButton("Save card image", "Saving…", async () => {
    try {
      download(await render(build, ids), filename);
      return "Saved";
    } catch {
      return "Couldn't save";
    }
  });
  const frag = document.createDocumentFragment();
  frag.append(copy, save);
  return frag;
}

/** "Copy image" / "Save image" buttons for any image: makePng() => Promise<Blob> (started
 *  inside the click, as Safari needs for the clipboard); filename: the saved PNG's name
 *  (also used when the browser can't copy images and Copy downloads instead). */
export function copySaveButtons(makePng, filename, {copy = "Copy image", save = "Save image"} = {}) {
  const copyButton = cardButton(copy, "Copying…", async () => {
    const png = makePng();
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error("no image clipboard");
      await navigator.clipboard.write([new ClipboardItem({"image/png": png.then((b) => b ?? Promise.reject())})]);
      return "Copied";
    } catch {
      try {
        download(await png, filename);
        return "Downloaded";
      } catch {
        return "Couldn't copy";
      }
    }
  });
  const saveButton = cardButton(save, "Saving…", async () => {
    try {
      download(await makePng(), filename);
      return "Saved";
    } catch {
      return "Couldn't save";
    }
  });
  const frag = document.createDocumentFragment();
  frag.append(copyButton, saveButton);
  return frag;
}
