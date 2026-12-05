import {cardButton, download} from "./copyCard.js";

// "Copy" / "Save" image buttons for the team cards' panels (src/components/rink.js): each
// panel is an SVG, rendered here to a 2000px-wide PNG on the page's background, with a title
// band above it (e.g. "Boston Fleet 2025–26 5v5"); Copy and Save give the same image.
//
// The panel's team logo comes from the league's image server, which sends no CORS
// headers, so it can't be drawn into an image: `logos` loads src/data/team-logos.zip
// (same-origin copies) and the copy uses the bundled logo.

const dataUrl = (blob) => new Promise((resolve) => {
  const r = new FileReader();
  r.onload = () => resolve(r.result);
  r.readAsDataURL(blob);
});

/** The page's background (the body is transparent; the theme sets it on <html>). */
function pageBackground() {
  for (const el of [document.body, document.documentElement]) {
    const c = getComputedStyle(el).backgroundColor;
    if (c && c !== "transparent" && !/rgba\(.*,\s*0\)$/.test(c)) return c;
  }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "#161616" : "#ffffff";
}

// top of the cropped image, in the panel's units (feet): the rink's top edge is at -42.5
// (rink.js W) and its title sat at -47
const PANEL_TOP = -46;
// image width in pixels, whatever the screen (a phone's narrow panel would otherwise give a
// small image; the panel is vector, so it stays sharp at any size)
const IMAGE_WIDTH = 2000;

/** The PWHL team's bundled logo (src/data/team-logos.zip) as a data: URL, or null. */
async function zipLogo(logos, teamId) {
  const zip = await logos();
  const name = `logos/${teamId}.png`;
  return zip.filenames.includes(name) ? await dataUrl(await zip.file(name).blob()) : null;
}

async function render(svg, getLogo, title) {
  const logo = await getLogo();

  // a standalone copy of the panel: page font and text color, bundled logo. Its own small
  // title ("5v5", the panel's first <text>, rink.js panel()) is dropped, as the image's
  // title band says it, and the view is cropped to start just above the rink.
  const vb = svg.viewBox.baseVal;
  const top = PANEL_TOP, vh = vb.height - (top - vb.y);
  const w = IMAGE_WIDTH, h = Math.round((w * vh) / vb.width); // same size on any screen
  const style = getComputedStyle(svg);
  const clone = svg.cloneNode(true);
  clone.querySelector("text")?.remove();
  clone.setAttribute("viewBox", `${vb.x} ${top} ${vb.width} ${vh}`);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", w);
  clone.setAttribute("height", h);
  clone.style.fontFamily = style.fontFamily;
  clone.style.color = style.color;
  for (const img of clone.querySelectorAll("image")) {
    if (logo) img.setAttribute("href", logo);
    else img.remove();
  }
  const panel = new Image();
  panel.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(clone))}`;
  await panel.decode();

  // title band, in the page's heading font
  const font = getComputedStyle(document.querySelector("h1") ?? document.body).fontFamily;
  const titleSize = Math.round(w * 0.028), band = title ? Math.round(titleSize * 2.2) : 0;
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h + band;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = pageBackground();
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (title) {
    await document.fonts.load(`600 ${titleSize}px ${font}`);
    ctx.fillStyle = style.color;
    ctx.font = `600 ${titleSize}px ${font}`;
    ctx.textBaseline = "middle";
    ctx.fillText(title, Math.round(titleSize * 0.8), band / 2 + titleSize * 0.15);
  }
  ctx.drawImage(panel, 0, band, w, h);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("no image"))), "image/png"));
}

const slug = (s) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/[^A-Za-z0-9]+/g, "-")
  .replace(/^-|-$/g, "").toLowerCase();

/** Copy / Save buttons for one panel SVG. logos: () => Promise<ZipArchive> (PWHL), or
 *  logo: () => Promise<data: URL | null> (NCAA, copyCard.js cardImage); title: the image's
 *  title (and the saved file's name), e.g. "Boston Fleet 2025–26 5v5". */
export function panelImageButtons(svg, {logos, teamId, logo, title}) {
  const filename = `${slug(title)}.png`;
  const getLogo = logo ?? (() => zipLogo(logos, teamId));
  const copy = cardButton("Copy image", "Copying…", async () => {
    const png = render(svg, getLogo, title); // clipboard write starts inside the click (Safari)
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error("no image clipboard");
      await navigator.clipboard.write([new ClipboardItem({"image/png": png})]);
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
  const save = cardButton("Save image", "Saving…", async () => {
    try {
      download(await render(svg, getLogo, title), filename);
      return "Saved";
    } catch {
      return "Couldn't save";
    }
  });
  const div = document.createElement("div");
  div.className = "card-actions panel-actions";
  div.append(copy, save);
  return div;
}
