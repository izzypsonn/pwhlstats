// Self-hosted fonts: Poppins (the league's typeface) and Barlow Condensed (a free
// stand-in for its accent face), from @fontsource 5.3.0, Latin + Latin Extended,
// SIL Open Font License 1.1 (licenses in src/fonts). Registered with the FontFace
// API because Framework's stylesheet bundler can't package font files; going
// through FileAttachment makes Framework copy the files into the build. Each face
// has its unicode-range, so the browser downloads a file only when it's needed.
// Imported once per page: import "./components/fonts.js";
import {FileAttachment} from "observablehq:stdlib";

const FACES = [
  [FileAttachment("../fonts/poppins-latin-ext-400-normal.woff2"), "Poppins", {style: "normal", weight: "400", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/poppins-latin-400-normal.woff2"), "Poppins", {style: "normal", weight: "400", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/poppins-latin-ext-400-italic.woff2"), "Poppins", {style: "italic", weight: "400", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/poppins-latin-400-italic.woff2"), "Poppins", {style: "italic", weight: "400", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/poppins-latin-ext-500-normal.woff2"), "Poppins", {style: "normal", weight: "500", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/poppins-latin-500-normal.woff2"), "Poppins", {style: "normal", weight: "500", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/poppins-latin-ext-600-normal.woff2"), "Poppins", {style: "normal", weight: "600", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/poppins-latin-600-normal.woff2"), "Poppins", {style: "normal", weight: "600", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/poppins-latin-ext-800-normal.woff2"), "Poppins", {style: "normal", weight: "800", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/poppins-latin-800-normal.woff2"), "Poppins", {style: "normal", weight: "800", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/barlow-condensed-latin-ext-500-normal.woff2"), "Barlow Condensed", {style: "normal", weight: "500", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/barlow-condensed-latin-500-normal.woff2"), "Barlow Condensed", {style: "normal", weight: "500", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
  [FileAttachment("../fonts/barlow-condensed-latin-ext-600-normal.woff2"), "Barlow Condensed", {style: "normal", weight: "600", unicodeRange: "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"}],
  [FileAttachment("../fonts/barlow-condensed-latin-600-normal.woff2"), "Barlow Condensed", {style: "normal", weight: "600", unicodeRange: "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}],
];

for (const [file, family, descriptors] of FACES) {
  document.fonts.add(new FontFace(family, `url(${file.href}) format("woff2")`, {display: "swap", ...descriptors}));
}

/** The same faces as @font-face CSS with the files inlined (data: URLs), for rendering a
 *  page element to an image (skater cards' "Copy card image"): image renderers can't see
 *  FontFace-API fonts. Built once, on first use. */
let faceCss;
export function fontFaceCss() {
  return (faceCss ??= Promise.all(FACES.map(async ([file, family, d]) => {
    const blob = await (await fetch(file.href)).blob();
    const url = await new Promise((resolve) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.readAsDataURL(blob);
    });
    return `@font-face{font-family:"${family}";font-style:${d.style};font-weight:${d.weight};` +
      `unicode-range:${d.unicodeRange};src:url(${url}) format("woff2");}`;
  })).then((rules) => rules.join("\n")));
}
